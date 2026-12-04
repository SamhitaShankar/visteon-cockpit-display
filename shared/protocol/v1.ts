import { z } from "zod";

export const PROTOCOL_VERSION = 1 as const;
export const MAX_WS_MESSAGE_BYTES = 262_144; // 256 KiB

export const TransportSchema = z.enum([
  "rfcomm",
  "ble",
  "demo",
  "fixture",
  "none",
]);

export const SourceModeSchema = z.enum([
  "live",
  "demo",
  "simulated",
  "fixture",
]);

export const ConnectionStateSchema = z.object({
  pi_connected: z.boolean(),
  android_connected: z.boolean(),
  transport: TransportSchema,
  device_name: z.string().nullable(),
  protocol_compatible: z.boolean(),
  last_comm_ms: z.number().int().nonnegative().nullable(),
  android_available: z.boolean(),
  sensors_available: z.boolean(),
  source_mode: SourceModeSchema,
});

export const VehicleStateSchema = z.object({
  speed_kmh: z.number().min(0).nullable(),
  accel_mps2: z.number().nullable(),
  speed_limit_kmh: z.number().min(0).nullable(),
  speed_limit_valid: z.boolean(),
  speed_limit_source: z.string().nullable(),
  trip_distance_m: z.number().min(0),
  lat: z.number().min(-90).max(90).nullable(),
  lon: z.number().min(-180).max(180).nullable(),
  heading_deg: z.number().min(0).max(360).nullable(),
  gps_accuracy_m: z.number().min(0).nullable(),
  gps_valid: z.boolean(),
  gps_ts_ms: z.number().int().nonnegative().nullable(),
  moving: z.boolean(),
  android_tracking: z.boolean(),
  simulated: z.boolean(),
});

export const SensorReadingSchema = z.object({
  value: z.number().nullable(),
  unit: z.enum(["%", "°C"]),
  available: z.boolean(),
  valid: z.boolean(),
  source: z.string(),
  sample_ts_ms: z.number().int().nonnegative().nullable(),
  fresh: z.boolean(),
});

export const SensorsStateSchema = z.object({
  fuel: SensorReadingSchema,
  battery: SensorReadingSchema,
  engine_temp: SensorReadingSchema,
});

export const LaneGuidanceSchema = z.object({
  directions: z.array(z.string()),
  active: z.boolean(),
});

export const NavigationStateSchema = z.object({
  active: z.boolean(),
  session_id: z.string().nullable(),
  route_id: z.string().nullable(),
  route_rev: z.number().int().nonnegative().nullable(),
  destination: z.string().nullable(),
  current_road: z.string().nullable(),
  next_road: z.string().nullable(),
  maneuver_type: z.string().nullable(),
  maneuver_modifier: z.string().nullable(),
  instruction: z.string().nullable(),
  lanes: z.array(LaneGuidanceSchema),
  roundabout_exit: z.number().int().positive().nullable(),
  step_distance_m: z.number().min(0).nullable(),
  remaining_distance_m: z.number().min(0).nullable(),
  remaining_time_s: z.number().min(0).nullable(),
  eta_ms: z.number().int().nonnegative().nullable(),
  route_distance_traveled_m: z.number().min(0).nullable(),
  progress_pct: z.number().min(0).max(100).nullable(),
  rerouting: z.boolean(),
  arrived: z.boolean(),
  muted: z.boolean(),
});

export const GeoJsonLineStringSchema = z.object({
  type: z.literal("LineString"),
  coordinates: z.array(z.tuple([z.number(), z.number()])).min(2),
});

export const RouteStateSchema = z.object({
  session_id: z.string().nullable(),
  route_id: z.string().nullable(),
  rev: z.number().int().nonnegative().nullable(),
  available: z.boolean(),
  transfer_status: z.enum(["idle", "transferring", "complete", "error"]),
  origin: z.string().nullable(),
  destination: z.string().nullable(),
  distance_m: z.number().min(0).nullable(),
  duration_s: z.number().min(0).nullable(),
  geojson: GeoJsonLineStringSchema.nullable(),
});

export const PlaybackStateSchema = z.enum([
  "playing",
  "paused",
  "stopped",
  "buffering",
  "none",
]);

export const MediaStateSchema = z.object({
  source_app: z.string().nullable(),
  permission_granted: z.boolean(),
  title: z.string().nullable(),
  artist: z.string().nullable(),
  album: z.string().nullable(),
  playback_state: PlaybackStateSchema,
  position_ms: z.number().int().min(0).nullable(),
  duration_ms: z.number().int().min(0).nullable(),
  playback_speed: z.number().min(0).nullable(),
  pos_monotonic_ms: z.number().int().min(0).nullable(),
  receipt_ts_ms: z.number().int().nonnegative().nullable(),
  supported_actions: z.array(z.string()),
  volume_pct: z.number().min(0).max(100).nullable(),
  max_volume_steps: z.number().int().positive().nullable(),
  artwork_id: z.string().nullable(),
  artwork_url: z.string().nullable(),
});

