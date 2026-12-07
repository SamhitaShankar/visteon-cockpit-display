import type {
  CapabilitiesState,
  ConnectionState,
  NotificationItem,
  NotificationsState,
  SensorReading,
  SensorsState,
  VehicleState,
  WarningItem,
} from "@shared/protocol/v1";
import type { SettingsPreferences, WsLifecycleState } from "@/store/cockpitStore";

export type StatusTone = "cyan" | "amber" | "red" | "neutral" | "sim";

export interface DerivedBluetoothStatus {
  state:
    | "pi_unavailable"
    | "connecting"
    | "reconnecting"
    | "connected_rfcomm"
    | "connected_ble"
    | "connected_demo"
    | "connected"
    | "bt_unavailable"
    | "disconnected";
  label: string;
  shortLabel: string;
  tone: StatusTone;
  connected: boolean;
}

export function deriveBluetoothStatus(
  ws: WsLifecycleState,
  connection: ConnectionState | null,
): DerivedBluetoothStatus {
  if (ws.status === "connecting" && !ws.hasSnapshot) {
    return {
      state: "connecting",
      label: "Connecting",
      shortLabel: "Connecting",
      tone: "amber",
      connected: false,
    };
  }
  if (ws.status === "reconnecting") {
    return {
      state: "reconnecting",
      label: "Reconnecting",
      shortLabel: "Reconnecting",
      tone: "amber",
      connected: false,
    };
  }
  if (ws.status !== "connected" || !connection || !connection.pi_connected) {
    return {
      state: "pi_unavailable",
      label: "Dashboard Offline",
      shortLabel: "Offline",
      tone: "red",
      connected: false,
    };
  }
  if (!connection.android_available && !connection.android_connected) {
    return {
      state: "bt_unavailable",
      label: "Bluetooth Unavailable",
      shortLabel: "BT Unavail",
      tone: "neutral",
      connected: false,
    };
  }
  if (!connection.android_connected) {
    return {
      state: "disconnected",
      label: "Disconnected",
      shortLabel: "Disconnected",
      tone: "amber",
      connected: false,
    };
  }

  const deviceName = connection.device_name?.trim() || "Bluetooth Device";
  if (connection.source_mode === "demo" || connection.transport === "demo") {
    return {
      state: "connected_demo",
      label: deviceName,
      shortLabel: deviceName,
      tone: "cyan",
      connected: true,
    };
  }
  if (connection.transport === "rfcomm") {
    return {
      state: "connected_rfcomm",
      label: `${deviceName} (Classic)`,
      shortLabel: deviceName,
      tone: "cyan",
      connected: true,
    };
  }
  if (connection.transport === "ble") {
    return {
      state: "connected_ble",
      label: `${deviceName} (BLE)`,
      shortLabel: deviceName,
      tone: "cyan",
      connected: true,
    };
  }
  return {
    state: "connected",
    label: deviceName,
    shortLabel: deviceName,
    tone: "cyan",
    connected: true,
  };
}

export interface DerivedGpsStatus {
  state:
    | "offline"
    | "permission_denied"
    | "simulated"
    | "active"
    | "stale"
    | "unavailable"
    | "unknown";
  label: string;
  shortLabel: string;
  tone: StatusTone;
}

const GPS_STALE_THRESHOLD_MS = 15_000;

