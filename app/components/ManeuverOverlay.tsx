import {
  IconArrowBackUp,
  IconArrowMerge,
  IconArrowRampRight,
  IconArrowRotaryFirstLeft,
  IconArrowUp,
  IconCornerUpLeft,
  IconCornerUpRight,
  IconFlag,
  IconRefresh,
} from "@tabler/icons-react";
import type { NavigationState } from "@shared/protocol/v1";

function formatStepDistance(meters: number | null): { num: string; unit: string } {
  if (meters === null) return { num: "—", unit: "" };
  if (meters >= 1000) {
    return { num: (meters / 1000).toFixed(1), unit: "km" };
  }
  return { num: `${Math.round(meters)}`, unit: "m" };
}

function ManeuverIcon({
  type,
  modifier,
  roundaboutExit,
}: {
  type: string | null;
  modifier: string | null;
  roundaboutExit: number | null;
}) {
  const t = (type ?? "").toLowerCase();
  const m = (modifier ?? "").toLowerCase();

  if (t.includes("roundabout") || t.includes("rotary") || roundaboutExit !== null) {
    return (
      <div className="relative grid h-8 w-8 shrink-0 place-items-center text-primary sm:h-9 sm:w-9">
        <IconArrowRotaryFirstLeft size={28} stroke={1.9} />
        {roundaboutExit !== null && (
          <span className="absolute -bottom-0.5 -right-0.5 grid h-4 min-w-4 place-items-center rounded-full bg-primary px-1 text-[10px] font-bold text-primary-foreground">
            {roundaboutExit}
          </span>
        )}
      </div>
    );
  }
  if (t.includes("arrive")) {
    return <IconFlag size={26} stroke={1.9} className="shrink-0 text-primary" />;
  }
  if (t.includes("merge")) {
    return <IconArrowMerge size={26} stroke={1.9} className="shrink-0 text-primary" />;
  }
  if (t.includes("fork") || t.includes("ramp")) {
    return m.includes("left") ? (
      <IconCornerUpLeft size={26} stroke={1.9} className="shrink-0 text-primary" />
    ) : (
      <IconArrowRampRight size={26} stroke={1.9} className="shrink-0 text-primary" />
    );
  }
  if (m.includes("uturn") || m.includes("u-turn") || t.includes("uturn")) {
    return <IconArrowBackUp size={26} stroke={1.9} className="shrink-0 text-primary" />;
  }
  if (m.includes("left")) {
    return <IconCornerUpLeft size={26} stroke={1.9} className="shrink-0 text-primary" />;
  }
  if (m.includes("right")) {
    return <IconCornerUpRight size={26} stroke={1.9} className="shrink-0 text-primary" />;
  }
  return <IconArrowUp size={26} stroke={1.9} className="shrink-0 text-primary" />;
}

export type NormalizedLaneDirection =
  | "straight"
  | "left"
  | "right"
  | "slight_left"
  | "slight_right"
  | "sharp_left"
  | "sharp_right"
  | "uturn";

export function normalizeLaneDirection(raw: string): NormalizedLaneDirection | null {
  const norm = raw.trim().toLowerCase().replace(/_/g, " ");
  if (!norm || norm === "none") return null;
  if (norm === "straight" || norm === "through") return "straight";
  if (norm === "left") return "left";
  if (norm === "right") return "right";
  if (norm === "slight left") return "slight_left";
  if (norm === "slight right") return "slight_right";
  if (norm === "sharp left") return "sharp_left";
  if (norm === "sharp right") return "sharp_right";
  if (norm === "uturn" || norm === "u-turn" || norm === "u turn") return "uturn";
  return null;
}

/**
 * Renders a single physical lane's permitted directions (including shared/combined lanes)
 * in exact source left-to-right order without inferring directions from maneuver or country.
 */
