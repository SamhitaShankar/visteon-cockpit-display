import { create } from "zustand";
import { persist } from "zustand/middleware";
import type {
  CockpitSnapshot,
  CockpitStatePatch,
  CommandResultPayload,
  CommandStatus,
} from "@shared/protocol/v1";

export type ViewId = "dashboard" | "notifications" | "alerts" | "settings";
export type ExpandedPanelId = "none" | "map" | "media";
export type ThemePreference = "dark" | "light" | "auto";
export type MapOrientation = "heading" | "north";

export interface SettingsPreferences {
  theme: ThemePreference;
  mapOrientation: MapOrientation;
  followVehicle: boolean;
  mapShowLabels: boolean;
  notifySms: boolean;
  notifyWhatsapp: boolean;
  notifyInstagram: boolean;
  notifyCalls: boolean;
  privacyHidePreviews: boolean;
  popupDurationSec: number;
  historyLimit: number;
}

export const DEFAULT_SETTINGS_PREFERENCES: SettingsPreferences = {
  theme: "dark",
  mapOrientation: "heading",
  followVehicle: true,
  mapShowLabels: true,
  notifySms: true,
  notifyWhatsapp: true,
  notifyInstagram: true,
  notifyCalls: true,
  privacyHidePreviews: false,
  popupDurationSec: 6,
  historyLimit: 30,
};

export type WsConnectionStatus =
  | "disconnected"
  | "connecting"
  | "connected"
  | "reconnecting";

export interface PendingCommand {
  req_id: string;
  cmd: string;
  status: CommandStatus | "pending";
  sent_at_ms: number;
  error?: string;
}

export interface WsLifecycleState {
  status: WsConnectionStatus;
  sessionId: string | null;
  lastRev: number;
  hasSnapshot: boolean;
  lastMessageMs: number | null;
  lastHeartbeatMs: number | null;
  lastError: string | null;
}

export interface CockpitStoreState {
  domain: CockpitSnapshot | null;
  ws: WsLifecycleState;
  pendingCommands: Record<string, PendingCommand>;
  activeView: ViewId;
  expandedPanel: ExpandedPanelId;
  preferences: SettingsPreferences;
  dismissedNotificationIds: string[];
  readNotificationIds: string[];
  clearedNotificationsBeforeMs: number | null;
  acknowledgedWarningIds: string[];
  dismissedWarningIds: string[];
  dismissedPopupKeys: string[];

  // Actions
  setActiveView: (view: ViewId) => void;
  setExpandedPanel: (panel: ExpandedPanelId) => void;
  updatePreferences: (patch: Partial<SettingsPreferences>) => void;
  resetPreferences: () => void;
  dismissNotificationLocally: (id: string) => void;
  markNotificationRead: (id: string) => void;
  markAllNotificationsRead: (ids: string[]) => void;
  clearNotificationHistoryLocally: (beforeMs?: number) => void;
  acknowledgeWarning: (id: string) => void;
  dismissWarningLocally: (id: string) => void;
  dismissPopupKey: (key: string) => void;
  setWsStatus: (status: WsConnectionStatus, error?: string | null) => void;
  recordHeartbeat: (sessionId: string, rev: number, tsMs: number) => void;
  applySnapshot: (
    sessionId: string,
    rev: number,
    snapshot: CockpitSnapshot,
  ) => void;
  applyPatch: (
    sessionId: string,
    rev: number,
    patch: CockpitStatePatch,
  ) => "applied" | "ignored_stale" | "needs_sync";
  registerPendingCommand: (reqId: string, cmd: string) => void;
  resolveCommandResult: (
    sessionId: string,
    result: CommandResultPayload,
  ) => void;
  timeoutCommand: (reqId: string) => void;
  clearPendingCommands: () => void;
  resetDomain: () => void;
}

const initialWsState: WsLifecycleState = {
  status: "disconnected",
  sessionId: null,
  lastRev: -1,
  hasSnapshot: false,
  lastMessageMs: null,
  lastHeartbeatMs: null,
  lastError: null,
};

