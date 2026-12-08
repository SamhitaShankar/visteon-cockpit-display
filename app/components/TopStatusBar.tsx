import { useEffect, useState } from "react";
import {
  IconAlertTriangle,
  IconArrowLeft,
  IconBell,
  IconBluetooth,
  IconBluetoothConnected,
  IconBluetoothOff,
  IconMapPin,
  IconMapPinOff,
  IconMaximize,
  IconMinimize,
  IconSettings,
} from "@tabler/icons-react";
import {
  useActiveView,
  useCapabilities,
  useCockpitStore,
  useConnection,
  useDismissedIds,
  useDismissedWarningIds,
  useExpandedPanel,
  useNotifications,
  useReadNotificationIds,
  useSetActiveView,
  useSetExpandedPanel,
  useVehicle,
  useWsState,
} from "@/store/cockpitStore";
import {
  deriveBluetoothStatus,
  deriveGpsStatus,
  getHighestWarningSeverity,
  getPhoneNotifications,
  getUnreadPhoneCount,
  type StatusTone,
} from "@/lib/statusDerivations";

function toneClasses(tone: StatusTone): string {
  switch (tone) {
    case "cyan":
      return "text-primary";
    case "amber":
      return "text-amber-400";
    case "red":
      return "text-red-400";
    case "sim":
      return "text-violet-400";
    default:
      return "text-muted-foreground";
  }
}

