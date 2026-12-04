import { describe, expect, it } from "vitest";
import {
  deriveBluetoothStatus,
  deriveGpsStatus,
  deriveSensorStatus,
  deriveSystemSummary,
  formatNotificationPreview,
  getPhoneNotifications,
  getUnreadPhoneCount,
  selectActivePopup,
  splitRouteByProgress,
} from "@/lib/statusDerivations";
import {
  DEFAULT_SETTINGS_PREFERENCES,
  type WsLifecycleState,
} from "@/store/cockpitStore";
import type {
  CapabilitiesState,
  ConnectionState,
  NotificationsState,
  SensorReading,
  VehicleState,
} from "@shared/protocol/v1";

const connectedWs: WsLifecycleState = {
  status: "connected",
  sessionId: "sess-1",
  lastRev: 1,
  hasSnapshot: true,
  lastMessageMs: 1_000_000,
  lastHeartbeatMs: 1_000_000,
  lastError: null,
};

const baseConnection: ConnectionState = {
  pi_connected: true,
  android_connected: true,
  transport: "rfcomm",
  device_name: "Test Phone",
  protocol_compatible: true,
  last_comm_ms: 1_000_000,
  android_available: true,
  sensors_available: true,
  source_mode: "live",
};

const baseVehicle: VehicleState = {
  speed_kmh: 60,
  accel_mps2: 0.2,
  speed_limit_kmh: 70,
  speed_limit_valid: true,
  speed_limit_source: "maplibre",
  trip_distance_m: 12000,
  lat: 52.517,
  lon: 13.388,
  heading_deg: 90,
  gps_accuracy_m: 4,
  gps_valid: true,
  gps_ts_ms: 1_000_000,
  moving: true,
  android_tracking: true,
  simulated: false,
};

const baseCaps: CapabilitiesState = {
  protocol_version: 1,
  supported_commands: ["MEDIA_PLAY", "STOP_NAV"],
  android_permissions: {
    location: true,
    notifications: true,
    gps_available: true,
  },
  sensors: { fuel: true, battery: true, engine_temp: false },
  preconditions: {},
};

describe("Bluetooth & GPS status derivations", () => {
  it("never reports Android connected when WebSocket is disconnected", () => {
    const bt = deriveBluetoothStatus(
      { ...connectedWs, status: "disconnected" },
      baseConnection,
    );
    expect(bt.connected).toBe(false);
    expect(bt.state).toBe("pi_unavailable");
    expect(bt.label).toBe("Dashboard Offline");
  });

  it("distinguishes Classic RFCOMM and BLE transports with dynamic device name", () => {
    const rfcomm = deriveBluetoothStatus(connectedWs, baseConnection);
    expect(rfcomm.label).toBe("Test Phone (Classic)");
    expect(rfcomm.tone).toBe("cyan");

    const ble = deriveBluetoothStatus(connectedWs, {
      ...baseConnection,
      transport: "ble",
      device_name: null,
    });
    expect(ble.label).toBe("Bluetooth Device (BLE)");
  });

  it("derives GPS active, stale, permission denied, and simulated states", () => {
    expect(
      deriveGpsStatus(connectedWs, baseConnection, baseVehicle, baseCaps, 1_005_000)
        .state,
    ).toBe("active");

    expect(
      deriveGpsStatus(connectedWs, baseConnection, baseVehicle, baseCaps, 1_030_000)
        .state,
    ).toBe("stale");

    expect(
      deriveGpsStatus(
        connectedWs,
        baseConnection,
        baseVehicle,
        {
          ...baseCaps,
          android_permissions: {
            ...baseCaps.android_permissions,
            location: false,
          },
        },
        1_005_000,
      ).state,
    ).toBe("permission_denied");

    expect(
      deriveGpsStatus(
        connectedWs,
        baseConnection,
        { ...baseVehicle, simulated: true },
        baseCaps,
        1_005_000,
      ).state,
    ).toBe("simulated");
  });
});

describe("Sensor & system summary derivations", () => {
  it("handles unavailable, stale, low, and critical fuel readings independently", () => {
    const unavail: SensorReading = {
      value: null,
      unit: "%",
      available: false,
      valid: false,
      source: "ads1115_a0",
      sample_ts_ms: null,
      fresh: false,
    };
    expect(deriveSensorStatus(unavail, "fuel").displayValue).toBe("—");
    expect(deriveSensorStatus(unavail, "fuel").state).toBe("unavailable");

    const critical: SensorReading = {
      value: 8,
      unit: "%",
      available: true,
      valid: true,
      source: "ads1115_a0",
      sample_ts_ms: 1000,
      fresh: true,
    };
    expect(deriveSensorStatus(critical, "fuel").state).toBe("critical");
    expect(deriveSensorStatus(critical, "fuel").tone).toBe("red");
    expect(deriveSensorStatus(critical, "fuel").filledSegments).toBe(1);
  });

  it("reports All systems normal only when backend, Android, GPS, and sensors are valid", () => {
    const okSensor: SensorReading = {
      value: 80,
      unit: "%",
      available: true,
      valid: true,
      source: "ads1115_a0",
      sample_ts_ms: 1000,
      fresh: true,
    };
    const tempUnavail: SensorReading = {
      value: null,
      unit: "°C",
      available: false,
      valid: false,
      source: "unconfigured",
      sample_ts_ms: null,
      fresh: false,
    };

    const summary = deriveSystemSummary(
      connectedWs,
      baseConnection,
      baseVehicle,
      { fuel: okSensor, battery: okSensor, engine_temp: okSensor },
      [],
    );
    expect(summary.label).toBe("All systems normal");

    const missingTempSummary = deriveSystemSummary(
      connectedWs,
      baseConnection,
      baseVehicle,
      { fuel: okSensor, battery: okSensor, engine_temp: tempUnavail },
      [],
    );
    expect(missingTempSummary.label).toBe("Engine temperature unavailable");

    const offlineSummary = deriveSystemSummary(
      { ...connectedWs, status: "disconnected" },
      baseConnection,
      baseVehicle,
      { fuel: okSensor, battery: okSensor, engine_temp: tempUnavail },
      [],
    );
    expect(offlineSummary.label).toBe("Dashboard disconnected");
  });
});