export function LaneSymbol({
  directions,
  active,
}: {
  directions: string[];
  active: boolean;
}) {
  const parsed = directions
    .map(normalizeLaneDirection)
    .filter((d): d is NormalizedLaneDirection => d !== null);

  if (parsed.length === 0) return null;

  const strokeWidth = active ? 2.4 : 1.7;

  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      className={`h-5 w-5 shrink-0 ${
        active ? "text-primary" : "text-slate-400/75"
      }`}
      data-lane-active={active ? "true" : "false"}
      data-lane-directions={parsed.join(",")}
      aria-label={`Lane ${parsed.join(" and ")}${active ? " (recommended)" : ""}`}
    >
      {/* Shared stem */}
      <path
        d="M12 21V13"
        stroke="currentColor"
        strokeWidth={strokeWidth}
        strokeLinecap="round"
      />
      {parsed.includes("straight") && (
        <path
          d="M12 13V4M9 7l3-3 3 3"
          stroke="currentColor"
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      )}
      {parsed.includes("left") && (
        <path
          d="M12 13V11a2 2 0 0 0-2-2H4M7 6L4 9l3 3"
          stroke="currentColor"
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      )}
      {parsed.includes("right") && (
        <path
          d="M12 13V11a2 2 0 0 1 2-2h6M17 6l3 3-3 3"
          stroke="currentColor"
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      )}
      {parsed.includes("slight_left") && (
        <path
          d="M12 13L6 5M6 9V5h4"
          stroke="currentColor"
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      )}
      {parsed.includes("slight_right") && (
        <path
          d="M12 13l6-8M14 5h4v4"
          stroke="currentColor"
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      )}
      {parsed.includes("sharp_left") && (
        <path
          d="M12 13l-7 4M6 13l-1 4 4 1"
          stroke="currentColor"
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      )}
      {parsed.includes("sharp_right") && (
        <path
          d="M12 13l7 4M18 13l1 4-4 1"
          stroke="currentColor"
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      )}
      {parsed.includes("uturn") && (
        <path
          d="M12 13V9a3 3 0 0 0-6 0v7M3.5 13.5L6 16l2.5-2.5"
          stroke="currentColor"
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      )}
    </svg>
  );
}

export function ManeuverOverlay({
  navigation,
}: {
  navigation: NavigationState | null;
}) {
  if (!navigation?.active) {
    return null;
  }

  const dist = formatStepDistance(navigation.step_distance_m);
  const validLanes = navigation.lanes.filter((lane) =>
    lane.directions.some((d) => normalizeLaneDirection(d) !== null),
  );

  return (
    <div
      data-testid="maneuver-overlay"
      className="cockpit-maneuver-glass pointer-events-auto max-w-[320px] rounded-2xl p-2.5 sm:max-w-[360px] sm:p-3"
    >
      <div className="flex items-center gap-2.5 sm:gap-3">
        <ManeuverIcon
          type={navigation.maneuver_type}
          modifier={navigation.maneuver_modifier}
          roundaboutExit={navigation.roundabout_exit}
        />
        <div className="min-w-0 flex-1">
          <div className="flex items-baseline gap-1 leading-none">
            <span className="text-lg font-bold tabular-nums text-foreground sm:text-2xl">
              {dist.num}
            </span>
            {dist.unit && (
              <span className="text-xs font-medium text-muted-foreground sm:text-sm">
                {dist.unit}
              </span>
            )}
            {navigation.rerouting && (
              <span className="ml-auto flex items-center gap-1 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-amber-300">
                <IconRefresh size={11} className="animate-spin" />
                Rerouting
              </span>
            )}
            {navigation.arrived && (
              <span className="ml-auto rounded bg-primary/20 px-1.5 py-0.5 text-[10px] font-semibold text-primary">
                Arrived
              </span>
            )}
          </div>
          <div className="mt-1 line-clamp-2 text-xs font-medium leading-snug text-foreground sm:text-sm">
            {navigation.instruction ?? navigation.next_road ?? "Follow route"}
          </div>
          {navigation.roundabout_exit !== null && (
            <div className="mt-0.5 text-[11px] font-semibold text-primary">
              Take exit {navigation.roundabout_exit}
            </div>
          )}
        </div>
      </div>

      {validLanes.length > 0 && (
        <div
          data-testid="lane-guidance-row"
          className="mt-2 flex items-center gap-2 border-t border-border/50 pt-1.5 text-[10px] uppercase tracking-wider text-muted-foreground"
        >
          <span>Lanes</span>
          <div className="flex items-center gap-1.5">
            {validLanes.map((lane, idx) => (
              <LaneSymbol
                key={idx}
                directions={lane.directions}
                active={lane.active}
              />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