export const useCockpitStore = create<CockpitStoreState>()(
  persist(
    (set, get) => ({
      domain: null,
      ws: initialWsState,
      pendingCommands: {},
      activeView: "dashboard",
      expandedPanel: "none",
      preferences: DEFAULT_SETTINGS_PREFERENCES,
      dismissedNotificationIds: [],
      readNotificationIds: [],
      clearedNotificationsBeforeMs: null,
      acknowledgedWarningIds: [],
      dismissedWarningIds: [],
      dismissedPopupKeys: [],

      setActiveView: (view) =>
        set({
          activeView: view,
          expandedPanel: view === "dashboard" ? get().expandedPanel : "none",
        }),

      setExpandedPanel: (panel) => set({ expandedPanel: panel }),

      updatePreferences: (patch) =>
        set((state) => ({
          preferences: {
            ...state.preferences,
            ...patch,
            popupDurationSec: Math.max(
              3,
              Math.min(12, patch.popupDurationSec ?? state.preferences.popupDurationSec),
            ),
            historyLimit: Math.max(
              10,
              Math.min(50, patch.historyLimit ?? state.preferences.historyLimit),
            ),
          },
        })),

      resetPreferences: () =>
        set({ preferences: DEFAULT_SETTINGS_PREFERENCES }),

      dismissNotificationLocally: (id) =>
        set((state) => ({
          dismissedNotificationIds: state.dismissedNotificationIds.includes(id)
            ? state.dismissedNotificationIds
            : [...state.dismissedNotificationIds.slice(-49), id],
          readNotificationIds: state.readNotificationIds.includes(id)
            ? state.readNotificationIds
            : [...state.readNotificationIds.slice(-99), id],
        })),

      markNotificationRead: (id) =>
        set((state) => ({
          readNotificationIds: state.readNotificationIds.includes(id)
            ? state.readNotificationIds
            : [...state.readNotificationIds.slice(-99), id],
        })),

      markAllNotificationsRead: (ids) =>
        set((state) => {
          const merged = new Set([...state.readNotificationIds, ...ids]);
          return { readNotificationIds: Array.from(merged).slice(-100) };
        }),

      clearNotificationHistoryLocally: (beforeMs = Date.now()) =>
        set({ clearedNotificationsBeforeMs: beforeMs }),

      acknowledgeWarning: (id) =>
        set((state) => ({
          acknowledgedWarningIds: state.acknowledgedWarningIds.includes(id)
            ? state.acknowledgedWarningIds
            : [...state.acknowledgedWarningIds.slice(-49), id],
        })),

      dismissWarningLocally: (id) =>
        set((state) => ({
          dismissedWarningIds: state.dismissedWarningIds.includes(id)
            ? state.dismissedWarningIds
            : [...state.dismissedWarningIds.slice(-49), id],
        })),

      dismissPopupKey: (key) =>
        set((state) => ({
          dismissedPopupKeys: state.dismissedPopupKeys.includes(key)
            ? state.dismissedPopupKeys
            : [...state.dismissedPopupKeys.slice(-99), key],
        })),

      setWsStatus: (status, error = null) =>
        set((state) => ({
          ws: {
            ...state.ws,
            status,
            lastError: error ?? state.ws.lastError,
          },
        })),

      recordHeartbeat: (sessionId, rev, tsMs) =>
        set((state) => {
          if (state.ws.sessionId && state.ws.sessionId !== sessionId) {
            return state;
          }
          return {
            ws: {
              ...state.ws,
              lastHeartbeatMs: tsMs,
              lastMessageMs: Date.now(),
              lastRev: Math.max(state.ws.lastRev, rev),
            },
          };
        }),

      applySnapshot: (sessionId, rev, snapshot) =>
        set({
          domain: snapshot,
          ws: {
            ...get().ws,
            sessionId,
            lastRev: rev,
            hasSnapshot: true,
            lastMessageMs: Date.now(),
            lastError: null,
          },
        }),

      applyPatch: (sessionId, rev, patch) => {
        const { ws, domain } = get();
        if (!ws.hasSnapshot || !domain) {
          return "needs_sync";
        }
        if (ws.sessionId !== sessionId) {
          return "needs_sync";
        }
        if (rev <= ws.lastRev) {
          return "ignored_stale";
        }
        if (rev > ws.lastRev + 1) {
          return "needs_sync";
        }

        const nextDomain: CockpitSnapshot = {
          connection: patch.connection ?? domain.connection,
          vehicle: patch.vehicle ?? domain.vehicle,
          sensors: patch.sensors ?? domain.sensors,
          navigation: patch.navigation ?? domain.navigation,
          route:
            patch.route === undefined
              ? domain.route
              : patch.route === null
                ? {
                    session_id: null,
                    route_id: null,
                    rev: null,
                    available: false,
                    transfer_status: "idle",
                    origin: null,
                    destination: null,
                    distance_m: null,
                    duration_s: null,
                    geojson: null,
                  }
                : patch.route,
          media: patch.media ?? domain.media,
          notifications: patch.notifications ?? domain.notifications,
          capabilities: patch.capabilities ?? domain.capabilities,
        };

        set({
          domain: nextDomain,
          ws: {
            ...ws,
            lastRev: rev,
            lastMessageMs: Date.now(),
          },
        });
        return "applied";
      },

      registerPendingCommand: (reqId, cmd) =>
        set((state) => ({
          pendingCommands: {
            ...state.pendingCommands,
            [reqId]: {
              req_id: reqId,
              cmd,
              status: "pending",
              sent_at_ms: Date.now(),
            },
          },
        })),

      resolveCommandResult: (sessionId, result) =>
        set((state) => {
          if (state.ws.sessionId && state.ws.sessionId !== sessionId) {
            return state;
          }
          const existing = state.pendingCommands[result.req_id];
          if (!existing) {
            return state;
          }
          return {
            pendingCommands: {
              ...state.pendingCommands,
              [result.req_id]: {
                ...existing,
                status: result.status,
                error: result.ok
                  ? undefined
                  : (result.message ?? result.code ?? "Command failed"),
              },
            },
          };
        }),

      timeoutCommand: (reqId) =>
        set((state) => {
          const existing = state.pendingCommands[reqId];
          if (!existing || existing.status !== "pending") {
            return state;
          }
          return {
            pendingCommands: {
              ...state.pendingCommands,
              [reqId]: {
                ...existing,
                status: "timed_out",
                error: "Command timed out",
              },
            },
          };
        }),

      clearPendingCommands: () => set({ pendingCommands: {} }),

      resetDomain: () =>
        set({
          domain: null,
          ws: initialWsState,
          pendingCommands: {},
          expandedPanel: "none",
        }),
    }),
    {
      name: "visteon-cockpit-prefs",
      partialize: (state) => ({
        preferences: state.preferences,
        dismissedNotificationIds: state.dismissedNotificationIds,
        readNotificationIds: state.readNotificationIds,
        clearedNotificationsBeforeMs: state.clearedNotificationsBeforeMs,
        acknowledgedWarningIds: state.acknowledgedWarningIds,
        dismissedWarningIds: state.dismissedWarningIds,
      }),
    },
  ),
);

