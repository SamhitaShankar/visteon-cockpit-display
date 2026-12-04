import type {
  BrowserCommandPayload,
  CockpitSnapshot,
} from "@shared/protocol/v1";
import { useCockpitStore } from "@/store/cockpitStore";

const DEMO_SESSION_ID = "demo-session-1";

export function isDemoModeEnabled(): boolean {
  if (import.meta.env.VITE_DEMO_MODE === "true") return true;
  if (typeof window !== "undefined") {
    const params = new URLSearchParams(window.location.search);
    if (params.get("demo") === "1") return true;
  }
  return false;
}

function createInitialDemoSnapshot(now: number): CockpitSnapshot {
  return {
    connection: {
      pi_connected: true,
      android_connected: true,
      transport: "demo",
      device_name: "Pixel 8 Pro",
      protocol_compatible: true,
      last_comm_ms: now,
      android_available: true,
      sensors_available: true,
      source_mode: "demo",
    },
    vehicle: {
      speed_kmh: 64,
      accel_mps2: 0.4,
      speed_limit_kmh: 70,
      speed_limit_valid: true,
      speed_limit_source: "demo",
      trip_distance_m: 24800,
      lat: 52.517,
      lon: 13.388,
      heading_deg: 90,
      gps_accuracy_m: 3.5,
      gps_valid: true,
      gps_ts_ms: now,
      moving: true,
      android_tracking: true,
      simulated: true,
    },
    sensors: {
      fuel: {
        value: 78,
        unit: "%",
        available: true,
        valid: true,
        source: "demo_ads1115_a0",
        sample_ts_ms: now,
        fresh: true,
      },
      battery: {
        value: 82,
        unit: "%",
        available: true,
        valid: true,
        source: "demo_ads1115_a1",
        sample_ts_ms: now,
        fresh: true,
      },
      engine_temp: {
        value: null,
        unit: "°C",
        available: false,
        valid: false,
        source: "unconfigured",
        sample_ts_ms: null,
        fresh: false,
      },
    },
    navigation: {
      active: true,
      session_id: "demo-nav-1",
      route_id: "demo-route-1",
      route_rev: 1,
      destination: "Alexanderplatz",
      current_road: "Unter den Linden",
      next_road: "Friedrichstraße",
      maneuver_type: "turn",
      maneuver_modifier: "left",
      instruction: "Turn left onto Friedrichstraße",
      lanes: [
        { directions: ["left"], active: true },
        { directions: ["straight"], active: false },
        { directions: ["straight"], active: false },
      ],
      roundabout_exit: null,
      step_distance_m: 150,
      remaining_distance_m: 1100,
      remaining_time_s: 240,
      eta_ms: now + 240_000,
      route_distance_traveled_m: 1400,
      progress_pct: 56,
      rerouting: false,
      arrived: false,
      muted: false,
    },
    route: {
      session_id: "demo-nav-1",
      route_id: "demo-route-1",
      rev: 1,
      available: true,
      transfer_status: "complete",
      origin: "Brandenburg Gate",
      destination: "Alexanderplatz",
      distance_m: 2500,
      duration_s: 360,
      geojson: {
        type: "LineString",
        coordinates: [
          [13.3777, 52.5163],
          [13.3889, 52.517],
          [13.4132, 52.5219],
        ],
      },
    },
    media: {
      source_app: "ANDROID MEDIA",
      permission_granted: true,
      title: "Nightline Autobahn",
      artist: "Klangwerk Süd",
      album: "Autobahn Sessions",
      playback_state: "playing",
      position_ms: 48_000,
      duration_ms: 215_000,
      playback_speed: 1.0,
      pos_monotonic_ms: 48_000,
      receipt_ts_ms: now,
      supported_actions: ["play", "pause", "next", "prev", "seek"],
      volume_pct: 68,
      max_volume_steps: 15,
      artwork_id: null,
      artwork_url: null,
    },
    notifications: {
      incoming_call: null,
      active: [
        {
          id: "demo-msg-1",
          lifecycle: "posted",
          category: "message",
          source: "WhatsApp",
          priority: "normal",
          sender: "Alex",
          title: "Alex",
          preview: "Arrived at Alexanderplatz, see you near the tower.",
          private: false,
          ts_ms: now - 30_000,
          expires_ms: null,
          dismissed_locally: false,
        },
        {
          id: "demo-msg-2",
          lifecycle: "posted",
          category: "message",
          source: "SMS",
          priority: "normal",
          sender: "Service Center",
          title: "Service Center",
          preview: "Your appointment is confirmed for tomorrow 09:00.",
          private: false,
          ts_ms: now - 120_000,
          expires_ms: null,
          dismissed_locally: false,
        },
      ],
      history: [],
      warnings: [
        {
          id: "demo-warn-1",
          category: "sensor",
          severity: "info",
          message: "Engine temperature sensor not configured",
          ts_ms: now,
          active: true,
        },
      ],
    },
    capabilities: {
      protocol_version: 1,
      supported_commands: [
        "MUTE_NAV",
        "UNMUTE_NAV",
        "STOP_NAV",
        "MEDIA_PLAY",
        "MEDIA_PAUSE",
        "MEDIA_NEXT",
        "MEDIA_PREV",
        "MEDIA_SEEK",
        "MEDIA_VOLUME_UP",
        "MEDIA_VOLUME_DOWN",
        "MEDIA_SET_VOLUME",
        "GET_SYNC",
        "GET_CAPABILITIES",
        "GET_NAV",
        "GET_ROUTE",
        "GET_VEHICLE",
        "MEDIA_GET_STATE",
      ],
      android_permissions: {
        location: true,
        notifications: true,
        gps_available: true,
      },
      sensors: {
        fuel: true,
        battery: true,
        engine_temp: false,
      },
      preconditions: {},
    },
  };
}