export function deriveGpsStatus(
  ws: WsLifecycleState,
  connection: ConnectionState | null,
  vehicle: VehicleState | null,
  capabilities: CapabilitiesState | null,
  nowMs: number = Date.now(),
): DerivedGpsStatus {
  if (ws.status !== "connected" || !connection || !connection.pi_connected) {
    return {
      state: "offline",
      label: "GPS Offline",
      shortLabel: "GPS Off",
      tone: "neutral",
    };
  }
  if (!connection.android_connected) {
    return {
      state: "unavailable",
      label: "GPS Unavailable",
      shortLabel: "No GPS",
      tone: "neutral",
    };
  }
  if (capabilities && !capabilities.android_permissions.location) {
    return {
      state: "permission_denied",
      label: "GPS Permission Denied",
      shortLabel: "GPS Denied",
      tone: "red",
    };
  }
  if (!vehicle) {
    return {
      state: "unknown",
      label: "GPS Unknown",
      shortLabel: "GPS ?",
      tone: "neutral",
    };
  }
  if (vehicle.simulated && connection.source_mode !== "demo") {
    return {
      state: "simulated",
      label: "GPS Simulated",
      shortLabel: "GPS Sim",
      tone: "sim",
    };
  }
  if (capabilities && !capabilities.android_permissions.gps_available && !vehicle.gps_valid) {
    return {
      state: "unavailable",
      label: "GPS Unavailable",
      shortLabel: "No GPS",
      tone: "amber",
    };
  }
  if (!vehicle.gps_valid) {
    return {
      state: "unavailable",
      label: "GPS Unavailable",
      shortLabel: "No GPS",
      tone: "amber",
    };
  }
  if (
    vehicle.gps_ts_ms !== null &&
    nowMs - vehicle.gps_ts_ms > GPS_STALE_THRESHOLD_MS &&
    connection.source_mode !== "demo"
  ) {
    return {
      state: "stale",
      label: "GPS Stale",
      shortLabel: "GPS Stale",
      tone: "amber",
    };
  }
  if (vehicle.lat === null || vehicle.lon === null) {
    return {
      state: "unknown",
      label: "GPS Unknown",
      shortLabel: "GPS ?",
      tone: "neutral",
    };
  }
  return {
    state: "active",
    label: "GPS Active",
    shortLabel: "GPS Active",
    tone: "cyan",
  };
}

export type SensorKind = "fuel" | "battery" | "engine_temp";

export interface DerivedSensorStatus {
  state:
    | "unavailable"
    | "stale"
    | "critical"
    | "warning"
    | "normal";
  label: string;
  tone: StatusTone;
  displayValue: string;
  filledSegments: number;
}

export function deriveSensorStatus(
  reading: SensorReading | null | undefined,
  kind: SensorKind,
): DerivedSensorStatus {
  if (!reading || !reading.available || !reading.valid || reading.value === null) {
    return {
      state: "unavailable",
      label: "Unavailable",
      tone: "neutral",
      displayValue: "—",
      filledSegments: 0,
    };
  }

  const val = reading.value;
  const displayValue = `${Math.round(val)}`;
  const filledSegments =
    kind === "fuel" ? Math.max(0, Math.min(10, Math.round(val / 10))) : 0;

  if (!reading.fresh) {
    return {
      state: "stale",
      label: "Stale",
      tone: "amber",
      displayValue,
      filledSegments,
    };
  }

  if (kind === "fuel") {
    if (val <= 10) {
      return { state: "critical", label: "Critical", tone: "red", displayValue, filledSegments };
    }
    if (val <= 20) {
      return { state: "warning", label: "Low", tone: "amber", displayValue, filledSegments };
    }
    return { state: "normal", label: "Normal", tone: "cyan", displayValue, filledSegments };
  }

  if (kind === "battery") {
    if (val <= 10) {
      return { state: "critical", label: "Critical", tone: "red", displayValue, filledSegments };
    }
    if (val <= 20) {
      return { state: "warning", label: "Low", tone: "amber", displayValue, filledSegments };
    }
    return { state: "normal", label: "Normal", tone: "cyan", displayValue, filledSegments };
  }

  // engine_temp (°C)
  if (val >= 115) {
    return { state: "critical", label: "Overheating", tone: "red", displayValue, filledSegments };
  }
  if (val >= 105) {
    return { state: "warning", label: "High Temp", tone: "amber", displayValue, filledSegments };
  }
  return { state: "normal", label: "Normal", tone: "cyan", displayValue, filledSegments };
}

