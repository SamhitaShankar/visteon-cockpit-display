import { useEffect, useState } from "react";
import {
  IconAlertOctagon,
  IconAlertTriangle,
  IconBrandInstagram,
  IconBrandWhatsapp,
  IconChevronRight,
  IconMessage,
  IconPhoneIncoming,
  IconShieldCheck,
  IconX,
} from "@tabler/icons-react";
import {
  useAcknowledgedWarningIds,
  useCockpitStore,
  useConnection,
  useDismissedIds,
  useDismissedPopupKeys,
  useNotifications,
  usePreferences,
  useSensors,
  useSetActiveView,
  useSetExpandedPanel,
  useVehicle,
  useWsState,
} from "@/store/cockpitStore";
import {
  deriveSystemSummary,
  formatNotificationPreview,
  selectActivePopup,
} from "@/lib/statusDerivations";

export function ContextualPopupBar() {
  const ws = useWsState();
  const connection = useConnection();
  const vehicle = useVehicle();
  const sensors = useSensors();
  const notifications = useNotifications();
  const prefs = usePreferences();
  const dismissedPopupKeys = useDismissedPopupKeys();
  const dismissedIds = useDismissedIds();
  const acknowledgedWarningIds = useAcknowledgedWarningIds();
  const dismissPopupKey = useCockpitStore((s) => s.dismissPopupKey);
  const acknowledgeWarning = useCockpitStore((s) => s.acknowledgeWarning);
  const setActiveView = useSetActiveView();
  const setExpandedPanel = useSetExpandedPanel();

  const [nowMs, setNowMs] = useState(() => Date.now());

  // Re-evaluate popup expiry every second while notifications are present
  useEffect(() => {
    const timer = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);

  const popup = selectActivePopup({
    notifications,
    prefs,
    dismissedPopupKeys,
    dismissedNotificationIds: dismissedIds,
    acknowledgedWarningIds,
    nowMs,
  });

  if (popup) {
    if (popup.kind === "warning") {
      const isCritical = popup.severity === "critical";
      return (
        <div
          data-testid="contextual-popup-bar"
          data-popup-kind="warning"
          data-popup-severity={popup.severity}
          className={`flex h-[clamp(2.25rem,5dvh,2.75rem)] shrink-0 items-center gap-2.5 rounded-xl border px-3 text-xs sm:px-4 sm:text-sm ${
            isCritical
              ? "border-red-500/70 bg-red-950/55 text-red-100"
              : "border-amber-500/60 bg-amber-950/45 text-amber-100"
          }`}
        >
          {isCritical ? (
            <IconAlertOctagon size={17} className="shrink-0 text-red-400" />
          ) : (
            <IconAlertTriangle size={17} className="shrink-0 text-amber-400" />
          )}
          <span className="shrink-0 text-[10px] font-bold uppercase tracking-wider opacity-90">
            {isCritical ? "Critical" : "Warning"}
          </span>
          <button
            type="button"
            onClick={() => {
              setExpandedPanel("none");
              setActiveView("alerts");
            }}
            className="min-w-0 flex-1 truncate text-left font-medium hover:underline"
          >
            {popup.warning.message}
          </button>
          {!isCritical && (
            <button
              type="button"
              onClick={() => {
                acknowledgeWarning(popup.warning.id);
                dismissPopupKey(popup.key);
              }}
              aria-label="Acknowledge warning"
              className="grid h-6 w-6 shrink-0 place-items-center rounded hover:bg-white/10"
            >
              <IconX size={14} />
            </button>
          )}
        </div>
      );
    }

    if (popup.kind === "call") {
      const n = popup.notification;
      const caller = n.private ? "Private caller" : (n.sender ?? n.title ?? "Incoming call");
      return (
        <div
          data-testid="contextual-popup-bar"
          data-popup-kind="call"
          className="flex h-[clamp(2.25rem,5dvh,2.75rem)] shrink-0 items-center gap-2.5 rounded-xl border border-primary/70 bg-primary/15 px-3 text-xs text-foreground sm:px-4 sm:text-sm"
        >
          <IconPhoneIncoming size={17} className="shrink-0 text-primary" />
          <span className="shrink-0 text-[10px] font-bold uppercase tracking-wider text-primary">
            Incoming Call
          </span>
          <button
            type="button"
            onClick={() => {
              setExpandedPanel("none");
              setActiveView("notifications");
            }}
            className="min-w-0 flex-1 truncate text-left font-medium hover:underline"
          >
            {caller} · {n.source} (Handle on phone)
          </button>
          <button
            type="button"
            onClick={() => dismissPopupKey(popup.key)}
            aria-label="Dismiss call popup"
            className="grid h-6 w-6 shrink-0 place-items-center rounded hover:bg-white/10"
          >
            <IconX size={14} />
          </button>
        </div>
      );
    }

    // Ordinary phone message
    const n = popup.notification;
    const srcLower = n.source.toLowerCase();
    const MsgIcon = srcLower.includes("whatsapp")
      ? IconBrandWhatsapp
      : srcLower.includes("instagram")
        ? IconBrandInstagram
        : IconMessage;
    const preview = formatNotificationPreview(n, prefs);
    const senderLabel = n.private ? n.source : (n.sender ?? n.title ?? n.source);

    return (
      <div
        data-testid="contextual-popup-bar"
        data-popup-kind="message"
        className="cockpit-panel flex h-[clamp(2.25rem,5dvh,2.75rem)] shrink-0 items-center gap-2.5 rounded-xl px-3 text-xs sm:px-4 sm:text-sm"
      >
        <MsgIcon size={17} className="shrink-0 text-primary" />
        <span className="shrink-0 font-semibold text-primary">{senderLabel}</span>
        {preview && (
          <button
            type="button"
            onClick={() => {
              setExpandedPanel("none");
              setActiveView("notifications");
            }}
            className="min-w-0 flex-1 truncate text-left text-muted-foreground hover:underline"
          >
            {preview}
          </button>
        )}
        <button
          type="button"
          onClick={() => dismissPopupKey(popup.key)}
          aria-label="Dismiss notification popup"
          className="grid h-6 w-6 shrink-0 place-items-center rounded text-muted-foreground hover:bg-muted hover:text-foreground"
        >
          <IconX size={14} />
        </button>
      </div>
    );
  }

  // Idle truthful system status
  const summary = deriveSystemSummary(
    ws,
    connection,
    vehicle,
    sensors,
    notifications?.warnings ?? [],
  );

  const toneBorder =
    summary.tone === "red"
      ? "border-red-500/40"
      : summary.tone === "amber"
        ? "border-amber-500/35"
        : "border-primary/25";
  const toneIcon =
    summary.tone === "red"
      ? "text-red-400"
      : summary.tone === "amber"
        ? "text-amber-400"
        : "text-primary";

  return (
    <div
      data-testid="contextual-popup-bar"
      data-popup-kind="status"
      className={`cockpit-panel flex h-[clamp(2.25rem,5dvh,2.75rem)] shrink-0 items-center gap-2.5 rounded-xl px-3 text-xs sm:px-4 sm:text-sm ${toneBorder}`}
    >
      <IconShieldCheck size={17} className={`shrink-0 ${toneIcon}`} />
      <span className="truncate font-medium">{summary.label}</span>
      <span className="hidden text-muted-foreground sm:inline">/</span>
      <span className="hidden min-w-0 flex-1 truncate text-muted-foreground sm:inline">
        {summary.detail}
      </span>
      <button
        type="button"
        onClick={() => {
          setExpandedPanel("none");
          setActiveView("alerts");
        }}
        className="ml-auto flex shrink-0 items-center gap-1 text-xs font-medium text-primary hover:underline"
      >
        <span>Alerts</span>
        <IconChevronRight size={14} />
      </button>
    </div>
  );
}
