import { useState } from "react";
import {
  IconBellOff,
  IconBrandInstagram,
  IconBrandWhatsapp,
  IconCheck,
  IconChecks,
  IconMessage,
  IconPhone,
  IconPhoneIncoming,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import {
  useCapabilities,
  useCockpitStore,
  useConnection,
  useDismissedIds,
  useNotifications,
  usePreferences,
  useReadNotificationIds,
  useWsState,
} from "@/store/cockpitStore";
import {
  formatNotificationPreview,
  getPhoneNotifications,
} from "@/lib/statusDerivations";
import type { NotificationItem } from "@shared/protocol/v1";

type FilterMode = "all" | "messages" | "calls";

function SourceIcon({ item }: { item: NotificationItem }) {
  if (item.category === "call") {
    return <IconPhone size={18} className="shrink-0 text-primary" />;
  }
  const src = item.source.toLowerCase();
  if (src.includes("whatsapp")) {
    return <IconBrandWhatsapp size={18} className="shrink-0 text-emerald-400" />;
  }
  if (src.includes("instagram")) {
    return <IconBrandInstagram size={18} className="shrink-0 text-pink-400" />;
  }
  return <IconMessage size={18} className="shrink-0 text-primary" />;
}

export function NotificationsView() {
  const ws = useWsState();
  const connection = useConnection();
  const capabilities = useCapabilities();
  const notifications = useNotifications();
  const prefs = usePreferences();
  const dismissedIds = useDismissedIds();
  const readIds = useReadNotificationIds();
  const clearedBeforeMs = useCockpitStore((s) => s.clearedNotificationsBeforeMs);
  const dismissLocally = useCockpitStore((s) => s.dismissNotificationLocally);
  const markRead = useCockpitStore((s) => s.markNotificationRead);
  const markAllRead = useCockpitStore((s) => s.markAllNotificationsRead);
  const clearHistory = useCockpitStore((s) => s.clearNotificationHistoryLocally);

  const [filter, setFilter] = useState<FilterMode>("all");

  const piOnline = ws.status === "connected" && Boolean(connection?.pi_connected);
  const hasAndroid = piOnline && Boolean(connection?.android_connected);
  const notifPermGranted = capabilities?.android_permissions.notifications ?? true;

  const allPhoneItems = getPhoneNotifications(
    notifications,
    dismissedIds,
    clearedBeforeMs,
  ).slice(0, prefs.historyLimit);

  const filtered = allPhoneItems.filter((item) => {
    if (filter === "messages") return item.category === "message";
    if (filter === "calls") return item.category === "call";
    return true;
  });

  const incomingCall = notifications?.incoming_call;
  const showIncomingCall =
    incomingCall &&
    incomingCall.lifecycle !== "removed" &&
    !dismissedIds.includes(incomingCall.id);

  return (
    <section
      data-testid="notifications-view"
      className="cockpit-panel flex min-h-0 flex-1 flex-col overflow-hidden rounded-2xl p-3 sm:p-5"
    >
      {/* Header + Filters + Actions */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-border/60 pb-3">
        <div>
          <h1 className="flex items-center gap-2.5 text-sm font-semibold uppercase tracking-[0.2em] sm:text-base">
            <span className="h-0.5 w-4 rounded bg-primary" />
            Notifications
          </h1>
          {(!piOnline || !hasAndroid || !notifPermGranted) && (
            <p className="mt-0.5 text-xs text-muted-foreground">
              {!piOnline
                ? "Dashboard disconnected"
                : !hasAndroid
                  ? "Phone disconnected"
                  : "Notification access unavailable"}
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-lg border border-border/70 bg-muted/40 p-0.5 text-xs">
            {(["all", "messages", "calls"] as const).map((f) => (
              <button
                key={f}
                type="button"
                onClick={() => setFilter(f)}
                className={`rounded-md px-2.5 py-1 capitalize transition ${
                  filter === f
                    ? "bg-primary/20 font-semibold text-primary"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {f}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => markAllRead(allPhoneItems.map((i) => i.id))}
            disabled={allPhoneItems.length === 0}
            className="flex h-8 items-center gap-1 rounded-lg border border-border/70 px-2.5 text-xs text-muted-foreground transition hover:bg-muted hover:text-foreground disabled:opacity-40"
          >
            <IconChecks size={15} />
            <span className="hidden sm:inline">Mark all read</span>
          </button>

          <button
            type="button"
            onClick={() => clearHistory(Date.now())}
            disabled={allPhoneItems.length === 0}
            className="flex h-8 items-center gap-1 rounded-lg border border-border/70 px-2.5 text-xs text-muted-foreground transition hover:bg-muted hover:text-foreground disabled:opacity-40"
          >
            <IconTrash size={15} />
            <span className="hidden sm:inline">Clear history</span>
          </button>
        </div>
      </div>

      {/* Active Incoming Call Banner (informational only — no unsupported call controls) */}
      {showIncomingCall && (
        <div
          data-testid="incoming-call-banner"
          className="mt-3 flex shrink-0 items-center justify-between gap-3 rounded-xl border border-primary/60 bg-primary/15 px-3.5 py-2.5"
        >
          <div className="flex min-w-0 items-center gap-3">
            <IconPhoneIncoming size={22} className="shrink-0 text-primary" />
            <div className="min-w-0">
              <div className="text-xs font-bold uppercase tracking-wider text-primary">
                Active Incoming Call · {incomingCall.source}
              </div>
              <div className="truncate text-sm font-semibold">
                {incomingCall.private
                  ? "Private caller"
                  : (incomingCall.sender ?? incomingCall.title ?? "Incoming call")}
              </div>
            </div>
          </div>
          <span className="shrink-0 rounded-md border border-primary/40 px-2.5 py-1 text-xs text-muted-foreground">
            Handle on phone
          </span>
        </div>
      )}

      {/* Contained scrollable notification list */}
      <div className="cockpit-scroll mt-3 min-h-0 flex-1 overflow-y-auto pr-1">
        {filtered.length === 0 ? (
          <div
            data-testid="notifications-empty"
            className="flex h-full min-h-[140px] flex-col items-center justify-center gap-2 text-center text-muted-foreground"
          >
            <IconBellOff size={28} stroke={1.5} />
            <p className="text-sm font-medium">No new notifications</p>
            <p className="text-xs">
              Messages and call events will appear here.
            </p>
          </div>
        ) : (
          <ul className="divide-y divide-border/50">
            {filtered.map((item) => {
              const isRead = readIds.includes(item.id);
              const preview = formatNotificationPreview(item, prefs);
              const timeStr = new Date(item.ts_ms).toLocaleTimeString([], {
                hour: "2-digit",
                minute: "2-digit",
                hour12: false,
              });
              const title = item.private
                ? item.source
                : (item.sender ?? item.title ?? item.source);

              return (
                <li
                  key={item.id}
                  data-testid={`notif-row-${item.id}`}
                  className={`flex items-center gap-3 py-2.5 transition ${
                    isRead ? "opacity-75" : ""
                  }`}
                >
                  <SourceIcon item={item} />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      {!isRead && (
                        <span className="size-1.5 shrink-0 rounded-full bg-primary" />
                      )}
                      <span className="truncate text-sm font-semibold">
                        {title}
                      </span>
                      <span className="shrink-0 text-[11px] text-muted-foreground">
                        {item.source}
                      </span>
                      <span className="ml-auto shrink-0 text-xs tabular-nums text-muted-foreground">
                        {timeStr}
                      </span>
                    </div>
                    {preview && (
                      <p className="mt-0.5 truncate text-xs text-muted-foreground">
                        {preview}
                      </p>
                    )}
                  </div>

                  <div className="flex shrink-0 items-center gap-1">
                    {!isRead && (
                      <button
                        type="button"
                        onClick={() => markRead(item.id)}
                        aria-label="Mark as read"
                        title="Mark as read"
                        className="grid h-7 w-7 place-items-center rounded text-muted-foreground hover:bg-muted hover:text-primary"
                      >
                        <IconCheck size={15} />
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => dismissLocally(item.id)}
                      aria-label="Dismiss locally"
                      title="Dismiss locally"
                      className="grid h-7 w-7 place-items-center rounded text-muted-foreground hover:bg-muted hover:text-foreground"
                    >
                      <IconX size={15} />
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </section>
  );
}
