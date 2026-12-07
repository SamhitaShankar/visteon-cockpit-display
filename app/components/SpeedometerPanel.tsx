import {
  useConnection,
  useNotifications,
  useVehicle,
  useWsState,
} from "@/store/cockpitStore";

const MAX_SPEED = 220;
const START_ANGLE = -130;
const SWEEP_ANGLE = 260;
const CX = 220;
const CY = 200;

const angleForSpeed = (v: number) =>
  START_ANGLE + (Math.min(MAX_SPEED, Math.max(0, v)) / MAX_SPEED) * SWEEP_ANGLE;

const polar = (cx: number, cy: number, r: number, deg: number) => {
  const a = ((deg - 90) * Math.PI) / 180;
  return [cx + r * Math.cos(a), cy + r * Math.sin(a)] as const;
};

const arcPath = (r: number, from: number, to: number) => {
  const [x1, y1] = polar(CX, CY, r, from);
  const [x2, y2] = polar(CX, CY, r, to);
  return `M${x1} ${y1} A${r} ${r} 0 ${to - from > 180 ? 1 : 0} 1 ${x2} ${y2}`;
};

const TICKS = Array.from({ length: 45 }, (_, i) => i * 5).filter((v) => v <= MAX_SPEED);

export function SpeedometerPanel() {
  const ws = useWsState();
  const connection = useConnection();
  const vehicle = useVehicle();
  const notifications = useNotifications();

  const isLiveConnected = ws.status === "connected" && Boolean(connection?.pi_connected);
  const hasAndroid = isLiveConnected && Boolean(connection?.android_connected);

  const speed =
    hasAndroid && vehicle && vehicle.speed_kmh !== null ? vehicle.speed_kmh : null;
  const displaySpeed = speed ?? 0;

  const speedLimit =
    hasAndroid && vehicle?.speed_limit_valid && vehicle.speed_limit_kmh !== null
      ? Math.round(vehicle.speed_limit_kmh)
      : null;

  const accel =
    hasAndroid && vehicle?.accel_mps2 !== null && vehicle?.accel_mps2 !== undefined
      ? vehicle.accel_mps2
      : null;
  const clampedAccel = accel !== null ? Math.max(-5, Math.min(5, accel)) : 0;

  const hasAccelWarning = Boolean(
    notifications?.warnings.some(
      (w) =>
        w.active &&
        (w.id === "warn-harsh-brake" || w.id === "warn-harsh-accel"),
    ),
  );

  const tripKm =
    isLiveConnected && vehicle ? (vehicle.trip_distance_m / 1000).toFixed(1) : null;

  const gpsTag = !isLiveConnected
    ? "OFFLINE"
    : !hasAndroid
      ? "NO PHONE"
      : connection?.source_mode === "demo"
        ? "DEMO · GPS"
        : vehicle?.simulated
          ? "SIMULATED"
          : vehicle?.gps_valid
            ? "GPS"
            : "NO GPS";

  // Positive extends upward from 50%, negative extends downward from 50%
  const accelHeightPct = (Math.abs(clampedAccel) / 5) * 50;
  const accelTopPct =
    clampedAccel >= 0 ? 50 - accelHeightPct : 50;
  const accelThumbTopPct = 50 - (clampedAccel / 5) * 50;

  return (
    <section
      data-testid="speedometer-panel"
      className="cockpit-panel flex min-h-0 flex-1 flex-col rounded-2xl p-2.5 sm:p-3.5"
    >
      {/* Compact top header */}
      <div className="flex shrink-0 items-center justify-between pb-1">
        <span className="text-[10px] font-medium uppercase tracking-[0.2em] text-muted-foreground sm:text-xs">
          Vehicle Speed
        </span>
        <span className="flex items-center gap-1.5 text-[10px] font-medium tracking-wider text-primary sm:text-xs">
          <span
            className={`size-1.5 rounded-full ${
              gpsTag === "GPS"
                ? "bg-primary"
                : gpsTag === "SIMULATED"
                  ? "bg-violet-400"
                  : "bg-amber-400"
            }`}
          />
          {gpsTag}
        </span>
      </div>

      {/* Two internal columns: 65% large speedometer / 35% vertical accel + trip */}
      <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,65fr)_minmax(0,35fr)] gap-2 sm:gap-3">
        {/* Left internal column: Dominant circular SVG speedometer */}
        <div
          data-testid="speedometer-gauge-container"
          className="flex min-h-0 min-w-0 items-center justify-center"
        >
          <svg
            viewBox="16 10 408 368"
            preserveAspectRatio="xMidYMid meet"
            className="h-full w-full max-h-full max-w-full"
            aria-label="Speedometer"
          >
            <defs>
              <linearGradient id="cockpit-speed-glow" x1="0" y1="1" x2="1" y2="0">
                <stop offset="0" stopColor="#22d3ee" />
                <stop offset="1" stopColor="#38bdf8" />
              </linearGradient>
              <radialGradient id="cockpit-gauge-face" cx="50%" cy="50%" r="50%">
                <stop offset="0" stopColor="var(--gauge-face-inner)" />
                <stop offset="1" stopColor="var(--gauge-face-outer)" />
              </radialGradient>
            </defs>

            <circle cx={CX} cy={CY} r="184" fill="url(#cockpit-gauge-face)" />

            {/* Base track */}
            <path
              d={arcPath(188, START_ANGLE, START_ANGLE + SWEEP_ANGLE)}
              stroke="var(--gauge-track)"
              strokeWidth="6"
              fill="none"
              strokeLinecap="round"
            />

            {/* Illuminated speed arc */}
            {speed !== null && speed > 0 && (
              <path
                d={arcPath(188, START_ANGLE, angleForSpeed(displaySpeed))}
                stroke="url(#cockpit-speed-glow)"
                strokeWidth="10"
                fill="none"
                strokeLinecap="round"
                style={{ filter: "drop-shadow(0 0 6px rgba(34, 211, 238, 0.75))" }}
              />
            )}

            {/* Scale ticks */}
            {TICKS.map((v) => {
              const major = v % 20 === 0;
              const a = angleForSpeed(v);
              const [x1, y1] = polar(CX, CY, 174, a);
              const [x2, y2] = polar(CX, CY, major ? 158 : 166, a);
              return (
                <line
                  key={v}
                  x1={x1}
                  y1={y1}
                  x2={x2}
                  y2={y2}
                  stroke={major ? "var(--gauge-tick-major)" : "var(--gauge-tick-minor)"}
                  strokeWidth={major ? 2.6 : 1.5}
                />
              );
            })}

            {/* Bright white numeric scale labels */}
            {TICKS.filter((v) => v % 20 === 0).map((v) => {
              const [x, y] = polar(CX, CY, 136, angleForSpeed(v));
              return (
                <text
                  key={v}
                  x={x}
                  y={y}
                  fill="var(--gauge-text)"
                  fontSize="16"
                  fontWeight="600"
                  textAnchor="middle"
                  dominantBaseline="middle"
                >
                  {v}
                </text>
              );
            })}

            <circle cx={CX} cy={CY} r="108" fill="none" stroke="var(--gauge-ring)" />

            {/* Illuminated needle */}
            <g
              style={{
                transform: `rotate(${angleForSpeed(displaySpeed)}deg)`,
                transformOrigin: `${CX}px ${CY}px`,
                transition: "transform 0.45s ease-out",
                opacity: speed === null ? 0.25 : 1,
              }}
            >
              <line
                x1={CX}
                y1={CY}
                x2={CX}
                y2="68"
                stroke="#22d3ee"
                strokeWidth="2.8"
                style={{ filter: "drop-shadow(0 0 5px rgba(34, 211, 238, 0.85))" }}
              />
            </g>

            {/* Digital speed readout */}
            <text
              x={CX}
              y="148"
              textAnchor="middle"
              fill="var(--gauge-subtext)"
              fontSize="10.5"
              letterSpacing="2.2"
            >
              CURRENT SPEED
            </text>
            <text
              x={CX}
              y="228"
              textAnchor="middle"
              fill="var(--gauge-text)"
              fontSize="88"
              fontWeight="700"
              data-testid="digital-speed"
            >
              {speed === null ? "—" : Math.round(speed)}
            </text>
            <text
              x={CX}
              y="262"
              textAnchor="middle"
              fill="var(--gauge-subtext)"
              fontSize="18"
              fontWeight="500"
            >
              km/h
            </text>

            {/* Dynamic Speed Limit Sign integrated into lower opening */}
            <g
              data-testid="speed-limit-sign"
              data-speed-limit-mode={vehicle?.simulated ? "simulated" : "real"}
            >
              <circle
                cx={CX}
                cy="322"
                r="25"
                fill={speedLimit !== null ? "#ffffff" : "var(--gauge-face-inner)"}
                stroke={
                  speedLimit !== null
                    ? vehicle?.simulated
                      ? "#a855f7"
                      : "#dc2626"
                    : "#475569"
                }
                strokeWidth="5"
              />
              <text
                x={CX}
                y="323"
                textAnchor="middle"
                dominantBaseline="middle"
                fontSize="22"
                fontWeight="700"
                fill={speedLimit !== null ? "#111827" : "#94a3b8"}
              >
                {speedLimit ?? "—"}
              </text>
              {vehicle?.simulated && speedLimit !== null && (
                <text
                  x={CX}
                  y="358"
                  textAnchor="middle"
                  fontSize="9"
                  fontWeight="600"
                  letterSpacing="1.2"
                  fill="#c084fc"
                >
                  SIM LIMIT
                </text>
              )}
            </g>
          </svg>
        </div>

        {/* Right internal column: Vertical signed acceleration + Trip distance */}
        <div
          data-testid="accel-trip-column"
          className="flex min-h-0 min-w-0 flex-col justify-between border-l border-border/50 pl-2 sm:pl-3"
        >
          {/* Vertical Acceleration Indicator */}
          <div className="flex min-h-0 flex-1 flex-col items-center justify-between py-0.5">
            <div className="w-full text-center">
              <div className="text-[8px] font-medium uppercase tracking-[0.06em] text-muted-foreground sm:text-[10px] sm:tracking-[0.12em]">
                ACCELERATION
              </div>
              <div
                data-testid="accel-value"
                className={`mt-0.5 text-sm font-bold tabular-nums sm:text-base ${
                  hasAccelWarning ? "text-amber-400" : "text-foreground"
                }`}
              >
                {accel === null ? (
                  "—"
                ) : (
                  <>
                    {accel > 0 ? "+" : ""}
                    {accel.toFixed(1)}
                    <span className="ml-0.5 text-[10px] font-normal text-muted-foreground">
                      m/s²
                    </span>
                  </>
                )}
              </div>
            </div>

            {/* Vertical bar + scale */}
            <div className="my-1.5 flex min-h-0 w-full flex-1 items-center justify-center gap-1.5 sm:gap-2">
              <div className="flex h-full max-h-[150px] flex-col justify-between text-[9px] tabular-nums text-muted-foreground sm:text-[10px]">
                <span>+5</span>
                <span>0</span>
                <span>−5</span>
              </div>
              <div
                data-testid="accel-vertical-bar"
                className="relative h-full max-h-[150px] w-3 overflow-hidden rounded-full bg-muted sm:w-3.5"
              >
                {/* Zero center mark */}
                <div className="absolute inset-x-0 top-1/2 z-10 h-0.5 -translate-y-1/2 bg-muted-foreground/70" />
                {accel !== null && (
                  <>
                    <div
                      className={`absolute inset-x-0 transition-all duration-300 ${
                        hasAccelWarning
                          ? "bg-amber-400"
                          : clampedAccel >= 0
                            ? "bg-primary"
                            : "bg-amber-400/90"
                      }`}
                      style={{
                        top: `${accelTopPct}%`,
                        height: `${accelHeightPct}%`,
                      }}
                    />
                    <div
                      className="absolute inset-x-0 z-20 h-1 -translate-y-1/2 bg-white shadow-[0_0_6px_rgba(255,255,255,0.85)] transition-all duration-300"
                      style={{ top: `${accelThumbTopPct}%` }}
                    />
                  </>
                )}
              </div>
            </div>
          </div>

          {/* Trip Distance */}
          <div className="shrink-0 border-t border-border/50 pt-1.5 text-center">
            <div className="text-[9px] font-medium uppercase tracking-[0.16em] text-muted-foreground sm:text-[10px]">
              Trip Distance
            </div>
            <div
              data-testid="trip-distance"
              className="mt-0.5 text-sm font-bold tabular-nums sm:text-base"
            >
              {tripKm === null ? (
                "—"
              ) : (
                <>
                  {tripKm}
                  <span className="ml-0.5 text-[10px] font-normal text-muted-foreground">
                    km
                  </span>
                </>
              )}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