export const NotificationPrioritySchema = z.enum([
  "low",
  "normal",
  "high",
  "urgent",
]);

export const NotificationCategorySchema = z.enum([
  "call",
  "message",
  "navigation",
  "media",
  "system",
  "warning",
]);

export const NotificationItemSchema = z.object({
  id: z.string(),
  lifecycle: z.enum(["posted", "updated", "removed"]),
  category: NotificationCategorySchema,
  source: z.string(),
  priority: NotificationPrioritySchema,
  sender: z.string().nullable(),
  title: z.string().nullable(),
  preview: z.string().nullable(),
  private: z.boolean(),
  ts_ms: z.number().int().nonnegative(),
  expires_ms: z.number().int().nonnegative().nullable(),
  dismissed_locally: z.boolean().default(false),
});

export const WarningItemSchema = z.object({
  id: z.string(),
  category: z.enum(["driving", "sensor", "gps", "connection"]),
  severity: z.enum(["info", "warning", "critical"]),
  message: z.string(),
  ts_ms: z.number().int().nonnegative(),
  active: z.boolean(),
});

export const NotificationsStateSchema = z.object({
  incoming_call: NotificationItemSchema.nullable(),
  active: z.array(NotificationItemSchema),
  history: z.array(NotificationItemSchema).max(50),
  warnings: z.array(WarningItemSchema),
});

export const SupportedCommandSchema = z.enum([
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
]);

export const CapabilitiesStateSchema = z.object({
  protocol_version: z.literal(1),
  supported_commands: z.array(SupportedCommandSchema),
  android_permissions: z.object({
    location: z.boolean(),
    notifications: z.boolean(),
    gps_available: z.boolean(),
  }),
  sensors: z.object({
    fuel: z.boolean(),
    battery: z.boolean(),
    engine_temp: z.boolean(),
  }),
  preconditions: z.record(z.string(), z.string()),
});

export const CockpitSnapshotSchema = z.object({
  connection: ConnectionStateSchema,
  vehicle: VehicleStateSchema,
  sensors: SensorsStateSchema,
  navigation: NavigationStateSchema,
  route: RouteStateSchema,
  media: MediaStateSchema,
  notifications: NotificationsStateSchema,
  capabilities: CapabilitiesStateSchema,
});

export const CockpitStatePatchSchema = z.object({
  connection: ConnectionStateSchema.optional(),
  vehicle: VehicleStateSchema.optional(),
  sensors: SensorsStateSchema.optional(),
  navigation: NavigationStateSchema.optional(),
  route: RouteStateSchema.nullable().optional(),
  media: MediaStateSchema.optional(),
  notifications: NotificationsStateSchema.optional(),
  capabilities: CapabilitiesStateSchema.optional(),
});

export const CommandStatusSchema = z.enum([
  "accepted",
  "dispatched",
  "confirmed",
  "rejected",
  "unsupported",
  "timed_out",
]);

export const CommandResultPayloadSchema = z.object({
  req_id: z.string(),
  cmd: z.string(),
  status: CommandStatusSchema,
  ok: z.boolean(),
  code: z.string().nullable(),
  message: z.string().nullable(),
  data: z.record(z.string(), z.unknown()).nullable(),
});

export const ProtocolErrorPayloadSchema = z.object({
  code: z.string(),
  message: z.string(),
  fatal: z.boolean(),
});

export const ServerMessageSchema = z.discriminatedUnion("type", [
  z.object({
    v: z.literal(1),
    type: z.literal("snapshot"),
    session_id: z.string(),
    rev: z.number().int().nonnegative(),
    ts_ms: z.number().int().nonnegative(),
    payload: CockpitSnapshotSchema,
  }),
  z.object({
    v: z.literal(1),
    type: z.literal("state_patch"),
    session_id: z.string(),
    rev: z.number().int().nonnegative(),
    ts_ms: z.number().int().nonnegative(),
    payload: CockpitStatePatchSchema,
  }),
  z.object({
    v: z.literal(1),
    type: z.literal("heartbeat"),
    session_id: z.string(),
    rev: z.number().int().nonnegative(),
    ts_ms: z.number().int().nonnegative(),
    payload: z.object({
      uptime_s: z.number().nonnegative(),
    }),
  }),
  z.object({
    v: z.literal(1),
    type: z.literal("cmd_res"),
    session_id: z.string(),
    rev: z.number().int().nonnegative(),
    ts_ms: z.number().int().nonnegative(),
    payload: CommandResultPayloadSchema,
  }),
  z.object({
    v: z.literal(1),
    type: z.literal("protocol_error"),
    session_id: z.string(),
    rev: z.number().int().nonnegative(),
    ts_ms: z.number().int().nonnegative(),
    payload: ProtocolErrorPayloadSchema,
  }),
]);

