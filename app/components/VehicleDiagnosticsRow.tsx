import { IconEngine, IconGasStation } from "@tabler/icons-react";
import { useConnection, useSensors, useWsState } from "@/store/cockpitStore";
import { deriveSensorStatus, type StatusTone } from "@/lib/statusDerivations";

function AutomotiveBatteryIcon({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 28 24"
      fill="none"
      className={className}
      aria-hidden="true"
    >
      <rect x="6" y="2" width="4" height="3" rx="0.8" fill="currentColor" />
      <rect x="18" y="2" width="4" height="3" rx="0.8" fill="currentColor" />
      <rect
        x="2"
        y="5"
        width="24"
        height="16"
        rx="2.5"
        stroke="currentColor"
        strokeWidth="1.9"
      />
      <path
        d="M8.5 10.5v5M6 13h5"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinecap="round"
      />
      <path
        d="M17 13h4.5"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinecap="round"
      />
    </svg>
  );
}

function toneTextClass(tone: StatusTone): string {
  switch (tone) {
    case "cyan":
      return "text-primary";
    case "amber":
      return "text-amber-400";
    case "red":
      return "text-red-400";
    default:
      return "text-muted-foreground";
  }
}

function toneBorderClass(tone: StatusTone): string {
  switch (tone) {
    case "amber":
      return "border-amber-500/45";
    case "red":
      return "border-red-500/55";
    default:
      return "";
  }
}

function toneSegmentClass(tone: StatusTone): string {
  switch (tone) {
    case "red":
      return "bg-red-500";
    case "amber":
      return "bg-amber-400";
    default:
      return "bg-primary";
  }
}

export function VehicleDiagnosticsRow() {
  const ws = useWsState();
  const connection = useConnection();
  const sensors = useSensors();

  const piOnline = ws.status === "connected" && Boolean(connection?.pi_connected);
  const fuel = deriveSensorStatus(piOnline ? sensors?.fuel : null, "fuel");
  const battery = deriveSensorStatus(piOnline ? sensors?.battery : null, "battery");
  const engineTemp = deriveSensorStatus(
    piOnline ? sensors?.engine_temp : null,
    "engine_temp",
  );

  return (
    <div
      data-testid="vehicle-diagnostics-row"
      className="grid shrink-0 grid-cols-3 gap-2 sm:gap-3"
    >
      {/* Fuel */}
      <div
        data-testid="diag-fuel"
        className={`cockpit-panel flex min-w-0 flex-col justify-between rounded-2xl p-2.5 sm:p-3 ${toneBorderClass(
          fuel.tone,
        )}`}
      >
        <div className="text-[10px] font-medium uppercase tracking-[0.14em] text-muted-foreground sm:text-[11px]">
          Fuel
        </div>
        <div className="my-1 flex items-center gap-2 sm:gap-2.5">
          <IconGasStation
            size={26}
            stroke={1.7}
            className={`shrink-0 ${toneTextClass(fuel.tone)}`}
          />
          <div className="flex items-baseline gap-0.5 leading-none">
            <span className="text-lg font-bold tabular-nums sm:text-2xl">
              {fuel.displayValue}
            </span>
            {fuel.displayValue !== "—" && (
              <span className="text-[11px] text-muted-foreground sm:text-xs">%</span>
            )}
          </div>
        </div>
        <div>
          <div className="flex gap-0.5 sm:gap-1">
            {Array.from({ length: 10 }, (_, i) => (
              <span
                key={i}
                className={`h-1.5 flex-1 -skew-x-[24deg] rounded-[1px] ${
                  i < fuel.filledSegments
                    ? toneSegmentClass(fuel.tone)
                    : "bg-muted"
                }`}
              />
            ))}
          </div>
          <div className="mt-1 flex items-center justify-between text-[9px] text-muted-foreground sm:text-[10px]">
            <span>E</span>
            <span className={fuel.tone !== "cyan" ? toneTextClass(fuel.tone) : ""}>
              {fuel.state === "normal" ? "F" : fuel.label}
            </span>
          </div>
        </div>
      </div>

      {/* Battery */}
      <div
        data-testid="diag-battery"
        className={`cockpit-panel flex min-w-0 flex-col justify-between rounded-2xl p-2.5 sm:p-3 ${toneBorderClass(
          battery.tone,
        )}`}
      >
        <div className="text-[10px] font-medium uppercase tracking-[0.14em] text-muted-foreground sm:text-[11px]">
          Battery
        </div>
        <div className="my-1 flex items-center gap-2 sm:gap-2.5">
          <AutomotiveBatteryIcon
            className={`h-6 w-7 shrink-0 sm:h-7 sm:w-8 ${toneTextClass(battery.tone)}`}
          />
          <div className="flex items-baseline gap-0.5 leading-none">
            <span className="text-lg font-bold tabular-nums sm:text-2xl">
              {battery.displayValue}
            </span>
            {battery.displayValue !== "—" && (
              <span className="text-[11px] text-muted-foreground sm:text-xs">%</span>
            )}
          </div>
        </div>
        <div className="flex items-center gap-1.5 text-[10px] sm:text-[11px]">
          <span
            className={`size-1.5 shrink-0 rounded-full ${
              battery.tone === "cyan"
                ? "bg-primary"
                : battery.tone === "amber"
                  ? "bg-amber-400"
                  : battery.tone === "red"
                    ? "bg-red-400"
                    : "bg-muted-foreground/50"
            }`}
          />
          <span className={`truncate ${toneTextClass(battery.tone)}`}>
            {battery.label}
          </span>
        </div>
      </div>

      {/* Engine Temp */}
      <div
        data-testid="diag-engine-temp"
        className={`cockpit-panel flex min-w-0 flex-col justify-between rounded-2xl p-2.5 sm:p-3 ${toneBorderClass(
          engineTemp.tone,
        )}`}
      >
        <div className="text-[10px] font-medium uppercase tracking-[0.14em] text-muted-foreground sm:text-[11px]">
          Engine Temp.
        </div>
        <div className="my-1 flex items-center gap-2 sm:gap-2.5">
          <IconEngine
            size={26}
            stroke={1.7}
            className={`shrink-0 ${toneTextClass(engineTemp.tone)}`}
          />
          <div className="flex items-baseline gap-0.5 leading-none">
            <span className="text-lg font-bold tabular-nums sm:text-2xl">
              {engineTemp.displayValue}
            </span>
            {engineTemp.displayValue !== "—" && (
              <span className="text-[11px] text-muted-foreground sm:text-xs">°C</span>
            )}
          </div>
        </div>
        <div className="flex items-center gap-1.5 text-[10px] sm:text-[11px]">
          <span
            className={`size-1.5 shrink-0 rounded-full ${
              engineTemp.tone === "cyan"
                ? "bg-primary"
                : engineTemp.tone === "amber"
                  ? "bg-amber-400"
                  : engineTemp.tone === "red"
                    ? "bg-red-400"
                    : "bg-muted-foreground/50"
            }`}
          />
          <span className={`truncate ${toneTextClass(engineTemp.tone)}`}>
            {engineTemp.label}
          </span>
        </div>
      </div>
    </div>
  );
}