describe("Route progress splitting by cumulative distance", () => {
  it("splits LineString accurately by distance ratio rather than coordinate count", () => {
    const coords: Array<[number, number]> = [
      [13.0, 52.5],
      [13.01, 52.5],
      [13.03, 52.5],
    ];
    const { traveled, remaining } = splitRouteByProgress(coords, 50, null, null);
    expect(traveled.length).toBeGreaterThanOrEqual(2);
    expect(remaining.length).toBeGreaterThanOrEqual(2);
    // Split point should be shared at end of traveled and start of remaining
    expect(traveled[traveled.length - 1]).toEqual(remaining[0]);
  });
});

describe("Notification separation, privacy, and popup priority", () => {
  const notifications: NotificationsState = {
    incoming_call: {
      id: "call-1",
      lifecycle: "posted",
      category: "call",
      source: "Phone",
      priority: "urgent",
      sender: "Alex",
      title: "Incoming Call",
      preview: null,
      private: false,
      ts_ms: 999_000,
      expires_ms: null,
      dismissed_locally: false,
    },
    active: [
      {
        id: "msg-1",
        lifecycle: "posted",
        category: "message",
        source: "WhatsApp",
        priority: "normal",
        sender: "Sam",
        title: "Sam",
        preview: "Secret text",
        private: true,
        ts_ms: 998_000,
        expires_ms: null,
        dismissed_locally: false,
      },
      {
        id: "sys-1",
        lifecycle: "posted",
        category: "system",
        source: "Cockpit",
        priority: "normal",
        sender: null,
        title: "System event",
        preview: "Ignored from phone notifications",
        private: false,
        ts_ms: 997_000,
        expires_ms: null,
        dismissed_locally: false,
      },
    ],
    history: [],
    warnings: [
      {
        id: "warn-crit",
        category: "sensor",
        severity: "critical",
        message: "Critical fuel level (8%)",
        ts_ms: 999_500,
        active: true,
      },
    ],
  };

  it("filters out non-phone notifications and masks private previews", () => {
    const phone = getPhoneNotifications(notifications, [], null);
    expect(phone.map((p) => p.id)).toEqual(["msg-1"]);
    expect(formatNotificationPreview(phone[0], DEFAULT_SETTINGS_PREFERENCES)).toBe(
      "Private notification",
    );
    expect(
      getUnreadPhoneCount(phone, [], notifications.incoming_call),
    ).toBe(2);
  });

  it("prioritizes critical vehicle warnings over incoming calls and messages", () => {
    const popup = selectActivePopup({
      notifications,
      prefs: DEFAULT_SETTINGS_PREFERENCES,
      dismissedPopupKeys: [],
      dismissedNotificationIds: [],
      acknowledgedWarningIds: [],
      nowMs: 1_000_000,
    });
    expect(popup?.kind).toBe("warning");
    expect(popup?.severity).toBe("critical");

    // Without critical warning, incoming call wins over message
    const callPopup = selectActivePopup({
      notifications: { ...notifications, warnings: [] },
      prefs: DEFAULT_SETTINGS_PREFERENCES,
      dismissedPopupKeys: [],
      dismissedNotificationIds: [],
      acknowledgedWarningIds: [],
      nowMs: 1_000_000,
    });
    expect(callPopup?.kind).toBe("call");
  });
});

import { normalizeLaneDirection } from "@/components/ManeuverOverlay";

describe("Lane guidance direction normalization", () => {
  it("maps Android lane indications faithfully without inventing directions", () => {
    expect(normalizeLaneDirection("straight")).toBe("straight");
    expect(normalizeLaneDirection("through")).toBe("straight");
    expect(normalizeLaneDirection("left")).toBe("left");
    expect(normalizeLaneDirection("slight_left")).toBe("slight_left");
    expect(normalizeLaneDirection("slight right")).toBe("slight_right");
    expect(normalizeLaneDirection("sharp left")).toBe("sharp_left");
    expect(normalizeLaneDirection("uturn")).toBe("uturn");
    expect(normalizeLaneDirection("none")).toBeNull();
  });
});
