import type { StyleSpecification } from "maplibre-gl";

/**
 * Keyless dark automotive MapLibre style backed by VersaTiles Shortbread vector tiles.
 * Uses deep midnight-navy surfaces and electric-slate roads without external sprite dependencies.
 */
export const VISTEON_DARK_MAP_STYLE: StyleSpecification = {
  version: 8,
  name: "Visteon Automotive Dark",
  glyphs: "https://tiles.versatiles.org/assets/glyphs/{fontstack}/{range}.pbf",
  sources: {
    versatiles: {
      type: "vector",
      tiles: ["https://tiles.versatiles.org/tiles/osm-vector/{z}/{x}/{y}"],
      minzoom: 0,
      maxzoom: 14,
      attribution: "© VersaTiles / OpenStreetMap contributors",
    },
  },
  layers: [
    {
      id: "background",
      type: "background",
      paint: {
        "background-color": "#061121",
      },
    },
    {
      id: "ocean",
      type: "fill",
      source: "versatiles",
      "source-layer": "ocean",
      paint: {
        "fill-color": "#040c18",
      },
    },
    {
      id: "water",
      type: "fill",
      source: "versatiles",
      "source-layer": "water_polygons",
      paint: {
        "fill-color": "#051020",
      },
    },
    {
      id: "land",
      type: "fill",
      source: "versatiles",
      "source-layer": "land",
      paint: {
        "fill-color": "#09182e",
        "fill-opacity": 0.45,
      },
    },
    {
      id: "buildings",
      type: "fill",
      source: "versatiles",
      "source-layer": "buildings",
      minzoom: 13,
      paint: {
        "fill-color": "#0c1f3a",
        "fill-opacity": 0.65,
      },
    },
    {
      id: "streets-base",
      type: "line",
      source: "versatiles",
      "source-layer": "streets",
      layout: {
        "line-cap": "round",
        "line-join": "round",
      },
      paint: {
        "line-color": "#163054",
        "line-width": ["interpolate", ["linear"], ["zoom"], 10, 0.7, 14, 2.4, 17, 5],
      },
    },
    {
      id: "streets-secondary",
      type: "line",
      source: "versatiles",
      "source-layer": "streets",
      filter: ["in", ["get", "kind"], ["literal", ["secondary", "tertiary"]]],
      layout: {
        "line-cap": "round",
        "line-join": "round",
      },
      paint: {
        "line-color": "#1e4475",
        "line-width": ["interpolate", ["linear"], ["zoom"], 9, 1, 14, 3.5, 17, 8],
      },
    },
    {
      id: "streets-major",
      type: "line",
      source: "versatiles",
      "source-layer": "streets",
      filter: ["in", ["get", "kind"], ["literal", ["motorway", "trunk", "primary"]]],
      layout: {
        "line-cap": "round",
        "line-join": "round",
      },
      paint: {
        "line-color": "#2a5d9e",
        "line-width": ["interpolate", ["linear"], ["zoom"], 7, 1, 14, 4.5, 17, 10],
      },
    },
    {
      id: "street-labels",
      type: "symbol",
      source: "versatiles",
      "source-layer": "street_labels",
      minzoom: 13,
      layout: {
        "symbol-placement": "line",
        "text-field": ["get", "name"],
        "text-font": ["noto_sans_regular"],
        "text-size": 11,
      },
      paint: {
        "text-color": "#94a3b8",
        "text-halo-color": "#061121",
        "text-halo-width": 1.2,
      },
    },
    {
      id: "place-labels",
      type: "symbol",
      source: "versatiles",
      "source-layer": "place_labels",
      minzoom: 8,
      layout: {
        "text-field": ["get", "name"],
        "text-font": ["noto_sans_bold"],
        "text-size": ["interpolate", ["linear"], ["zoom"], 8, 11, 14, 14],
      },
      paint: {
        "text-color": "#cbd5e1",
        "text-halo-color": "#061121",
        "text-halo-width": 1.5,
      },
    },
  ],
};
