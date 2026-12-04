#!/usr/bin/env bash
# Example Chromium kiosk startup script for Raspberry Pi 4 display
# Adjust CHROMIUM_BIN and URL if needed.

CHROMIUM_BIN="${CHROMIUM_BIN:-chromium-browser}"
if ! command -v "$CHROMIUM_BIN" >/dev/null 2>&1; then
  CHROMIUM_BIN="chromium"
fi

COCKPIT_URL="${COCKPIT_URL:-http://127.0.0.1:8000/}"

exec "$CHROMIUM_BIN" \
  --kiosk \
  --noerrdialogs \
  --disable-infobars \
  --disable-session-crashed-bubble \
  --check-for-update-interval=31536000 \
  --autoplay-policy=no-user-gesture-required \
  "$COCKPIT_URL"
