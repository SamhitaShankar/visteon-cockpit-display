import type { BrowserCommandPayload } from "@shared/protocol/v1";
import { demoProvider, isDemoModeEnabled } from "@/demo/demoProvider";
import { cockpitWsClient } from "@/ws/cockpitWsClient";

export function sendCockpitCommand(payload: BrowserCommandPayload) {
  if (isDemoModeEnabled()) {
    return demoProvider.sendCommand(payload);
  }
  return cockpitWsClient.sendCommand(payload);
}
