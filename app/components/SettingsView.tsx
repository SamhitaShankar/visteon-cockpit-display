import { useEffect, useState } from "react";
import {
  IconBell,
  IconBluetooth,
  IconCompass,
  IconInfoCircle,
  IconPalette,
  IconRotateClockwise,
} from "@tabler/icons-react";
import {
  useCapabilities,
  useCockpitStore,
  useConnection,
  useNavigation,
  usePreferences,
  useSensors,
  useUpdatePreferences,
  useVehicle,
  useWsState,
  type ThemePreference,
} from "@/store/cockpitStore";
import { sendCockpitCommand } from "@/lib/cockpitCommands";
import { cockpitWsClient } from "@/ws/cockpitWsClient";
import {
  deriveBluetoothStatus,
  deriveGpsStatus,
} from "@/lib/statusDerivations";

type SettingsSection =
  | "appearance"
  | "navigation"
  | "notifications"
  | "connection"
  | "about";

const SECTIONS: ReadonlyArray<{
  id: SettingsSection;
  label: string;
  icon: typeof IconPalette;
}> = [
  { id: "appearance", label: "Appearance", icon: IconPalette },
  { id: "navigation", label: "Navigation", icon: IconCompass },
  { id: "notifications", label: "Notifications", icon: IconBell },
  { id: "connection", label: "Connection", icon: IconBluetooth },
  { id: "about", label: "About", icon: IconInfoCircle },
];

function ToggleRow({
  label,
  description,
  checked,
  disabled = false,
  onChange,
}: {
  label: string;
  description?: string;
  checked: boolean;
  disabled?: boolean;
  onChange: (next: boolean) => void;
}) {
  return (
    <label className="flex cursor-pointer items-center justify-between gap-4 rounded-xl border border-border/50 bg-muted/20 px-3.5 py-2.5">
      <div className="min-w-0">
        <div className="text-sm font-medium">{label}</div>
        {description && (
          <div className="text-xs text-muted-foreground">{description}</div>
        )}
      </div>
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
        className="h-4 w-4 shrink-0 accent-[hsl(var(--primary))]"
      />
    </label>
  );
}