class DemoProvider {
  private timer: ReturnType<typeof setInterval> | null = null;
  private rev = 1;
  private tick = 0;

  start() {
    if (this.timer) return;
    const now = Date.now();
    this.rev = 1;
    this.tick = 0;
    const store = useCockpitStore.getState();
    store.setWsStatus("connected", null);
    store.applySnapshot(DEMO_SESSION_ID, this.rev, createInitialDemoSnapshot(now));

    this.timer = setInterval(() => {
      this.step();
    }, 1000);
  }

  stop() {
    if (this.timer) {
      clearInterval(this.timer);
      this.timer = null;
    }
  }

  sendCommand(payload: BrowserCommandPayload): { ok: true; reqId: string } {
    const reqId = `demo-req-${Date.now()}`;
    const store = useCockpitStore.getState();
    const domain = store.domain;
    if (!domain) return { ok: true, reqId };

    this.rev += 1;
    const media = { ...domain.media };
    const nav = { ...domain.navigation };

    switch (payload.cmd) {
      case "MEDIA_PLAY":
        media.playback_state = "playing";
        store.applyPatch(DEMO_SESSION_ID, this.rev, { media });
        break;
      case "MEDIA_PAUSE":
        media.playback_state = "paused";
        store.applyPatch(DEMO_SESSION_ID, this.rev, { media });
        break;
      case "MEDIA_SET_VOLUME":
        media.volume_pct = Math.round(payload.args.volume_pct);
        store.applyPatch(DEMO_SESSION_ID, this.rev, { media });
        break;
      case "MEDIA_VOLUME_UP":
        media.volume_pct = Math.min(100, (media.volume_pct ?? 50) + 7);
        store.applyPatch(DEMO_SESSION_ID, this.rev, { media });
        break;
      case "MEDIA_VOLUME_DOWN":
        media.volume_pct = Math.max(0, (media.volume_pct ?? 50) - 7);
        store.applyPatch(DEMO_SESSION_ID, this.rev, { media });
        break;
      case "MEDIA_SEEK":
        media.position_ms = payload.args.pos_ms;
        store.applyPatch(DEMO_SESSION_ID, this.rev, { media });
        break;
      case "MUTE_NAV":
        nav.muted = true;
        store.applyPatch(DEMO_SESSION_ID, this.rev, { navigation: nav });
        break;
      case "UNMUTE_NAV":
        nav.muted = false;
        store.applyPatch(DEMO_SESSION_ID, this.rev, { navigation: nav });
        break;
      case "STOP_NAV":
        nav.active = false;
        store.applyPatch(DEMO_SESSION_ID, this.rev, { navigation: nav });
        break;
      default:
        break;
    }

    return { ok: true, reqId };
  }

  private step() {
    const store = useCockpitStore.getState();
    const domain = store.domain;
    if (!domain) return;

    this.tick += 1;
    this.rev += 1;
    const now = Date.now();

    // Deterministic speed profile: cruise -> gentle accel -> gentle brake -> brief stationary
    const phase = this.tick % 40;
    let targetSpeed = 64;
    if (phase < 10) targetSpeed = 64 + phase * 1.2;
    else if (phase < 20) targetSpeed = 76 - (phase - 10) * 1.6;
    else if (phase < 28) targetSpeed = 60;
    else if (phase < 34) targetSpeed = Math.max(0, 60 - (phase - 28) * 10);
    else targetSpeed = (phase - 34) * 10;

    const prevSpeed = domain.vehicle.speed_kmh ?? 64;
    const accel = Number((((targetSpeed - prevSpeed) / 3.6)).toFixed(2));
    const deltaMeters = (targetSpeed / 3.6) * 1.0;

    const remainingDist = Math.max(
      0,
      (domain.navigation.remaining_distance_m ?? 1100) - deltaMeters,
    );

    store.applyPatch(DEMO_SESSION_ID, this.rev, {
      vehicle: {
        ...domain.vehicle,
        speed_kmh: Number(targetSpeed.toFixed(1)),
        accel_mps2: accel,
        trip_distance_m: Math.round(domain.vehicle.trip_distance_m + deltaMeters),
        moving: targetSpeed > 0.5,
        gps_ts_ms: now,
      },
      navigation: {
        ...domain.navigation,
        remaining_distance_m: Math.round(remainingDist),
        remaining_time_s: Math.round(remainingDist / 12),
        eta_ms: now + Math.round(remainingDist / 12) * 1000,
      },
      media:
        domain.media.playback_state === "playing"
          ? {
              ...domain.media,
              position_ms:
                ((domain.media.position_ms ?? 0) + 1000) %
                (domain.media.duration_ms ?? 215_000),
              receipt_ts_ms: now,
            }
          : domain.media,
    });
  }
}

export const demoProvider = new DemoProvider();
