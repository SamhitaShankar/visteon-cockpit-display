import { useEffect } from "react";
import {
  useActiveView,
  useExpandedPanel,
  usePreferences,
} from "@/store/cockpitStore";
import { demoProvider, isDemoModeEnabled } from "@/demo/demoProvider";
import { cockpitWsClient } from "@/ws/cockpitWsClient";
import { TopStatusBar } from "@/components/TopStatusBar";
import { ContextualPopupBar } from "@/components/ContextualPopupBar";
import { SpeedometerPanel } from "@/components/SpeedometerPanel";
import { VehicleDiagnosticsRow } from "@/components/VehicleDiagnosticsRow";
import { NavigationMapPanel } from "@/components/NavigationMapPanel";
import { MediaBar } from "@/components/MediaBar";
import { ExpandedMediaView } from "@/components/ExpandedMediaView";
import { NotificationsView } from "@/components/NotificationsView";
import { VehicleAlertsView } from "@/components/VehicleAlertsView";
import { SettingsView } from "@/components/SettingsView";

export function App() {
  const activeView = useActiveView();
  const expandedPanel = useExpandedPanel();
  const theme = usePreferences().theme;

  // Connect single authoritative data source (demo provider or Pi WebSocket)
  useEffect(() => {
    const demo = isDemoModeEnabled();
    if (demo) {
      demoProvider.start();
    } else {
      cockpitWsClient.connect(import.meta.env.VITE_BACKEND_URL);
    }

    return () => {
      if (demo) {
        demoProvider.stop();
      } else {
        cockpitWsClient.disconnect();
      }
    };
  }, []);

  // Sync theme preference (dark / light / auto)
  useEffect(() => {
    const root = document.documentElement;
    const apply = (isDark: boolean) => {
      root.classList.toggle("dark", isDark);
      root.classList.toggle("light", !isDark);
    };

    if (theme === "dark") {
      apply(true);
      return;
    }
    if (theme === "light") {
      apply(false);
      return;
    }

    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    apply(mq.matches);
    const onChange = (e: MediaQueryListEvent) => apply(e.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, [theme]);

  return (
    <div
      data-testid="cockpit-shell"
      className="cockpit-shell flex flex-col bg-background text-foreground"
    >
      <TopStatusBar />

      <main className="mx-auto flex min-h-0 w-full max-w-[1920px] flex-1 flex-col gap-2 px-2.5 py-2 sm:gap-2.5 sm:px-4 sm:py-2.5 lg:gap-3 lg:px-6 lg:py-3">
        <ContextualPopupBar />

        {activeView === "dashboard" ? (
          expandedPanel === "media" ? (
            <ExpandedMediaView />
          ) : (
            <>
              {/* Main two-column instrument + map area (43% / 57%) */}
              <div className="grid min-h-0 flex-1 grid-cols-[43fr_57fr] gap-2 sm:gap-3">
                <div className="flex min-h-0 min-w-0 flex-col gap-2 sm:gap-3">
                  <SpeedometerPanel />
                  <VehicleDiagnosticsRow />
                </div>

                <div className="flex min-h-0 min-w-0 flex-col">
                  <NavigationMapPanel />
                </div>
              </div>

              <MediaBar />
            </>
          )
        ) : activeView === "notifications" ? (
          <NotificationsView />
        ) : activeView === "alerts" ? (
          <VehicleAlertsView />
        ) : (
          <SettingsView />
        )}
      </main>
    </div>
  );
}

export default App;