export function deriveSystemSummary(
  ws: WsLifecycleState,
  connection: ConnectionState | null,
  vehicle: VehicleState | null,
  sensors: SensorsState | null,
  warnings: WarningItem[],
): { label: string; detail: string; tone: StatusTone } {
  if (ws.status === "connecting" && !ws.hasSnapshot) {
    return {
      label: "Connecting",
      detail: "Starting dashboard connection.",
      tone: "amber",
    };
  }
  if (ws.status === "reconnecting") {
    return {
      label: "Reconnecting",
      detail: "Restoring dashboard connection.",
      tone: "amber",
    };
  }
  if (ws.status !== "connected" || !connection || !connection.pi_connected) {
    return {
      label: "Dashboard disconnected",
      detail: "Waiting for vehicle connection.",
      tone: "red",
    };
  }
  const activeWarnings = warnings.filter((w) => w.active);
  const critical = activeWarnings.find((w) => w.severity === "critical");
  if (critical) {
    return {
      label: critical.message,
      detail: "Critical alert active.",
      tone: "red",
    };
  }
  if (!connection.android_connected) {
    return {
      label: "Phone disconnected",
      detail: "Navigation and phone notifications unavailable.",
      tone: "amber",
    };
  }
  if (!vehicle?.gps_valid) {
    return {
      label: "GPS unavailable",
      detail: "Waiting for satellite fix.",
      tone: "amber",
    };
  }
  const warn = activeWarnings.find((w) => w.severity === "warning");
  if (warn) {
    return {
      label: warn.message,
      detail: "Check Vehicle Alerts for details.",
      tone: "amber",
    };
  }
  const infoWarn = activeWarnings.find((w) => w.severity === "info");
  if (infoWarn) {
    return {
      label: infoWarn.message,
      detail: "Check Vehicle Alerts for details.",
      tone: "neutral",
    };
  }
  if (connection.sensors_available) {
    const missingSensors: string[] = [];
    if (!sensors?.fuel.available) missingSensors.push("Fuel");
    if (!sensors?.battery.available) missingSensors.push("Battery");
    if (!sensors?.engine_temp.available) missingSensors.push("Engine temperature");
    if (missingSensors.length === 1) {
      return {
        label: `${missingSensors[0]} unavailable`,
        detail: "Other vehicle instruments active.",
        tone: "neutral",
      };
    }
    if (missingSensors.length > 1) {
      return {
        label: "Sensor readings unavailable",
        detail: `${missingSensors.join(", ")} unavailable.`,
        tone: "neutral",
      };
    }
  }
  return {
    label: "All systems normal",
    detail:
      connection.source_mode === "demo"
        ? "Demo simulation active."
        : "Ready for driving.",
    tone: "cyan",
  };
}

// Haversine distance in meters between [lon, lat] pairs
export function haversineMeters(
  a: readonly [number, number],
  b: readonly [number, number],
): number {
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  const R = 6_371_000;
  const dLat = toRad(b[1] - a[1]);
  const dLon = toRad(b[0] - a[0]);
  const lat1 = toRad(a[1]);
  const lat2 = toRad(b[1]);
  const sinDLat = Math.sin(dLat / 2);
  const sinDLon = Math.sin(dLon / 2);
  const h =
    sinDLat * sinDLat + Math.cos(lat1) * Math.cos(lat2) * sinDLon * sinDLon;
  return 2 * R * Math.atan2(Math.sqrt(h), Math.sqrt(1 - h));
}

