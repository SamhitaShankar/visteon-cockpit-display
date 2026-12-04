import { describe, expect, it, beforeEach } from "vitest";
import {
  BrowserMessageSchema,
  CockpitSnapshotSchema,
  ServerMessageSchema,
} from "@shared/protocol/v1";
import snapshotFixture from "@shared/protocol/fixtures/snapshot_v1.json";
import patchFixture from "@shared/protocol/fixtures/state_patch_v1.json";
import cmdFixture from "@shared/protocol/fixtures/cmd_and_res_v1.json";
import { useCockpitStore } from "@/store/cockpitStore";

describe("Protocol v1 contract fixtures", () => {
  it("validates snapshot_v1.json", () => {
    const res = ServerMessageSchema.safeParse(snapshotFixture);
    expect(res.success).toBe(true);
  });

  it("validates state_patch_v1.json", () => {
    const res = ServerMessageSchema.safeParse(patchFixture);
    expect(res.success).toBe(true);
  });

  it("validates cmd_and_res_v1.json", () => {
    expect(BrowserMessageSchema.safeParse(cmdFixture.cmd).success).toBe(true);
    expect(ServerMessageSchema.safeParse(cmdFixture.cmd_res).success).toBe(true);
  });
});

describe("useCockpitStore synchronization", () => {
  beforeEach(() => {
    useCockpitStore.getState().resetDomain();
  });

  it("applies snapshot and sequential state_patch, ignores stale, detects gap", () => {
    const store = useCockpitStore.getState();
    const snap = CockpitSnapshotSchema.parse(snapshotFixture.payload);

    // Patch before snapshot should request sync
    expect(
      store.applyPatch("sess-001", 2, { vehicle: snap.vehicle }),
    ).toBe("needs_sync");

    store.applySnapshot("sess-001", 1, snap);
    expect(useCockpitStore.getState().domain?.vehicle.speed_kmh).toBe(64.5);

    // Sequential rev 2
    expect(
      useCockpitStore
        .getState()
        .applyPatch("sess-001", 2, { vehicle: { ...snap.vehicle, speed_kmh: 72 } }),
    ).toBe("applied");
    expect(useCockpitStore.getState().domain?.vehicle.speed_kmh).toBe(72);

    // Stale rev 2
    expect(
      useCockpitStore
        .getState()
        .applyPatch("sess-001", 2, { vehicle: { ...snap.vehicle, speed_kmh: 10 } }),
    ).toBe("ignored_stale");
    expect(useCockpitStore.getState().domain?.vehicle.speed_kmh).toBe(72);

    // Revision gap rev 4
    expect(
      useCockpitStore
        .getState()
        .applyPatch("sess-001", 4, { vehicle: { ...snap.vehicle, speed_kmh: 80 } }),
    ).toBe("needs_sync");

    // Session mismatch
    expect(
      useCockpitStore
        .getState()
        .applyPatch("sess-other", 3, { vehicle: { ...snap.vehicle, speed_kmh: 80 } }),
    ).toBe("needs_sync");
  });

  it("correlates pending commands and supports local notification dismissal", () => {
    const store = useCockpitStore.getState();
    const snap = CockpitSnapshotSchema.parse(snapshotFixture.payload);
    store.applySnapshot("sess-001", 1, snap);

    store.registerPendingCommand("req-1", "MEDIA_PLAY");
    expect(useCockpitStore.getState().pendingCommands["req-1"]?.status).toBe("pending");

    store.resolveCommandResult("sess-001", {
      req_id: "req-1",
      cmd: "MEDIA_PLAY",
      status: "confirmed",
      ok: true,
      code: null,
      message: "OK",
      data: null,
    });
    expect(useCockpitStore.getState().pendingCommands["req-1"]?.status).toBe("confirmed");

    store.dismissNotificationLocally("notif-1");
    expect(useCockpitStore.getState().dismissedNotificationIds).toContain("notif-1");
  });
});
