import { useEffect, useMemo, useRef, useState } from "react";
import * as maplibregl from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import {
  IconArrowLeft,
  IconArrowUp,
  IconArrowsMaximize,
  IconArrowsMinimize,
  IconCompass,
  IconCurrentLocation,
  IconFlag,
  IconMapOff,
  IconMinus,
  IconNavigation,
  IconPlus,
  IconVolume,
  IconVolumeOff,
  IconX,
} from "@tabler/icons-react";
import {
  useCapabilities,
  useConnection,
  useExpandedPanel,
  useNavigation,
  usePreferences,
  useRoute,
  useSetExpandedPanel,
  useUpdatePreferences,
  useVehicle,
  useWsState,
} from "@/store/cockpitStore";
import { sendCockpitCommand } from "@/lib/cockpitCommands";
import { haversineMeters, splitRouteByProgress } from "@/lib/statusDerivations";
import {
  lerpHeadingDeg,
  lerpLngLat,
  shortestAngleDeltaDeg,
  shouldResetInterpolation,
} from "@/lib/navigationMotion";
import { VISTEON_DARK_MAP_STYLE } from "@/lib/mapStyle";
import { ManeuverOverlay } from "./ManeuverOverlay";

export const VERSATILES_ECLIPSE_STYLE =
  "https://tiles.versatiles.org/assets/styles/eclipse/style.json";

export const EMPTY_FEATURE_COLLECTION = {
  type: "FeatureCollection" as const,
  features: [],
};
maplibregl.setWorkerUrl(workerUrl);

export interface RuntimeMapConfig {
  provider?: string;
  configured?: boolean;
  style_url?: string | null;
  attribution?: string;
}

export function resolveMapStyle(cfg: RuntimeMapConfig | null): {
  style: maplibregl.StyleSpecification | string;
  error: string | null;
  attribution: string;
} {
  const attribution =
    cfg?.attribution ?? "© VersaTiles / OpenStreetMap contributors";
  if (cfg && cfg.configured === false) {
    return {
      style: VISTEON_DARK_MAP_STYLE,
      error: "Map key required",
      attribution,
    };
  }
  if (cfg && cfg.style_url) {
    return { style: cfg.style_url, error: null, attribution };
  }
  return { style: VERSATILES_ECLIPSE_STYLE, error: null, attribution };
}

export function ensureRouteLayers(map: maplibregl.Map): boolean {
  if (!map.isStyleLoaded()) return false;

  if (!map.getSource("route-traveled")) {
    map.addSource("route-traveled", {
      type: "geojson",
      data: EMPTY_FEATURE_COLLECTION,
    });
  }
  if (!map.getLayer("route-traveled-casing")) {
    map.addLayer({
      id: "route-traveled-casing",
      type: "line",
      source: "route-traveled",
      paint: {
        "line-color": "#0B192E",
        "line-width": ["interpolate", ["linear"], ["zoom"], 10, 5, 14, 7, 17, 10],
        "line-opacity": 0.9,
      },
      layout: {
        "line-cap": "round",
        "line-join": "round",
      },
    });
  }
  if (!map.getLayer("route-traveled-line")) {
    map.addLayer({
      id: "route-traveled-line",
      type: "line",
      source: "route-traveled",
      paint: {
        "line-color": "#3C5470",
        "line-width": ["interpolate", ["linear"], ["zoom"], 10, 3, 14, 4.5, 17, 6.5],
        "line-opacity": 0.85,
      },
      layout: {
        "line-cap": "round",
        "line-join": "round",
      },
    });
  }

  if (!map.getSource("route-remaining")) {
    map.addSource("route-remaining", {
      type: "geojson",
      data: EMPTY_FEATURE_COLLECTION,
    });
  }
  if (!map.getLayer("route-remaining-casing")) {
    map.addLayer({
      id: "route-remaining-casing",
      type: "line",
      source: "route-remaining",
      paint: {
        "line-color": "#0B192E",
        "line-width": ["interpolate", ["linear"], ["zoom"], 10, 6.5, 14, 9, 17, 12.5],
        "line-opacity": 0.95,
      },
      layout: {
        "line-cap": "round",
        "line-join": "round",
      },
    });
  }
  if (!map.getLayer("route-remaining-line")) {
    map.addLayer({
      id: "route-remaining-line",
      type: "line",
      source: "route-remaining",
      paint: {
        "line-color": "#508FE8",
        "line-width": ["interpolate", ["linear"], ["zoom"], 10, 4, 14, 6, 17, 9],
        "line-opacity": 0.96,
      },
      layout: {
        "line-cap": "round",
        "line-join": "round",
      },
    });
  }
  return true;
}