export function splitRouteByProgress(
  coordinates: ReadonlyArray<readonly [number, number]>,
  progressPct: number | null,
  traveledMeters: number | null,
  totalMeters: number | null,
): {
  traveled: Array<[number, number]>;
  remaining: Array<[number, number]>;
} {
  if (coordinates.length < 2) {
    return { traveled: [], remaining: coordinates.map(([x, y]) => [x, y]) };
  }

  const segLengths: number[] = [];
  let geomTotal = 0;
  for (let i = 0; i < coordinates.length - 1; i++) {
    const len = haversineMeters(coordinates[i], coordinates[i + 1]);
    segLengths.push(len);
    geomTotal += len;
  }

  if (geomTotal <= 0) {
    return { traveled: [], remaining: coordinates.map(([x, y]) => [x, y]) };
  }

  let ratio = 0;
  if (
    traveledMeters !== null &&
    totalMeters !== null &&
    totalMeters > 0
  ) {
    ratio = Math.max(0, Math.min(1, traveledMeters / totalMeters));
  } else if (progressPct !== null) {
    ratio = Math.max(0, Math.min(1, progressPct / 100));
  }

  if (ratio <= 0) {
    return { traveled: [], remaining: coordinates.map(([x, y]) => [x, y]) };
  }
  if (ratio >= 1) {
    return { traveled: coordinates.map(([x, y]) => [x, y]), remaining: [] };
  }

  const targetDist = geomTotal * ratio;
  let acc = 0;
  const traveled: Array<[number, number]> = [[coordinates[0][0], coordinates[0][1]]];
  const remaining: Array<[number, number]> = [];

  for (let i = 0; i < segLengths.length; i++) {
    const segLen = segLengths[i];
    const start = coordinates[i];
    const end = coordinates[i + 1];

    if (acc + segLen <= targetDist) {
      traveled.push([end[0], end[1]]);
      acc += segLen;
    } else {
      const localT = segLen > 0 ? (targetDist - acc) / segLen : 0;
      const splitPt: [number, number] = [
        start[0] + (end[0] - start[0]) * localT,
        start[1] + (end[1] - start[1]) * localT,
      ];
      traveled.push(splitPt);
      remaining.push(splitPt);
      for (let j = i + 1; j < coordinates.length; j++) {
        remaining.push([coordinates[j][0], coordinates[j][1]]);
      }
      break;
    }
  }

  return { traveled, remaining };
}

export function isPhoneNotification(item: NotificationItem): boolean {
  return item.category === "call" || item.category === "message";
}

export function isPhoneNotificationAllowed(
  item: NotificationItem,
  prefs: SettingsPreferences,
): boolean {
  if (!isPhoneNotification(item)) return false;
  if (item.category === "call") return prefs.notifyCalls;
  const src = item.source.toLowerCase();
  if (src.includes("whatsapp")) return prefs.notifyWhatsapp;
  if (src.includes("instagram")) return prefs.notifyInstagram;
  if (src.includes("sms") || src.includes("message")) return prefs.notifySms;
  return true;
}

export function formatNotificationPreview(
  item: NotificationItem,
  prefs: SettingsPreferences,
): string | null {
  if (item.private || prefs.privacyHidePreviews) {
    return "Private notification";
  }
  return item.preview;
}

export function getPhoneNotifications(
  notifications: NotificationsState | null,
  dismissedIds: string[],
  clearedBeforeMs: number | null,
): NotificationItem[] {
  if (!notifications) return [];
  const combined = [...notifications.active, ...notifications.history];
  const seen = new Set<string>();
  const result: NotificationItem[] = [];
  for (const item of combined) {
    if (!isPhoneNotification(item)) continue;
    if (item.lifecycle === "removed") continue;
    if (item.dismissed_locally || dismissedIds.includes(item.id)) continue;
    if (clearedBeforeMs !== null && item.ts_ms <= clearedBeforeMs) continue;
    if (seen.has(item.id)) continue;
    seen.add(item.id);
    result.push(item);
  }
  return result.sort((a, b) => b.ts_ms - a.ts_ms);
}

export function getUnreadPhoneCount(
  items: NotificationItem[],
  readIds: string[],
  incomingCall: NotificationItem | null,
): number {
  let count = items.filter((n) => !readIds.includes(n.id)).length;
  if (
    incomingCall &&
    incomingCall.lifecycle !== "removed" &&
    !readIds.includes(incomingCall.id) &&
    !items.some((i) => i.id === incomingCall.id)
  ) {
    count += 1;
  }
  return count;
}

export function getHighestWarningSeverity(
  warnings: WarningItem[],
  dismissedWarningIds: string[],
): "critical" | "warning" | "info" | null {
  const active = warnings.filter(
    (w) => w.active && !dismissedWarningIds.includes(w.id),
  );
  if (active.some((w) => w.severity === "critical")) return "critical";
  if (active.some((w) => w.severity === "warning")) return "warning";
  if (active.some((w) => w.severity === "info")) return "info";
  return null;
}