export const BrowserCommandArgsSchema = z.discriminatedUnion("cmd", [
  z.object({ cmd: z.literal("MUTE_NAV"), args: z.object({}).default({}) }),
  z.object({ cmd: z.literal("UNMUTE_NAV"), args: z.object({}).default({}) }),
  z.object({ cmd: z.literal("STOP_NAV"), args: z.object({}).default({}) }),
  z.object({ cmd: z.literal("MEDIA_PLAY"), args: z.object({}).default({}) }),
  z.object({ cmd: z.literal("MEDIA_PAUSE"), args: z.object({}).default({}) }),
  z.object({ cmd: z.literal("MEDIA_NEXT"), args: z.object({}).default({}) }),
  z.object({ cmd: z.literal("MEDIA_PREV"), args: z.object({}).default({}) }),
  z.object({
    cmd: z.literal("MEDIA_SEEK"),
    args: z.object({ pos_ms: z.number().int().nonnegative() }),
  }),
  z.object({ cmd: z.literal("MEDIA_VOLUME_UP"), args: z.object({}).default({}) }),
  z.object({ cmd: z.literal("MEDIA_VOLUME_DOWN"), args: z.object({}).default({}) }),
  z.object({
    cmd: z.literal("MEDIA_SET_VOLUME"),
    args: z.object({ volume_pct: z.number().min(0).max(100) }),
  }),
  z.object({ cmd: z.literal("GET_SYNC"), args: z.object({}).default({}) }),
  z.object({ cmd: z.literal("GET_CAPABILITIES"), args: z.object({}).default({}) }),
  z.object({ cmd: z.literal("GET_NAV"), args: z.object({}).default({}) }),
  z.object({ cmd: z.literal("GET_ROUTE"), args: z.object({}).default({}) }),
  z.object({ cmd: z.literal("GET_VEHICLE"), args: z.object({}).default({}) }),
  z.object({ cmd: z.literal("MEDIA_GET_STATE"), args: z.object({}).default({}) }),
]);

export const BrowserMessageSchema = z.discriminatedUnion("type", [
  z.object({
    v: z.literal(1),
    type: z.literal("cmd"),
    req_id: z.string().min(1),
    ts_ms: z.number().int().nonnegative(),
    payload: BrowserCommandArgsSchema,
  }),
  z.object({
    v: z.literal(1),
    type: z.literal("ping"),
    req_id: z.string().min(1),
    ts_ms: z.number().int().nonnegative(),
    payload: z.object({}),
  }),
  z.object({
    v: z.literal(1),
    type: z.literal("request_sync"),
    req_id: z.string().min(1),
    ts_ms: z.number().int().nonnegative(),
    payload: z.object({
      reason: z.string().optional(),
    }),
  }),
]);

export type Transport = z.infer<typeof TransportSchema>;
export type SourceMode = z.infer<typeof SourceModeSchema>;
export type ConnectionState = z.infer<typeof ConnectionStateSchema>;
export type VehicleState = z.infer<typeof VehicleStateSchema>;
export type SensorReading = z.infer<typeof SensorReadingSchema>;
export type SensorsState = z.infer<typeof SensorsStateSchema>;
export type NavigationState = z.infer<typeof NavigationStateSchema>;
export type RouteState = z.infer<typeof RouteStateSchema>;
export type MediaState = z.infer<typeof MediaStateSchema>;
export type NotificationItem = z.infer<typeof NotificationItemSchema>;
export type WarningItem = z.infer<typeof WarningItemSchema>;
export type NotificationsState = z.infer<typeof NotificationsStateSchema>;
export type SupportedCommand = z.infer<typeof SupportedCommandSchema>;
export type CapabilitiesState = z.infer<typeof CapabilitiesStateSchema>;
export type CockpitSnapshot = z.infer<typeof CockpitSnapshotSchema>;
export type CockpitStatePatch = z.infer<typeof CockpitStatePatchSchema>;
export type CommandStatus = z.infer<typeof CommandStatusSchema>;
export type CommandResultPayload = z.infer<typeof CommandResultPayloadSchema>;
export type ServerMessage = z.infer<typeof ServerMessageSchema>;
export type BrowserMessage = z.infer<typeof BrowserMessageSchema>;
export type BrowserCommandPayload = z.infer<typeof BrowserCommandArgsSchema>;