function createVehicleMarkerEl(): HTMLDivElement {
  const el = document.createElement("div");
  el.style.width = "30px";
  el.style.height = "30px";
  el.style.display = "grid";
  el.style.placeItems = "center";
  el.innerHTML = `<svg viewBox="0 0 32 32" width="30" height="30" aria-hidden="true">
    <polygon points="16,3 26,26 16,20.5 6,26" fill="#508FE8" stroke="#071426" stroke-width="2.4" stroke-linejoin="round" />
    <polygon points="16,6.5 22.5,22.5 16,18.5 9.5,22.5" fill="#E2E8F0" fill-opacity="0.28" />
  </svg>`;
  return el;
}

function SvgRouteFallback({
  traveled,
  remaining,
  vehicleLonLat,
  headingDeg,
  reason,
}: {
  traveled: Array<[number, number]>;
  remaining: Array<[number, number]>;
  vehicleLonLat: [number, number] | null;
  headingDeg: number | null;
  reason: string;
}) {
  const allPts = useMemo(() => {
    const pts = [...traveled, ...remaining];
    if (vehicleLonLat) pts.push(vehicleLonLat);
    return pts;
  }, [traveled, remaining, vehicleLonLat]);

  const project = useMemo(() => {
    if (allPts.length === 0) return null;
    let minLon = Infinity;
    let maxLon = -Infinity;
    let minLat = Infinity;
    let maxLat = -Infinity;
    for (const [lon, lat] of allPts) {
      if (lon < minLon) minLon = lon;
      if (lon > maxLon) maxLon = lon;
      if (lat < minLat) minLat = lat;
      if (lat > maxLat) maxLat = lat;
    }
    const spanLon = Math.max(0.004, maxLon - minLon);
    const spanLat = Math.max(0.004, maxLat - minLat);
    return ([lon, lat]: readonly [number, number]): [number, number] => {
      const x = 60 + ((lon - minLon) / spanLon) * 480;
      const y = 320 - ((lat - minLat) / spanLat) * 240;
      return [x, y];
    };
  }, [allPts]);

  const toPointsAttr = (pts: Array<[number, number]>) =>
    project
      ? pts
        .map((p) => {
          const [x, y] = project(p);
          return `${x.toFixed(1)},${y.toFixed(1)}`;
        })
        .join(" ")
      : "";

  const vehXY = vehicleLonLat && project ? project(vehicleLonLat) : null;

  return (
    <div
      data-testid="map-svg-fallback"
      className="relative flex h-full w-full items-center justify-center bg-[#061121]"
    >
      <svg viewBox="0 0 600 400" className="h-full w-full">
        <defs>
          <pattern
            id="cockpit-grid"
            width="40"
            height="40"
            patternUnits="userSpaceOnUse"
          >
            <path
              d="M 40 0 L 0 0 0 40"
              fill="none"
              stroke="rgba(56,189,248,0.08)"
              strokeWidth="1"
            />
          </pattern>
        </defs>
        <rect width="600" height="400" fill="url(#cockpit-grid)" />

        {traveled.length >= 2 && (
          <>
            <polyline
              fill="none"
              stroke="#0B192E"
              strokeWidth="8"
              strokeLinecap="round"
              strokeLinejoin="round"
              points={toPointsAttr(traveled)}
            />
            <polyline
              fill="none"
              stroke="#3C5470"
              strokeWidth="5"
              strokeLinecap="round"
              strokeLinejoin="round"
              points={toPointsAttr(traveled)}
            />
          </>
        )}

        {remaining.length >= 2 && (
          <>
            <polyline
              fill="none"
              stroke="#0B192E"
              strokeWidth="10"
              strokeLinecap="round"
              strokeLinejoin="round"
              points={toPointsAttr(remaining)}
            />
            <polyline
              fill="none"
              stroke="#508FE8"
              strokeWidth="6.5"
              strokeLinecap="round"
              strokeLinejoin="round"
              points={toPointsAttr(remaining)}
            />
          </>
        )}

        {vehXY && (
          <g
            transform={`translate(${vehXY[0]}, ${vehXY[1]}) rotate(${headingDeg ?? 0})`}
          >
            <polygon
              points="0,-13 10,10 0,5 -10,10"
              fill="#508FE8"
              stroke="#071426"
              strokeWidth="2.2"
              strokeLinejoin="round"
            />
          </g>
        )}
      </svg>

      {allPts.length === 0 && (
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center gap-1.5 px-4 text-center">
          <IconMapOff size={24} className="text-muted-foreground" />
          <span className="text-sm font-medium text-foreground/90">{reason}</span>
        </div>
      )}
    </div>
  );
}