export function TopStatusBar() {
  const activeView = useActiveView();
  const setActiveView = useSetActiveView();
  const expandedPanel = useExpandedPanel();
  const setExpandedPanel = useSetExpandedPanel();
  const ws = useWsState();
  const connection = useConnection();
  const vehicle = useVehicle();
  const capabilities = useCapabilities();
  const notifications = useNotifications();
  const dismissedIds = useDismissedIds();
  const readIds = useReadNotificationIds();
  const clearedBeforeMs = useCockpitStore((s) => s.clearedNotificationsBeforeMs);
  const dismissedWarningIds = useDismissedWarningIds();

  const [clock, setClock] = useState(() =>
    new Date().toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }),
  );

  const [isFullscreen, setIsFullscreen] = useState(
    () => typeof document !== "undefined" && Boolean(document.fullscreenElement),
  );

  useEffect(() => {
    if (typeof document === "undefined") return;
    const onFsChange = () => setIsFullscreen(Boolean(document.fullscreenElement));
    document.addEventListener("fullscreenchange", onFsChange);
    return () => document.removeEventListener("fullscreenchange", onFsChange);
  }, []);

  const canFullscreen =
    typeof document !== "undefined" &&
    Boolean(document.fullscreenEnabled ?? document.documentElement?.requestFullscreen);

  const toggleFullscreen = async () => {
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen();
      } else if (document.documentElement?.requestFullscreen) {
        await document.documentElement.requestFullscreen();
      }
    } catch {
      // Browser restricted fullscreen or user gesture rejected; keep UI stable
    }
  };

  useEffect(() => {
    const timer = setInterval(() => {
      setClock(
        new Date().toLocaleTimeString([], {
          hour: "2-digit",
          minute: "2-digit",
          hour12: false,
        }),
      );
    }, 10_000);
    return () => clearInterval(timer);
  }, []);

  const bt = deriveBluetoothStatus(ws, connection);
  const gps = deriveGpsStatus(ws, connection, vehicle, capabilities);

  const phoneItems = getPhoneNotifications(
    notifications,
    dismissedIds,
    clearedBeforeMs,
  );
  const unreadPhoneCount = getUnreadPhoneCount(
    phoneItems,
    readIds,
    notifications?.incoming_call ?? null,
  );

  const warnings = notifications?.warnings ?? [];
  const activeWarnings = warnings.filter(
    (w) => w.active && !dismissedWarningIds.includes(w.id),
  );
  const activeWarningCount = activeWarnings.length;
  const highestSeverity = getHighestWarningSeverity(warnings, dismissedWarningIds);

  const showBack = activeView !== "dashboard" || expandedPanel !== "none";
  const handleBack = () => {
    if (expandedPanel !== "none") {
      setExpandedPanel("none");
    } else {
      setActiveView("dashboard");
    }
  };

  const BtIcon = bt.connected
    ? IconBluetoothConnected
    : bt.state === "bt_unavailable" || bt.state === "pi_unavailable"
      ? IconBluetoothOff
      : IconBluetooth;

  const GpsIcon =
    gps.state === "offline" ||
    gps.state === "unavailable" ||
    gps.state === "permission_denied"
      ? IconMapPinOff
      : IconMapPin;

  const warningColor =
    highestSeverity === "critical"
      ? "text-red-400"
      : highestSeverity === "warning"
        ? "text-amber-400"
        : highestSeverity === "info"
          ? "text-primary"
          : "text-muted-foreground";

  const warningBadgeColor =
    highestSeverity === "critical"
      ? "bg-red-500 text-white"
      : highestSeverity === "warning"
        ? "bg-amber-500 text-slate-950"
        : "bg-primary text-primary-foreground";

  return (
    <header className="flex h-[clamp(2.75rem,6.5dvh,3.75rem)] shrink-0 items-center justify-between gap-2 border-b border-primary/25 px-3 sm:px-5 lg:px-7">
      {/* Left: Brand + Back button when in secondary/expanded view */}
      <div className="flex min-w-0 items-center gap-2.5 sm:gap-4">
        {showBack && (
          <button
            type="button"
            onClick={handleBack}
            data-testid="top-back-button"
            className="flex h-8 shrink-0 items-center gap-1.5 rounded-lg border border-primary/40 bg-primary/10 px-2.5 text-xs font-medium text-primary transition hover:bg-primary/20 sm:h-9 sm:px-3 sm:text-sm"
            aria-label="Back to Dashboard"
          >
            <IconArrowLeft size={16} stroke={2} />
            <span className="hidden sm:inline">Dashboard</span>
          </button>
        )}

        <button
          type="button"
          onClick={() => {
            setExpandedPanel("none");
            setActiveView("dashboard");
          }}
          className="cockpit-brand-glow shrink-0 text-left text-lg font-bold italic tracking-[0.12em] text-foreground sm:text-xl lg:text-2xl"
        >
          VISTEON.
        </button>

        <span className="hidden h-5 w-px bg-border lg:block" />
        <span className="hidden text-[11px] uppercase tracking-[0.22em] text-muted-foreground lg:block">
          Connected Cockpit
        </span>
      </div>

      {/* Right: Dynamic BT, GPS, Notifications, Alerts, Settings, Clock */}
      <div className="flex min-w-0 items-center gap-2 sm:gap-3.5 lg:gap-4">
        {/* Bluetooth */}
        <div
          data-testid="status-bluetooth"
          title={bt.label}
          className="flex min-w-0 items-center gap-1.5 text-xs sm:text-[13px]"
        >
          <BtIcon size={17} stroke={1.8} className={`shrink-0 ${toneClasses(bt.tone)}`} />
          <span className="hidden max-w-[150px] truncate font-medium md:inline">
            {bt.label}
          </span>
          <span className="max-w-[92px] truncate font-medium md:hidden">
            {bt.shortLabel}
          </span>
        </div>

        {/* GPS */}
        <div
          data-testid="status-gps"
          title={gps.label}
          className="flex min-w-0 items-center gap-1.5 text-xs sm:text-[13px]"
        >
          <GpsIcon size={17} stroke={1.8} className={`shrink-0 ${toneClasses(gps.tone)}`} />
          <span className="hidden truncate font-medium md:inline">{gps.label}</span>
          <span className="truncate font-medium md:hidden">{gps.shortLabel}</span>
        </div>

        <span className="hidden h-4 w-px bg-border sm:block" />

        {/* Notifications button */}
        <button
          type="button"
          onClick={() => {
            setExpandedPanel("none");
            setActiveView(activeView === "notifications" ? "dashboard" : "notifications");
          }}
          data-testid="nav-notifications-btn"
          aria-label={`Notifications (${unreadPhoneCount} unread)`}
          className={`relative grid h-8 w-8 shrink-0 place-items-center rounded-lg border transition sm:h-9 sm:w-9 ${
            activeView === "notifications"
              ? "border-primary bg-primary/20 text-primary"
              : "border-transparent text-foreground/85 hover:border-primary/30 hover:bg-muted/60"
          }`}
        >
          <IconBell size={18} stroke={1.75} />
          {unreadPhoneCount > 0 && (
            <span
              data-testid="notifications-badge"
              className="absolute -right-1 -top-1 grid h-4 min-w-4 place-items-center rounded-full bg-primary px-1 text-[10px] font-bold leading-none text-primary-foreground"
            >
              {unreadPhoneCount > 99 ? "99+" : unreadPhoneCount}
            </span>
          )}
        </button>

        {/* Vehicle Alerts button */}
        <button
          type="button"
          onClick={() => {
            setExpandedPanel("none");
            setActiveView(activeView === "alerts" ? "dashboard" : "alerts");
          }}
          data-testid="nav-alerts-btn"
          aria-label={`Vehicle Alerts (${activeWarningCount} active)`}
          className={`relative grid h-8 w-8 shrink-0 place-items-center rounded-lg border transition sm:h-9 sm:w-9 ${
            activeView === "alerts"
              ? "border-primary bg-primary/20"
              : "border-transparent hover:border-primary/30 hover:bg-muted/60"
          } ${warningColor}`}
        >
          <IconAlertTriangle size={18} stroke={1.8} />
          {activeWarningCount > 0 && (
            <span
              data-testid="alerts-badge"
              className={`absolute -right-1 -top-1 grid h-4 min-w-4 place-items-center rounded-full px-1 text-[10px] font-bold leading-none ${warningBadgeColor}`}
            >
              {activeWarningCount > 99 ? "99+" : activeWarningCount}
            </span>
          )}
        </button>

        {/* Fullscreen toggle (tablet kiosk convenience) */}
        {canFullscreen && (
          <button
            type="button"
            onClick={() => void toggleFullscreen()}
            data-testid="toggle-fullscreen-btn"
            aria-label={isFullscreen ? "Exit fullscreen" : "Enter fullscreen"}
            title={isFullscreen ? "Exit fullscreen" : "Enter fullscreen"}
            className="grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-transparent text-foreground/85 transition hover:border-primary/30 hover:bg-muted/60 sm:h-9 sm:w-9"
          >
            {isFullscreen ? <IconMinimize size={17} stroke={1.75} /> : <IconMaximize size={17} stroke={1.75} />}
          </button>
        )}

        {/* Settings button */}
        <button
          type="button"
          onClick={() => {
            setExpandedPanel("none");
            setActiveView(activeView === "settings" ? "dashboard" : "settings");
          }}
          data-testid="nav-settings-btn"
          aria-label="Settings"
          className={`grid h-8 w-8 shrink-0 place-items-center rounded-lg border transition sm:h-9 sm:w-9 ${
            activeView === "settings"
              ? "border-primary bg-primary/20 text-primary"
              : "border-transparent text-primary/90 hover:border-primary/30 hover:bg-muted/60"
          }`}
        >
          <IconSettings size={18} stroke={1.75} />
        </button>

        <span className="h-4 w-px bg-border" />

        {/* Clock */}
        <span
          data-testid="top-clock"
          className="shrink-0 font-semibold tabular-nums text-sm sm:text-base"
        >
          {clock}
        </span>
      </div>
    </header>
  );
}