// Narrow selectors
export const useActiveView = () => useCockpitStore((s) => s.activeView);
export const useSetActiveView = () => useCockpitStore((s) => s.setActiveView);
export const useExpandedPanel = () => useCockpitStore((s) => s.expandedPanel);
export const useSetExpandedPanel = () => useCockpitStore((s) => s.setExpandedPanel);
export const usePreferences = () => useCockpitStore((s) => s.preferences);
export const useUpdatePreferences = () => useCockpitStore((s) => s.updatePreferences);
export const useWsState = () => useCockpitStore((s) => s.ws);
export const useConnection = () => useCockpitStore((s) => s.domain?.connection ?? null);
export const useVehicle = () => useCockpitStore((s) => s.domain?.vehicle ?? null);
export const useSensors = () => useCockpitStore((s) => s.domain?.sensors ?? null);
export const useNavigation = () => useCockpitStore((s) => s.domain?.navigation ?? null);
export const useRoute = () => useCockpitStore((s) => s.domain?.route ?? null);
export const useMedia = () => useCockpitStore((s) => s.domain?.media ?? null);
export const useNotifications = () => useCockpitStore((s) => s.domain?.notifications ?? null);
export const useCapabilities = () => useCockpitStore((s) => s.domain?.capabilities ?? null);
export const useDismissedIds = () => useCockpitStore((s) => s.dismissedNotificationIds);
export const useReadNotificationIds = () => useCockpitStore((s) => s.readNotificationIds);
export const useAcknowledgedWarningIds = () => useCockpitStore((s) => s.acknowledgedWarningIds);
export const useDismissedWarningIds = () => useCockpitStore((s) => s.dismissedWarningIds);
export const useDismissedPopupKeys = () => useCockpitStore((s) => s.dismissedPopupKeys);
export const usePendingCommands = () => useCockpitStore((s) => s.pendingCommands);