export function NavigationMapPanel() {
  const ws = useWsState();
  const connection = useConnection();
  const vehicle = useVehicle();
  const navigation = useNavigation();
  const route = useRoute();
  const capabilities = useCapabilities();
  const prefs = usePreferences();
  const updatePrefs = useUpdatePreferences();
  const expandedPanel = useExpandedPanel();
  const setExpandedPanel = useSetExpandedPanel();

  const isExpanded = expandedPanel === "map";
  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const markerRef = useRef<maplibregl.Marker | null>(null);
  const animFrameRef = useRef<number | null>(null);
  const renderedPosRef = useRef<[number, number] | null>(null);
  const renderedHeadingRef = useRef<number>(0);
  const lastCamPosRef = useRef<[number, number] | null>(null);
  const lastCamBearingRef = useRef<number | null>(null);
  const prevSessionKeyRef = useRef<string>("");
  const hasFramedInitialFixRef = useRef(false);
  const [mapReady, setMapReady] = useState(false);
  const [mapLoading, setMapLoading] = useState(true);
  const [webglUnavailable, setWebglUnavailable] = useState(false);
  const [tilesUnavailable, setTilesUnavailable] = useState(false);
  const [mapConfigError, setMapConfigError] = useState<string | null>(null);
  const [mapAttribution, setMapAttribution] = useState(
    "© VersaTiles / OpenStreetMap contributors",
  );

  const piOnline = ws.status === "connected" && Boolean(connection?.pi_connected);
  const hasAndroid = piOnline && Boolean(connection?.android_connected);
  const navActive = hasAndroid && Boolean(navigation?.active);

  const validCoords =
    hasAndroid &&
      vehicle?.gps_valid &&
      vehicle.lat !== null &&
      vehicle.lon !== null
      ? ([vehicle.lon, vehicle.lat] as [number, number])
      : null;

  const routeCoords = useMemo(
    () =>
      navActive && route?.available && route.geojson?.coordinates
        ? route.geojson.coordinates
        : [],
    [navActive, route?.available, route?.geojson],
  );

  const { traveled, remaining } = useMemo(
    () =>
      splitRouteByProgress(
        routeCoords,
        navigation?.progress_pct ?? null,
        navigation?.route_distance_traveled_m ?? null,
        route?.distance_m ?? null,
      ),
    [
      routeCoords,
      navigation?.progress_pct,
      navigation?.route_distance_traveled_m,
      route?.distance_m,
    ],
  );

  // Initialize single MapLibre instance once
  useEffect(() => {
    const container = mapContainerRef.current;
    if (!container || mapRef.current) return;

    let cancelled = false;
    let map: maplibregl.Map | null = null;
    let ro: ResizeObserver | null = null;
    let loadTimeout: ReturnType<typeof setTimeout> | null = null;

    const initMap = async () => {
      let styleToUse: maplibregl.StyleSpecification | string =
        "https://tiles.versatiles.org/assets/styles/eclipse/style.json";
      let configBlocked = false;
      try {
        const res = await fetch("/api/map-config", { cache: "no-store" });
        if (res.ok) {
          const cfg = (await res.json()) as RuntimeMapConfig;
          const resolved = resolveMapStyle(cfg);
          styleToUse = resolved.style;
          if (!cancelled) {
            setMapAttribution(resolved.attribution);
          }
          if (resolved.error && !cancelled) {
            setMapConfigError(resolved.error);
            setMapLoading(false);
            configBlocked = true;
          }
        }
      } catch {
        // Standalone demo or offline: keep default fallback style
      }

      if (cancelled || !mapContainerRef.current) return;

      if (configBlocked) {
        return;
      }

      const isDemo = connection?.source_mode === "demo";
      const initialCenter: [number, number] =
        validCoords ?? (isDemo ? [13.388, 52.517] : [0, 0]);
      const initialZoom = validCoords || isDemo ? 14.5 : 1;
      if (validCoords || isDemo) {
        hasFramedInitialFixRef.current = true;
      }

      try {
        map = new maplibregl.Map({
          container: mapContainerRef.current,
          style: styleToUse,
          center: initialCenter,
          zoom: initialZoom,
          pitch: validCoords || isDemo ? 32 : 0,
          attributionControl: false,
        });
      } catch (err) {
        console.warn("[MapLibre] WebGL initialization failed:", err);
        if (!cancelled) {
          setWebglUnavailable(true);
          setMapLoading(false);
        }
        return;
      }

      mapRef.current = map;

      // Bounded loading timeout so "Loading map" never persists indefinitely
      loadTimeout = setTimeout(() => {
        if (!cancelled && !map?.isStyleLoaded()) {
          console.warn("[MapLibre] Style load timed out after 30s");
          setTilesUnavailable(true);
          setMapLoading(false);
        }
      }, 30000);

      const handleStyleReady = () => {
        if (!map || cancelled) return;
        if (ensureRouteLayers(map)) {
          if (loadTimeout) {
            clearTimeout(loadTimeout);
            loadTimeout = null;
          }
          setMapReady(true);
          setMapLoading(false);
          setTilesUnavailable(false);
        }
      };

      map.on("style.load", handleStyleReady);
      map.on("styledata", handleStyleReady);
      map.on("load", handleStyleReady);

      map.on("sourcedata", (ev) => {
        if (cancelled) return;
        const loaded = (ev as unknown as { isSourceLoaded?: boolean }).isSourceLoaded;
        if (loaded) {
          setTilesUnavailable(false);
          setMapLoading(false);
        }
      });

      map.on("error", (ev) => {
        if (cancelled) return;
        const errEv = ev as unknown as {
          sourceId?: string;
          error?: { message?: string; status?: number };
        };
        const status = errEv?.error?.status;
        const msg = errEv?.error?.message ?? "";
        console.warn("[MapLibre] Map error:", {
          sourceId: errEv?.sourceId,
          status,
          message: msg,
        });
        if (status === 401 || status === 403) {
          setTilesUnavailable(true);
          setMapLoading(false);
        }
      });

      ro = new ResizeObserver(() => {
        map?.resize();
      });
      ro.observe(mapContainerRef.current);

      const pauseFollowOnManualInput = (ev: { originalEvent?: unknown }) => {
        if (ev?.originalEvent) {
          updatePrefs({ followVehicle: false });
        }
      };
      map.on("dragstart", pauseFollowOnManualInput);
      map.on("wheel", pauseFollowOnManualInput);
      map.on("rotatestart", pauseFollowOnManualInput);
      map.on("pitchstart", pauseFollowOnManualInput);
    };

    void initMap();

    return () => {
      cancelled = true;
      if (loadTimeout) clearTimeout(loadTimeout);
      ro?.disconnect();
      markerRef.current?.remove();
      markerRef.current = null;
      map?.remove();
      mapRef.current = null;
      setMapReady(false);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Resize MapLibre on expand/collapse without recreating WebGL context
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const id = requestAnimationFrame(() => map.resize());
    return () => cancelAnimationFrame(id);
  }, [isExpanded]);

  // Update GeoJSON route sources (restoring layers if style reloaded)
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (!mapReady && !ensureRouteLayers(map)) return;
    ensureRouteLayers(map);

    const traveledSrc = map.getSource("route-traveled") as
      | maplibregl.GeoJSONSource
      | undefined;
    const remainingSrc = map.getSource("route-remaining") as
      | maplibregl.GeoJSONSource
      | undefined;

    if (traveledSrc) {
      traveledSrc.setData(
        traveled.length >= 2
          ? {
            type: "Feature",
            properties: {},
            geometry: { type: "LineString", coordinates: traveled },
          }
          : EMPTY_FEATURE_COLLECTION,
      );
    }

    if (remainingSrc) {
      remainingSrc.setData(
        remaining.length >= 2
          ? {
            type: "Feature",
            properties: {},
            geometry: { type: "LineString", coordinates: remaining },
          }
          : EMPTY_FEATURE_COLLECTION,
      );
    }
  }, [mapReady, traveled, remaining, isExpanded]);

  // Smooth vehicle marker & heading interpolation + camera follow
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    if (animFrameRef.current !== null) {
      cancelAnimationFrame(animFrameRef.current);
      animFrameRef.current = null;
    }

    const sessionKey = `${connection?.source_mode ?? ""}:${vehicle?.simulated ? "1" : "0"}:${navigation?.session_id ?? ""}:${route?.route_id ?? ""}`;
    const sessionChanged =
      prevSessionKeyRef.current !== "" && prevSessionKeyRef.current !== sessionKey;
    prevSessionKeyRef.current = sessionKey;

    if (!validCoords) {
      markerRef.current?.remove();
      markerRef.current = null;
      renderedPosRef.current = null;
      lastCamPosRef.current = null;
      lastCamBearingRef.current = null;
      return;
    }

    const targetHeading =
      vehicle?.heading_deg !== null && vehicle?.heading_deg !== undefined
        ? vehicle.heading_deg
        : renderedHeadingRef.current;

    const snap =
      sessionChanged ||
      !markerRef.current ||
      shouldResetInterpolation(renderedPosRef.current, validCoords);

    if (!markerRef.current) {
      markerRef.current = new maplibregl.Marker({
        element: createVehicleMarkerEl(),
        rotationAlignment: "map",
      })
        .setLngLat(validCoords)
        .setRotation(targetHeading)
        .addTo(map);
      renderedPosRef.current = validCoords;
      renderedHeadingRef.current = targetHeading;
    } else if (snap) {
      markerRef.current.setLngLat(validCoords).setRotation(targetHeading);
      renderedPosRef.current = validCoords;
      renderedHeadingRef.current = targetHeading;
    } else {
      const startPos = renderedPosRef.current!;
      const startHeading = renderedHeadingRef.current;
      const startTime = performance.now();
      const durationMs = 350;

      const step = (now: number) => {
        const t = Math.min(1, (now - startTime) / durationMs);
        const eased = 1 - (1 - t) * (1 - t);
        const pos = lerpLngLat(startPos, validCoords, eased);
        const hdg = lerpHeadingDeg(startHeading, targetHeading, eased);
        markerRef.current?.setLngLat(pos).setRotation(hdg);
        renderedPosRef.current = pos;
        renderedHeadingRef.current = hdg;
        if (t < 1) {
          animFrameRef.current = requestAnimationFrame(step);
        } else {
          animFrameRef.current = null;
        }
      };
      animFrameRef.current = requestAnimationFrame(step);
    }

    const desiredBearing =
      prefs.mapOrientation === "heading" && vehicle?.heading_deg != null
        ? vehicle.heading_deg
        : 0;

    if (!hasFramedInitialFixRef.current || map.getZoom() < 5) {
      hasFramedInitialFixRef.current = true;
      lastCamPosRef.current = validCoords;
      lastCamBearingRef.current = desiredBearing;
      map.jumpTo({
        center: validCoords,
        zoom: navActive ? 16.2 : 15.2,
        pitch: navActive ? 48 : 38,
        bearing: desiredBearing,
        padding: { top: 110, bottom: 28, left: 0, right: 0 },
      });
    } else if (prefs.followVehicle) {
      const movedEnough =
        !lastCamPosRef.current ||
        haversineMeters(lastCamPosRef.current, validCoords) > 3;
      const rotatedEnough =
        lastCamBearingRef.current === null ||
        Math.abs(shortestAngleDeltaDeg(lastCamBearingRef.current, desiredBearing)) > 2;

      if (movedEnough || rotatedEnough) {
        lastCamPosRef.current = validCoords;
        lastCamBearingRef.current = desiredBearing;
        map.easeTo({
          center: validCoords,
          bearing: desiredBearing,
          pitch: navActive ? 48 : 38,
          padding: { top: 110, bottom: 28, left: 0, right: 0 },
          duration: 280,
          easing: (t) => t,
        });
      }
    }

    return () => {
      if (animFrameRef.current !== null) {
        cancelAnimationFrame(animFrameRef.current);
        animFrameRef.current = null;
      }
    };
  }, [
    mapReady,
    validCoords,
    vehicle?.heading_deg,
    vehicle?.simulated,
    connection?.source_mode,
    navigation?.session_id,
    route?.route_id,
    prefs.followVehicle,
    prefs.mapOrientation,
  ]);

  const handleRecenter = () => {
    updatePrefs({ followVehicle: true });
    const map = mapRef.current;
    if (!map) return;
    if (validCoords) {
      map.easeTo({
        center: validCoords,
        zoom: navActive ? 16.2 : 15.2,
        pitch: navActive ? 48 : 38,
        padding: { top: 110, bottom: 28, left: 0, right: 0 },
        bearing:
          prefs.mapOrientation === "heading" && vehicle?.heading_deg != null
            ? vehicle.heading_deg
            : 0,
        duration: 400,
      });
    } else if (routeCoords.length >= 2) {
      const bounds = new maplibregl.LngLatBounds(routeCoords[0], routeCoords[0]);
      for (const pt of routeCoords) bounds.extend(pt);
      map.fitBounds(bounds, { padding: 48, duration: 400 });
    }
  };

  const canMuteNav =
    hasAndroid &&
    Boolean(capabilities?.supported_commands.includes("MUTE_NAV")) &&
    Boolean(capabilities?.supported_commands.includes("UNMUTE_NAV"));
  const canStopNav =
    hasAndroid &&
    Boolean(navigation?.active) &&
    Boolean(capabilities?.supported_commands.includes("STOP_NAV"));

  const etaText =
    hasAndroid && navigation?.eta_ms
      ? new Date(navigation.eta_ms).toLocaleTimeString([], {
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      })
      : "—";

  const remainingDistText =
    hasAndroid && navigation?.remaining_distance_m != null
      ? `${(navigation.remaining_distance_m / 1000).toFixed(1)} km`
      : "—";

  const remainingTimeText =
    hasAndroid && navigation?.remaining_time_s != null
      ? `${Math.max(1, Math.ceil(navigation.remaining_time_s / 60))} min`
      : "—";

  const statusNote = !piOnline
    ? "Dashboard disconnected"
    : !hasAndroid
      ? "Phone disconnected"
      : !vehicle?.gps_valid
        ? "GPS unavailable"
        : mapConfigError
          ? mapConfigError
          : tilesUnavailable
            ? "Map unavailable"
            : mapLoading && !webglUnavailable
              ? "Loading map"
              : navActive && !route?.available
                ? "Route unavailable"
                : null;

  const showNavControls = navActive || isExpanded;

  const compactSpeed =
    hasAndroid && vehicle?.speed_kmh !== null && vehicle?.speed_kmh !== undefined
      ? Math.round(vehicle.speed_kmh)
      : null;
  const compactLimit =
    hasAndroid && vehicle?.speed_limit_valid && vehicle.speed_limit_kmh !== null
      ? Math.round(vehicle.speed_limit_kmh)
      : null;

  return (
    <section
      data-testid="navigation-map-panel"
      data-expanded={isExpanded ? "true" : "false"}
      className={
        isExpanded
          ? "cockpit-panel fixed inset-x-3 bottom-3 top-[calc(clamp(2.75rem,6.5dvh,3.75rem)+clamp(2.25rem,5dvh,2.75rem)+1rem)] z-40 flex min-h-0 flex-col overflow-hidden rounded-2xl"
          : "cockpit-panel relative flex min-h-0 flex-1 flex-col overflow-hidden rounded-2xl"
      }
    >
      {/* Map canvas */}
      <div className="relative min-h-0 flex-1 overflow-hidden bg-[#061121]">
        <div
          ref={mapContainerRef}
          data-testid="maplibre-container"
          className="absolute inset-0 h-full w-full"
        />
        {(webglUnavailable || mapConfigError || tilesUnavailable) && (
          <div className="absolute inset-0 z-10">
            <SvgRouteFallback
              traveled={traveled}
              remaining={remaining}
              vehicleLonLat={validCoords}
              headingDeg={vehicle?.heading_deg ?? null}
              reason={statusNote ?? "Map unavailable"}
            />
          </div>
        )}

        {/* Reserved non-overlapping overlay grid */}
        <div className="pointer-events-none absolute inset-0 z-20 flex flex-col justify-between p-2.5 sm:p-3">
          {/* Upper region: Maneuver (left) + Map controls (right) */}
          <div className="flex min-h-0 flex-1 items-start justify-between gap-2 overflow-hidden">
            {/* Upper-left: Expanded speed HUD + Maneuver overlay */}
            <div className="flex min-w-0 flex-col gap-2">
              {isExpanded && (
                <div className="cockpit-maneuver-glass pointer-events-auto flex items-center gap-3 self-start rounded-xl px-3 py-1.5">
                  <button
                    type="button"
                    onClick={() => setExpandedPanel("none")}
                    data-testid="collapse-map-btn"
                    className="flex items-center gap-1 text-xs font-medium text-primary hover:underline"
                  >
                    <IconArrowLeft size={15} />
                    <span>Dashboard</span>
                  </button>
                  <span className="h-4 w-px bg-border" />
                  <div className="flex items-baseline gap-1">
                    <span className="text-lg font-bold tabular-nums">
                      {compactSpeed ?? "—"}
                    </span>
                    <span className="text-[11px] text-muted-foreground">km/h</span>
                  </div>
                  <div className="grid h-7 w-7 place-items-center rounded-full border-2 border-red-600 bg-white text-xs font-bold text-slate-900">
                    {compactLimit ?? "—"}
                  </div>
                </div>
              )}

              <ManeuverOverlay navigation={hasAndroid ? navigation : null} />
            </div>

            {/* Upper-right: Dedicated controls region (wraps cleanly so it never reaches route summary) */}
            <div
              data-testid="map-controls-region"
              className="pointer-events-auto flex max-h-full shrink-0 flex-col flex-wrap-reverse content-end gap-1.5"
            >
              <button
                type="button"
                onClick={() => setExpandedPanel(isExpanded ? "none" : "map")}
                data-testid="toggle-expand-map-btn"
                aria-label={isExpanded ? "Collapse map" : "Expand map"}
                title={isExpanded ? "Collapse map" : "Expand map"}
                className="cockpit-maneuver-glass grid h-8 w-8 place-items-center rounded-lg text-primary transition hover:bg-primary/20 sm:h-9 sm:w-9"
              >
                {isExpanded ? (
                  <IconArrowsMinimize size={17} />
                ) : (
                  <IconArrowsMaximize size={17} />
                )}
              </button>

              {showNavControls && (
                <>
                  <button
                    type="button"
                    onClick={() => mapRef.current?.zoomIn({ duration: 250 })}
                    disabled={webglUnavailable || Boolean(mapConfigError) || tilesUnavailable}
                    data-testid="map-zoom-in-btn"
                    aria-label="Zoom in"
                    title="Zoom in"
                    className="cockpit-maneuver-glass grid h-8 w-8 place-items-center rounded-lg text-foreground transition hover:bg-muted disabled:opacity-40 sm:h-9 sm:w-9"
                  >
                    <IconPlus size={17} />
                  </button>

                  <button
                    type="button"
                    onClick={() => mapRef.current?.zoomOut({ duration: 250 })}
                    disabled={webglUnavailable || Boolean(mapConfigError) || tilesUnavailable}
                    data-testid="map-zoom-out-btn"
                    aria-label="Zoom out"
                    title="Zoom out"
                    className="cockpit-maneuver-glass grid h-8 w-8 place-items-center rounded-lg text-foreground transition hover:bg-muted disabled:opacity-40 sm:h-9 sm:w-9"
                  >
                    <IconMinus size={17} />
                  </button>

                  <button
                    type="button"
                    onClick={handleRecenter}
                    data-testid="map-recenter-btn"
                    aria-label="Recenter map"
                    title="Recenter on vehicle"
                    className={`cockpit-maneuver-glass grid h-8 w-8 place-items-center rounded-lg transition hover:bg-muted sm:h-9 sm:w-9 ${prefs.followVehicle ? "text-primary" : "text-foreground/85"
                      }`}
                  >
                    <IconCurrentLocation size={17} />
                  </button>

                  <button
                    type="button"
                    onClick={() =>
                      updatePrefs({
                        mapOrientation:
                          prefs.mapOrientation === "heading" ? "north" : "heading",
                      })
                    }
                    data-testid="map-orientation-btn"
                    aria-label={
                      prefs.mapOrientation === "heading"
                        ? "Switch to North-up"
                        : "Switch to Heading-up"
                    }
                    title={
                      prefs.mapOrientation === "heading"
                        ? "Heading-up"
                        : "North-up"
                    }
                    className="cockpit-maneuver-glass grid h-8 w-8 place-items-center rounded-lg text-foreground transition hover:bg-muted sm:h-9 sm:w-9"
                  >
                    {prefs.mapOrientation === "heading" ? (
                      <IconNavigation size={17} className="text-primary" />
                    ) : (
                      <IconCompass size={17} />
                    )}
                  </button>
                </>
              )}

              {navActive && (
                <button
                  type="button"
                  disabled={!canMuteNav}
                  onClick={() =>
                    sendCockpitCommand({
                      cmd: navigation?.muted ? "UNMUTE_NAV" : "MUTE_NAV",
                      args: {},
                    })
                  }
                  data-testid="nav-mute-btn"
                  aria-label={
                    navigation?.muted ? "Unmute navigation" : "Mute navigation"
                  }
                  title={
                    navigation?.muted ? "Unmute navigation" : "Mute navigation"
                  }
                  className="cockpit-maneuver-glass grid h-8 w-8 place-items-center rounded-lg text-foreground transition hover:bg-muted disabled:opacity-40 sm:h-9 sm:w-9"
                >
                  {navigation?.muted ? (
                    <IconVolumeOff size={17} className="text-amber-400" />
                  ) : (
                    <IconVolume size={17} />
                  )}
                </button>
              )}

              {canStopNav && (
                <button
                  type="button"
                  onClick={() =>
                    sendCockpitCommand({ cmd: "STOP_NAV", args: {} })
                  }
                  data-testid="nav-stop-btn"
                  aria-label="End navigation"
                  title="End navigation"
                  className="cockpit-maneuver-glass grid h-8 w-8 place-items-center rounded-lg border-red-500/50 text-red-400 transition hover:bg-red-500/20 sm:h-9 sm:w-9"
                >
                  <IconX size={17} />
                </button>
              )}
            </div>
          </div>

          {/* Lower region: Dedicated Route Summary bar (compact when navigation inactive) */}
          <div className="shrink-0 pt-2">
            <div
              data-testid="route-summary-bar"
              className="cockpit-maneuver-glass pointer-events-auto flex flex-wrap items-center justify-between gap-2 rounded-xl px-3 py-1.5 text-xs sm:px-3.5 sm:py-2"
            >
              <div className="flex min-w-0 flex-1 items-center gap-2">
                <IconArrowUp size={15} className="shrink-0 text-primary" />
                <span
                  className="truncate font-medium"
                  title={
                    navActive
                      ? (navigation?.current_road ??
                        navigation?.destination ??
                        route?.destination ??
                        "Active route")
                      : (hasAndroid && navigation?.current_road
                        ? `${navigation.current_road} · No active navigation`
                        : "No active navigation")
                  }
                >
                  {navActive
                    ? (navigation?.current_road ??
                      navigation?.destination ??
                      route?.destination ??
                      "Active route")
                    : (hasAndroid && navigation?.current_road
                      ? `${navigation.current_road} · No active navigation`
                      : "No active navigation")}
                </span>
                {navActive && (navigation?.destination ?? route?.destination) && (
                  <span
                    className="hidden max-w-[180px] truncate text-muted-foreground sm:inline"
                    title={navigation?.destination ?? route?.destination ?? undefined}
                  >
                    → {navigation?.destination ?? route?.destination}
                  </span>
                )}
                {statusNote && (
                  <span className="shrink-0 rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-medium text-amber-300">
                    {statusNote}
                  </span>
                )}
              </div>

              <div className="flex shrink-0 items-center gap-2.5 tabular-nums sm:gap-3">
                {navActive && (
                  <>
                    <span className="flex items-center gap-1 font-semibold">
                      <IconFlag size={14} className="text-primary" />
                      {remainingDistText}
                    </span>
                    <span className="h-3 w-px bg-border" />
                    <span className="font-semibold">{remainingTimeText}</span>
                    <span className="h-3 w-px bg-border" />
                    <span className="text-[11px] text-muted-foreground">
                      ETA <strong className="text-foreground">{etaText}</strong>
                    </span>
                  </>
                )}
                <span className="hidden text-[10px] text-muted-foreground sm:inline">
                  {mapAttribution}
                </span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
