import {
  BrowserCommandArgsSchema,
  MAX_WS_MESSAGE_BYTES,
  PROTOCOL_VERSION,
  ServerMessageSchema,
  type BrowserCommandPayload,
  type SupportedCommand,
} from "@shared/protocol/v1";
import { useCockpitStore } from "@/store/cockpitStore";

const BASE_BACKOFF_MS = 1000;
const MAX_BACKOFF_MS = 15000;
const COMMAND_TIMEOUT_MS = 5000;

export function resolveCockpitWsUrl(backendUrl?: string): string {
  if (backendUrl) {
    const u = new URL(backendUrl, window.location.href);
    u.protocol = u.protocol === "https:" ? "wss:" : "ws:";
    u.pathname = "/ws/cockpit";
    u.search = "";
    u.hash = "";
    return u.toString();
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}/ws/cockpit`;
}

class CockpitWsClient {
  private socket: WebSocket | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private commandTimers = new Map<string, ReturnType<typeof setTimeout>>();
  private attempt = 0;
  private intentionalClose = false;
  private urlOverride: string | undefined;
  private reqCounter = 0;

  connect(backendUrl?: string) {
    this.urlOverride = backendUrl;
    this.intentionalClose = false;
    this.clearReconnectTimer();

    if (
      this.socket &&
      (this.socket.readyState === WebSocket.OPEN ||
        this.socket.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }

    const store = useCockpitStore.getState();
    store.setWsStatus(this.attempt > 0 ? "reconnecting" : "connecting", null);

    const url = resolveCockpitWsUrl(this.urlOverride);
    const ws = new WebSocket(url);
    this.socket = ws;

    ws.onopen = () => {
      if (this.socket !== ws) return;
      this.attempt = 0;
      useCockpitStore.getState().setWsStatus("connected", null);
    };

    ws.onmessage = (event) => {
      if (this.socket !== ws) return;
      if (typeof event.data !== "string") return;
      if (event.data.length > MAX_WS_MESSAGE_BYTES) {
        useCockpitStore
          .getState()
          .setWsStatus("connected", "Oversized server message ignored");
        return;
      }

      let parsedJson: unknown;
      try {
        parsedJson = JSON.parse(event.data);
      } catch {
        return;
      }

      const result = ServerMessageSchema.safeParse(parsedJson);
      if (!result.success) {
        return;
      }

      const msg = result.data;
      const store = useCockpitStore.getState();

      switch (msg.type) {
        case "snapshot":
          store.applySnapshot(msg.session_id, msg.rev, msg.payload);
          break;
        case "state_patch": {
          const outcome = store.applyPatch(msg.session_id, msg.rev, msg.payload);
          if (outcome === "needs_sync") {
            this.requestSync("revision_gap_or_missing_snapshot");
          }
          break;
        }
        case "heartbeat":
          store.recordHeartbeat(msg.session_id, msg.rev, msg.ts_ms);
          break;
        case "cmd_res": {
          const timer = this.commandTimers.get(msg.payload.req_id);
          if (timer) {
            clearTimeout(timer);
            this.commandTimers.delete(msg.payload.req_id);
          }
          store.resolveCommandResult(msg.session_id, msg.payload);
          break;
        }
        case "protocol_error":
          store.setWsStatus(
            msg.payload.fatal ? "disconnected" : "connected",
            `${msg.payload.code}: ${msg.payload.message}`,
          );
          break;
      }
    };

    ws.onclose = () => {
      if (this.socket !== ws) return;
      this.socket = null;
      this.clearAllCommandTimers();
      useCockpitStore.getState().clearPendingCommands();

      if (this.intentionalClose) {
        useCockpitStore.getState().setWsStatus("disconnected", null);
        return;
      }

      this.scheduleReconnect();
    };

    ws.onerror = () => {
      if (this.socket !== ws) return;
      useCockpitStore
        .getState()
        .setWsStatus("reconnecting", "WebSocket connection error");
    };
  }

  disconnect() {
    this.intentionalClose = true;
    this.clearReconnectTimer();
    this.clearAllCommandTimers();
    if (this.socket) {
      this.socket.close();
      this.socket = null;
    }
    useCockpitStore.getState().setWsStatus("disconnected", null);
  }

  requestSync(reason = "manual") {
    if (!this.socket || this.socket.readyState !== WebSocket.OPEN) return;
    const reqId = this.nextReqId();
    this.socket.send(
      JSON.stringify({
        v: PROTOCOL_VERSION,
        type: "request_sync",
        req_id: reqId,
        ts_ms: Date.now(),
        payload: { reason },
      }),
    );
  }

  sendPing() {
    if (!this.socket || this.socket.readyState !== WebSocket.OPEN) return;
    const reqId = this.nextReqId();
    this.socket.send(
      JSON.stringify({
        v: PROTOCOL_VERSION,
        type: "ping",
        req_id: reqId,
        ts_ms: Date.now(),
        payload: {},
      }),
    );
  }

  sendCommand(
    payload: BrowserCommandPayload,
  ): { ok: true; reqId: string } | { ok: false; reason: string } {
    const parsed = BrowserCommandArgsSchema.safeParse(payload);
    if (!parsed.success) {
      return { ok: false, reason: "Invalid command arguments" };
    }

    const store = useCockpitStore.getState();
    const caps = store.domain?.capabilities;
    if (
      caps &&
      !caps.supported_commands.includes(parsed.data.cmd as SupportedCommand)
    ) {
      return { ok: false, reason: `Unsupported command: ${parsed.data.cmd}` };
    }

    if (!this.socket || this.socket.readyState !== WebSocket.OPEN) {
      return { ok: false, reason: "Backend WebSocket is not connected" };
    }

    const reqId = this.nextReqId();
    store.registerPendingCommand(reqId, parsed.data.cmd);

    const timer = setTimeout(() => {
      this.commandTimers.delete(reqId);
      useCockpitStore.getState().timeoutCommand(reqId);
    }, COMMAND_TIMEOUT_MS);
    this.commandTimers.set(reqId, timer);

    this.socket.send(
      JSON.stringify({
        v: PROTOCOL_VERSION,
        type: "cmd",
        req_id: reqId,
        ts_ms: Date.now(),
        payload: parsed.data,
      }),
    );

    return { ok: true, reqId };
  }

  private nextReqId(): string {
    this.reqCounter += 1;
    return `req-${Date.now()}-${this.reqCounter}`;
  }

  private scheduleReconnect() {
    this.clearReconnectTimer();
    this.attempt += 1;
    const exp = Math.min(MAX_BACKOFF_MS, BASE_BACKOFF_MS * 2 ** (this.attempt - 1));
    const jitter = exp * 0.2 * (Math.random() * 2 - 1);
    const delay = Math.max(500, Math.round(exp + jitter));

    useCockpitStore.getState().setWsStatus("reconnecting", null);
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.connect(this.urlOverride);
    }, delay);
  }

  private clearReconnectTimer() {
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  private clearAllCommandTimers() {
    for (const timer of this.commandTimers.values()) {
      clearTimeout(timer);
    }
    this.commandTimers.clear();
  }
}

export const cockpitWsClient = new CockpitWsClient();
