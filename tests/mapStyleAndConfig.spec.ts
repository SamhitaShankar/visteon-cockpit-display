import { describe, expect, it, vi } from "vitest";
import { VISTEON_DARK_MAP_STYLE } from "@/lib/mapStyle";
import {
  ensureRouteLayers,
  resolveMapStyle,
  VERSATILES_ECLIPSE_STYLE,
} from "@/components/NavigationMapPanel";
import {
  lerpHeadingDeg,
  lerpLngLat,
  shortestAngleDeltaDeg,
  shouldResetInterpolation,
} from "@/lib/navigationMotion";

describe("VISTEON_DARK_MAP_STYLE & runtime map config", () => {
  it("uses valid VersaTiles vector source and Shortbread source-layers", () => {
    expect(VISTEON_DARK_MAP_STYLE.version).toBe(8);
    const src = VISTEON_DARK_MAP_STYLE.sources.versatiles as {
      type: string;
      tiles: string[];
    };
    expect(src.type).toBe("vector");
    expect(src.tiles[0]).toBe(
      "https://tiles.versatiles.org/tiles/osm-vector/{z}/{x}/{y}",
    );
  });

  it("defaults to hosted VersaTiles Eclipse style when cfg is null or style_url is null", () => {
    const res = resolveMapStyle({
      provider: "versatiles",
      configured: true,
      style_url: null,
    });
    expect(res.error).toBeNull();
    expect(res.style).toBe(VERSATILES_ECLIPSE_STYLE);
    expect(res.attribution).toContain("VersaTiles");
  });

  it("reports Map key required when configured is false", () => {
    const res = resolveMapStyle({
      provider: "maptiler",
      configured: false,
      style_url: null,
    });
    expect(res.error).toBe("Map key required");
  });
});

describe("ensureRouteLayers idempotency & casing", () => {
  it("adds traveled/remaining sources and casing + line layers idempotently", () => {
    const sources = new Map<string, unknown>();
    const layers = new Map<string, unknown>();

    const mockMap = {
      isStyleLoaded: () => true,
      getSource: (id: string) => sources.get(id),
      addSource: vi.fn((id: string, def: unknown) => {
        sources.set(id, def);
      }),
      getLayer: (id: string) => layers.get(id),
      addLayer: vi.fn((def: { id: string }) => {
        layers.set(def.id, def);
      }),
    } as unknown as Parameters<typeof ensureRouteLayers>[0];

    expect(ensureRouteLayers(mockMap)).toBe(true);
    expect(sources.has("route-traveled")).toBe(true);
    expect(sources.has("route-remaining")).toBe(true);
    expect(layers.has("route-traveled-casing")).toBe(true);
    expect(layers.has("route-traveled-line")).toBe(true);
    expect(layers.has("route-remaining-casing")).toBe(true);
    expect(layers.has("route-remaining-line")).toBe(true);

    // Calling again is idempotent
    expect(ensureRouteLayers(mockMap)).toBe(true);
    expect(mockMap.addSource).toHaveBeenCalledTimes(2);
    expect(mockMap.addLayer).toHaveBeenCalledTimes(4);
  });
});

describe("navigationMotion interpolation & discontinuity handling", () => {
  it("interpolates heading along shortest angular path across 0/360", () => {
    expect(shortestAngleDeltaDeg(350, 10)).toBe(20);
    expect(shortestAngleDeltaDeg(10, 350)).toBe(-20);
    expect(lerpHeadingDeg(350, 10, 0.5)).toBeCloseTo(0, 5);
    expect(lerpHeadingDeg(10, 350, 0.5)).toBeCloseTo(0, 5);
  });

  it("interpolates coordinates and resets on large jumps or missing coordinates", () => {
    const mid = lerpLngLat([13.0, 52.0], [13.2, 52.4], 0.5);
    expect(mid[0]).toBeCloseTo(13.1, 6);
    expect(mid[1]).toBeCloseTo(52.2, 6);

    expect(shouldResetInterpolation(null, [13.388, 52.517])).toBe(true);
    expect(shouldResetInterpolation([13.388, 52.517], [13.3885, 52.5172])).toBe(
      false,
    );
    expect(shouldResetInterpolation([13.388, 52.517], [13.5, 52.6])).toBe(true);
  });
});
