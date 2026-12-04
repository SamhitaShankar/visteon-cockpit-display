import {
  IconAlertOctagon,
  IconAlertTriangle,
  IconCheck,
  IconInfoCircle,
  IconShieldCheck,
  IconX,
} from "@tabler/icons-react";
import {
  useAcknowledgedWarningIds,
  useCockpitStore,
  useDismissedWarningIds,
  useNotifications,
  useWsState,
} from "@/store/cockpitStore";
import type { WarningItem } from "@shared/protocol/v1";

function SeverityIcon({ severity }: { severity: WarningItem["severity"] }) {
  if (severity === "critical") {
    return <IconAlertOctagon size={18} className="shrink-0 text-red-400" />;
  }
  if (severity === "warning") {
    return <IconAlertTriangle size={18} className="shrink-0 text-amber-400" />;
  }
  return <IconInfoCircle size={18} className="shrink-0 text-primary" />;
}

function severityBadgeClasses(severity: WarningItem["severity"]): string {
  if (severity === "critical") {
    return "border-red-500/60 bg-red-500/20 text-red-300";
  }
  if (severity === "warning") {
    return "border-amber-500/60 bg-amber-500/20 text-amber-300";
  }
  return "border-primary/40 bg-primary/15 text-primary";
}

export function VehicleAlertsView() {
  const ws = useWsState();
  const notifications = useNotifications();
  const acknowledgedIds = useAcknowledgedWarningIds();
  const dismissedIds = useDismissedWarningIds();
  const acknowledgeWarning = useCockpitStore((s) => s.acknowledgeWarning);
  const dismissWarning = useCockpitStore((s) => s.dismissWarningLocally);

  const warnings = notifications?.warnings ?? [];

  // Derive browser-side WebSocket connection loss alert without duplicating Pi's engine
  const syntheticWsWarning: WarningItem | null =
    ws.status !== "connected"
      ? {
          id: "browser-ws-disconnected",
          category: "connection",
          severity: "warning",
          message:
            ws.status === "reconnecting"
              ? "Reconnecting..."
              : "Dashboard disconnected",
          ts_ms: ws.lastMessageMs ?? Date.now(),
          active: true,
        }
      : null;

  const combined = syntheticWsWarning ? [syntheticWsWarning, ...warnings] : warnings;
  const visible = combined.filter((w) => !dismissedIds.includes(w.id));
  const activeAlerts = visible.filter((w) => w.active);
  const resolvedAlerts = visible.filter((w) => !w.active);

  const renderRow = (w: WarningItem) => {
    const isAck = acknowledgedIds.includes(w.id);
    const timeStr = new Date(w.ts_ms).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });

    return (
      <li
        key={w.id}
        data-testid={`alert-row-${w.id}`}
        className={`flex items-center gap-3 rounded-xl border px-3 py-2.5 ${
          w.active && w.severity === "critical"
            ? "border-red-500/60 bg-red-950/35"
            : w.active && w.severity === "warning"
              ? "border-amber-500/45 bg-amber-950/25"
              : "border-border/50 bg-muted/20"
        }`}
      >
        <SeverityIcon severity={w.severity} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`rounded border px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wider ${severityBadgeClasses(
                w.severity,
              )}`}
            >
              {w.severity}
            </span>
            <span className="text-[11px] uppercase tracking-wider text-muted-foreground">
              {w.category}
            </span>
            <span className="text-[11px] font-medium">
              {w.active ? (isAck ? "Active (Acknowledged)" : "Active") : "Resolved"}
            </span>
            <span className="ml-auto text-xs tabular-nums text-muted-foreground">
              {timeStr}
            </span>
          </div>
          <p className="mt-1 text-sm font-medium">{w.message}</p>
        </div>

        <div className="flex shrink-0 items-center gap-1">
          {w.active && !isAck && w.id !== "browser-ws-disconnected" && (
            <button
              type="button"
              onClick={() => acknowledgeWarning(w.id)}
              aria-label="Acknowledge alert"
              title="Acknowledge (keeps active status)"
              className="flex h-7 items-center gap-1 rounded border border-border/70 px-2 text-xs text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <IconCheck size={14} />
              <span className="hidden sm:inline">Ack</span>
            </button>
          )}
          {(!w.active || w.severity === "info") && (
            <button
              type="button"
              onClick={() => dismissWarning(w.id)}
              aria-label="Dismiss resolved alert"
              title="Dismiss"
              className="grid h-7 w-7 place-items-center rounded text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <IconX size={15} />
            </button>
          )}
        </div>
      </li>
    );
  };

  return (
    <section
      data-testid="vehicle-alerts-view"
      className="cockpit-panel flex min-h-0 flex-1 flex-col overflow-hidden rounded-2xl p-3 sm:p-5"
    >
      <div className="flex shrink-0 items-center justify-between border-b border-border/60 pb-3">
        <div>
          <h1 className="flex items-center gap-2.5 text-sm font-semibold uppercase tracking-[0.2em] sm:text-base">
            <span className="h-0.5 w-4 rounded bg-primary" />
            Vehicle Alerts
          </h1>
        </div>
        <span className="rounded-lg border border-border/70 px-2.5 py-1 text-xs font-medium tabular-nums">
          {activeAlerts.length} Active
        </span>
      </div>

      <div className="cockpit-scroll mt-3 min-h-0 flex-1 space-y-4 overflow-y-auto pr-1">
        {visible.length === 0 ? (
          <div
            data-testid="alerts-empty"
            className="flex h-full min-h-[140px] flex-col items-center justify-center gap-2 text-center text-muted-foreground"
          >
            <IconShieldCheck size={30} stroke={1.5} className="text-primary" />
            <p className="text-sm font-medium text-foreground">
              No active warnings
            </p>
            <p className="text-xs">
              Vehicle and driving alerts will appear here.
            </p>
          </div>
        ) : (
          <>
            {activeAlerts.length > 0 && (
              <div className="space-y-2">
                <h2 className="text-[11px] font-semibold uppercase tracking-[0.18em] text-muted-foreground">
                  Active Alerts
                </h2>
                <ul className="space-y-2">{activeAlerts.map(renderRow)}</ul>
              </div>
            )}

            {resolvedAlerts.length > 0 && (
              <div className="space-y-2">
                <h2 className="text-[11px] font-semibold uppercase tracking-[0.18em] text-muted-foreground">
                  Recent History (Resolved)
                </h2>
                <ul className="space-y-2 opacity-80">
                  {resolvedAlerts.map(renderRow)}
                </ul>
              </div>
            )}
          </>
        )}
      </div>
    </section>
  );
}