export function SettingsView() {
  const [section, setSection] = useState<SettingsSection>("appearance");
  const [authStatus, setAuthStatus] = useState<{
    authorized: boolean;
    localhost: boolean;
    token_required: boolean;
  } | null>(null);
  const [tokenInput, setTokenInput] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [authBusy, setAuthBusy] = useState(false);

  useEffect(() => {
    if (section !== "connection") return;
    let cancelled = false;
    fetch("/api/auth/status", { credentials: "same-origin" })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (!cancelled && data) setAuthStatus(data);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [section]);

  const handleAuthorizeDisplay = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError(null);
    setAuthBusy(true);
    try {
      const res = await fetch("/api/auth/session", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "X-Visteon-Token": tokenInput.trim(),
        },
      });
      if (!res.ok) {
        setAuthError("Invalid access token");
        return;
      }
      setTokenInput("");
      const statusRes = await fetch("/api/auth/status", { credentials: "same-origin" });
      if (statusRes.ok) {
        setAuthStatus(await statusRes.json());
      }
      cockpitWsClient.disconnect();
      cockpitWsClient.connect();
    } catch {
      setAuthError("Could not reach backend");
    } finally {
      setAuthBusy(false);
    }
  };
  const prefs = usePreferences();
  const updatePrefs = useUpdatePreferences();
  const resetPrefs = useCockpitStore((s) => s.resetPreferences);

  const ws = useWsState();
  const connection = useConnection();
  const vehicle = useVehicle();
  const sensors = useSensors();
  const navigation = useNavigation();
  const capabilities = useCapabilities();

  const bt = deriveBluetoothStatus(ws, connection);
  const gps = deriveGpsStatus(ws, connection, vehicle, capabilities);

  const piOnline = ws.status === "connected" && Boolean(connection?.pi_connected);
  const hasAndroid = piOnline && Boolean(connection?.android_connected);
  const canToggleNavMute =
    hasAndroid &&
    Boolean(capabilities?.supported_commands.includes("MUTE_NAV")) &&
    Boolean(capabilities?.supported_commands.includes("UNMUTE_NAV"));

  return (
    <section
      data-testid="settings-view"
      className="cockpit-panel flex min-h-0 flex-1 flex-col overflow-hidden rounded-2xl p-3 sm:p-5"
    >
      <div className="flex shrink-0 items-center justify-between border-b border-border/60 pb-3">
        <h1 className="flex items-center gap-2.5 text-sm font-semibold uppercase tracking-[0.2em] sm:text-base">
          <span className="h-0.5 w-4 rounded bg-primary" />
          Settings
        </h1>
        <button
          type="button"
          onClick={resetPrefs}
          className="flex h-8 items-center gap-1.5 rounded-lg border border-border/70 px-2.5 text-xs text-muted-foreground transition hover:bg-muted hover:text-foreground"
        >
          <IconRotateClockwise size={14} />
          <span>Reset Defaults</span>
        </button>
      </div>

      <div className="mt-3 flex min-h-0 flex-1 flex-col gap-3 sm:flex-row sm:gap-5">
        {/* Category sidebar */}
        <nav className="flex shrink-0 gap-1.5 overflow-x-auto pb-1 sm:w-48 sm:flex-col sm:overflow-visible sm:pb-0">
          {SECTIONS.map((s) => {
            const active = section === s.id;
            return (
              <button
                key={s.id}
                type="button"
                onClick={() => setSection(s.id)}
                data-testid={`settings-tab-${s.id}`}
                className={`flex shrink-0 items-center gap-2.5 rounded-xl border px-3 py-2 text-left text-xs font-medium transition sm:text-sm ${
                  active
                    ? "border-primary/60 bg-primary/15 text-primary"
                    : "border-transparent text-muted-foreground hover:bg-muted/50 hover:text-foreground"
                }`}
              >
                <s.icon size={17} />
                <span>{s.label}</span>
              </button>
            );
          })}
        </nav>

        {/* Settings content */}
        <div className="cockpit-scroll min-h-0 flex-1 space-y-3 overflow-y-auto pr-1">
          {section === "appearance" && (
            <div className="space-y-3">
              <div className="rounded-xl border border-border/50 bg-muted/20 p-3.5">
                <div className="text-sm font-medium">Display Theme</div>
                <p className="mt-0.5 text-xs text-muted-foreground">
                  Dark preserves the neon cockpit contrast. Auto follows system preference.
                </p>
                <div className="mt-3 grid grid-cols-3 gap-2">
                  {(["dark", "light", "auto"] as ThemePreference[]).map((mode) => (
                    <button
                      key={mode}
                      type="button"
                      onClick={() => updatePrefs({ theme: mode })}
                      data-testid={`theme-${mode}-btn`}
                      className={`rounded-lg border py-2 text-xs font-semibold capitalize transition sm:text-sm ${
                        prefs.theme === mode
                          ? "border-primary bg-primary/20 text-primary"
                          : "border-border/70 bg-background/40 text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      {mode}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}

          {section === "navigation" && (
            <div className="space-y-2.5">
              <div className="rounded-xl border border-border/50 bg-muted/20 p-3.5">
                <div className="text-sm font-medium">Map Orientation</div>
                <div className="mt-2 grid grid-cols-2 gap-2">
                  {(
                    [
                      { id: "heading", label: "Heading-Up" },
                      { id: "north", label: "North-Up" },
                    ] as const
                  ).map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => updatePrefs({ mapOrientation: opt.id })}
                      className={`rounded-lg border py-2 text-xs font-semibold transition sm:text-sm ${
                        prefs.mapOrientation === opt.id
                          ? "border-primary bg-primary/20 text-primary"
                          : "border-border/70 bg-background/40 text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>

              <ToggleRow
                label="Follow Vehicle"
                description="Keep the map camera centered on current GPS position"
                checked={prefs.followVehicle}
                onChange={(v) => updatePrefs({ followVehicle: v })}
              />

              <ToggleRow
                label="Voice Guidance Muted"
                description={
                  canToggleNavMute
                    ? "Mute or unmute turn-by-turn voice prompts"
                    : "Connect phone to adjust voice guidance"
                }
                checked={Boolean(navigation?.muted)}
                disabled={!canToggleNavMute}
                onChange={(mute) =>
                  sendCockpitCommand({
                    cmd: mute ? "MUTE_NAV" : "UNMUTE_NAV",
                    args: {},
                  })
                }
              />
            </div>
          )}

          {section === "notifications" && (
            <div className="space-y-2.5">
              <p className="rounded-lg border border-primary/25 bg-primary/10 px-3 py-2 text-xs text-muted-foreground">
                Controls how notifications appear on this display. Critical vehicle warnings always remain visible.
              </p>

              <ToggleRow
                label="Show SMS Popups"
                checked={prefs.notifySms}
                onChange={(v) => updatePrefs({ notifySms: v })}
              />
              <ToggleRow
                label="Show WhatsApp Popups"
                checked={prefs.notifyWhatsapp}
                onChange={(v) => updatePrefs({ notifyWhatsapp: v })}
              />
              <ToggleRow
                label="Show Instagram Popups"
                checked={prefs.notifyInstagram}
                onChange={(v) => updatePrefs({ notifyInstagram: v })}
              />
              <ToggleRow
                label="Show Incoming Call Popups"
                checked={prefs.notifyCalls}
                onChange={(v) => updatePrefs({ notifyCalls: v })}
              />
              <ToggleRow
                label="Privacy Mode (Hide Message Previews)"
                description="Masks notification previews on the cockpit display"
                checked={prefs.privacyHidePreviews}
                onChange={(v) => updatePrefs({ privacyHidePreviews: v })}
              />

              <div className="rounded-xl border border-border/50 bg-muted/20 px-3.5 py-2.5">
                <div className="flex items-center justify-between text-sm font-medium">
                  <span>Popup Display Duration</span>
                  <span className="tabular-nums text-primary">
                    {prefs.popupDurationSec}s
                  </span>
                </div>
                <input
                  type="range"
                  min={3}
                  max={12}
                  value={prefs.popupDurationSec}
                  onChange={(e) =>
                    updatePrefs({ popupDurationSec: Number(e.target.value) })
                  }
                  className="mt-2 h-1.5 w-full accent-[hsl(var(--primary))]"
                />
              </div>
            </div>
          )}

          {section === "connection" && (
            <div className="grid gap-2.5 sm:grid-cols-2">
              {[
                {
                  k: "Dashboard Connectivity",
                  v: ws.status === "connected" ? "Connected" : ws.status === "reconnecting" ? "Reconnecting" : "Disconnected",
                },
                {
                  k: "Phone Connection",
                  v: bt.connected ? "Connected" : bt.label,
                },
                {
                  k: "Device Name",
                  v: connection?.android_connected ? (connection.device_name ?? "Bluetooth Device") : "—",
                },
                {
                  k: "Bluetooth Transport",
                  v:
                    connection?.transport === "rfcomm"
                      ? "Bluetooth Classic"
                      : connection?.transport === "ble"
                        ? "Bluetooth Low Energy"
                        : connection?.transport === "demo"
                          ? "Demo"
                          : "Unavailable",
                },
                {
                  k: "GPS Status",
                  v: gps.label,
                },
                {
                  k: "Vehicle Sensors",
                  v: `${sensors?.fuel.available ? "Fuel" : "Fuel N/A"} · ${
                    sensors?.battery.available ? "Battery" : "Battery N/A"
                  } · ${sensors?.engine_temp.available ? "Temp" : "Temp N/A"}`,
                },
              ].map((item) => (
                <div
                  key={item.k}
                  className="rounded-xl border border-border/50 bg-muted/20 px-3.5 py-2.5"
                >
                  <div className="text-[11px] uppercase tracking-wider text-muted-foreground">
                    {item.k}
                  </div>
                  <div className="mt-0.5 truncate text-sm font-semibold">
                    {item.v}
                  </div>
                </div>
              ))}

              <div className="rounded-xl border border-border/50 bg-muted/20 px-3.5 py-3 sm:col-span-2">
                  <div className="flex items-center justify-between gap-2">
                  <div>
                    <div className="text-[11px] uppercase tracking-wider text-muted-foreground">
                      Remote Control Authorization
                    </div>
                    <div className="mt-0.5 text-sm font-semibold">
                      {authStatus === null
                        ? "Checking..."
                        : authStatus.authorized
                          ? authStatus.localhost
                            ? "Localhost Display (Authorized)"
                            : "Trusted Display (Authorized)"
                          : "Read-Only (Authorization Required)"}
                    </div>
                  </div>
                  {authStatus?.authorized && !authStatus.localhost && authStatus.token_required && (
                    <button
                      type="button"
                      onClick={async () => {
                        await fetch("/api/auth/session", {
                          method: "DELETE",
                          credentials: "same-origin",
                        });
                        const s = await fetch("/api/auth/status", { credentials: "same-origin" });
                        if (s.ok) setAuthStatus(await s.json());
                      }}
                      className="rounded-lg border border-border/70 px-2.5 py-1 text-xs font-medium text-muted-foreground hover:border-red-400/50 hover:text-red-300"
                    >
                      Sign Out
                    </button>
                  )}
                </div>
                {authStatus && !authStatus.authorized && authStatus.token_required && (
                  <form onSubmit={handleAuthorizeDisplay} className="mt-2.5 flex gap-2">
                    <input
                      type="password"
                      value={tokenInput}
                      onChange={(e) => setTokenInput(e.target.value)}
                      placeholder="Enter Pi access token"
                      className="min-w-0 flex-1 rounded-lg border border-border/70 bg-background/70 px-3 py-1.5 text-xs focus:border-primary focus:outline-none"
                    />
                    <button
                      type="submit"
                      disabled={authBusy || !tokenInput.trim()}
                      className="rounded-lg border border-primary/50 bg-primary/15 px-3 py-1.5 text-xs font-medium text-primary hover:bg-primary/25 disabled:opacity-50"
                    >
                      {authBusy ? "Authorizing..." : "Authorize"}
                    </button>
                  </form>
                )}
                {authError && (
                  <div className="mt-1.5 text-xs text-red-400">{authError}</div>
                )}
              </div>
            </div>
          )}

          {section === "about" && (
            <div className="space-y-2.5 rounded-xl border border-border/50 bg-muted/20 p-4 text-xs sm:text-sm">
              <div className="flex justify-between">
                <span className="text-muted-foreground">Application</span>
                <span className="font-semibold">Visteon Connected Cockpit</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Version</span>
                <span className="font-semibold">1.0.0</span>
              </div>
              <div className="border-t border-border/50 pt-2.5 text-xs text-muted-foreground">
                Map rendering by MapLibre GL JS. Basemap tiles & style by VersaTiles / OpenStreetMap contributors.
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