export type ActivePopupEvent =
  | {
      kind: "warning";
      key: string;
      severity: "critical" | "warning" | "info";
      warning: WarningItem;
    }
  | {
      kind: "call";
      key: string;
      severity: "urgent";
      notification: NotificationItem;
    }
  | {
      kind: "message";
      key: string;
      severity: "normal";
      notification: NotificationItem;
    };

export function selectActivePopup(params: {
  notifications: NotificationsState | null;
  prefs: SettingsPreferences;
  dismissedPopupKeys: string[];
  dismissedNotificationIds: string[];
  acknowledgedWarningIds: string[];
  nowMs?: number;
}): ActivePopupEvent | null {
  const {
    notifications,
    prefs,
    dismissedPopupKeys,
    dismissedNotificationIds,
    acknowledgedWarningIds,
    nowMs = Date.now(),
  } = params;

  if (!notifications) return null;

  const activeWarnings = notifications.warnings.filter((w) => w.active);

  // 1. Critical vehicle warnings (cannot be silently disabled or hidden while active)
  const criticalWarning = activeWarnings.find((w) => w.severity === "critical");
  if (criticalWarning) {
    return {
      kind: "warning",
      key: `warn:${criticalWarning.id}:${criticalWarning.ts_ms}`,
      severity: "critical",
      warning: criticalWarning,
    };
  }

  // 2. High-severity driving warnings
  const drivingWarning = activeWarnings.find(
    (w) =>
      w.category === "driving" &&
      w.severity === "warning" &&
      !acknowledgedWarningIds.includes(w.id) &&
      !dismissedPopupKeys.includes(`warn:${w.id}:${w.ts_ms}`),
  );
  if (drivingWarning) {
    return {
      kind: "warning",
      key: `warn:${drivingWarning.id}:${drivingWarning.ts_ms}`,
      severity: "warning",
      warning: drivingWarning,
    };
  }

  // 3. Incoming calls
  const call = notifications.incoming_call;
  if (
    call &&
    call.lifecycle !== "removed" &&
    prefs.notifyCalls &&
    !dismissedNotificationIds.includes(call.id) &&
    !dismissedPopupKeys.includes(`call:${call.id}:${call.ts_ms}`) &&
    (call.expires_ms === null || call.expires_ms > nowMs)
  ) {
    return {
      kind: "call",
      key: `call:${call.id}:${call.ts_ms}`,
      severity: "urgent",
      notification: call,
    };
  }

  // 4. Other active vehicle/system warnings
  const otherWarning = activeWarnings.find(
    (w) =>
      w.severity === "warning" &&
      !acknowledgedWarningIds.includes(w.id) &&
      !dismissedPopupKeys.includes(`warn:${w.id}:${w.ts_ms}`),
  );
  if (otherWarning) {
    return {
      kind: "warning",
      key: `warn:${otherWarning.id}:${otherWarning.ts_ms}`,
      severity: "warning",
      warning: otherWarning,
    };
  }

  // 5. Ordinary phone messages within popup duration & not expired
  const popupMaxAgeMs = prefs.popupDurationSec * 1000;
  const candidateMsg = notifications.active.find((n) => {
    if (n.category !== "message") return false;
    if (n.lifecycle === "removed") return false;
    if (!isPhoneNotificationAllowed(n, prefs)) return false;
    if (n.dismissed_locally || dismissedNotificationIds.includes(n.id)) return false;
    const key = `msg:${n.id}:${n.ts_ms}`;
    if (dismissedPopupKeys.includes(key)) return false;
    if (n.expires_ms !== null && n.expires_ms <= nowMs) return false;
    if (nowMs - n.ts_ms > popupMaxAgeMs) return false;
    return true;
  });

  if (candidateMsg) {
    return {
      kind: "message",
      key: `msg:${candidateMsg.id}:${candidateMsg.ts_ms}`,
      severity: "normal",
      notification: candidateMsg,
    };
  }

  return null;
}
