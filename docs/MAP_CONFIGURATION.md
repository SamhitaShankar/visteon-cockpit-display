# Map Provider Configuration

## Default Provider: MapTiler Cloud (Free API Key)

The dashboard uses **MapLibre GL JS** with MapTiler's hosted **Streets v2 Dark** style:

- **Style URL:** `https://api.maptiler.com/maps/streets-v2-dark/style.json?key=<VISTEON_MAP_API_KEY>`
- **Attribution:** `© MapTiler © OpenStreetMap contributors`
- **References:**
  - https://cloud.maptiler.com/
  - https://docs.maptiler.com/cloud/api/maps/
  - https://docs.maptiler.com/guides/developer/credentials/api-key/

## Configuration File (`D:\Projects\visteon-cockpit-display\.env`)

Backend `main.py` automatically loads `.env` from the repository root regardless of working directory. Paste your MapTiler key in `.env`:

```env
VISTEON_MAP_PROVIDER=maptiler
VISTEON_MAP_API_KEY=your_maptiler_api_key_here
```

Restart FastAPI for changes to take effect (no frontend rebuild required).

## Offline & Fallback Behavior

- If `VISTEON_MAP_API_KEY` is missing, invalid (401/403), or style loading exceeds 8 seconds, the map switches to `SvgRouteFallback` and continues rendering valid received route geometry and vehicle position over a dark automotive grid.
