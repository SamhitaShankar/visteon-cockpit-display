import { useEffect, useMemo, useRef, useState } from "react";
import {
  useCapabilities,
  useConnection,
  useMedia,
  usePendingCommands,
  useWsState,
} from "@/store/cockpitStore";
import { sendCockpitCommand } from "@/lib/cockpitCommands";
import type { SupportedCommand } from "@shared/protocol/v1";

export function formatDurationMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || ms < 0) return "0:00";
  const totalSec = Math.floor(ms / 1000);
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  return `${mins}:${secs.toString().padStart(2, "0")}`;
}

export function useMediaPlayerController() {
  const ws = useWsState();
  const connection = useConnection();
  const media = useMedia();
  const capabilities = useCapabilities();
  const pendingCommands = usePendingCommands();

  const piOnline = ws.status === "connected" && Boolean(connection?.pi_connected);
  const hasAndroid = piOnline && Boolean(connection?.android_connected);
  const hasPermission = Boolean(media?.permission_granted);
  const hasMedia = hasAndroid && media !== null && media.playback_state !== "none";
  const isPlaying = hasMedia && media.playback_state === "playing";

  const [nowMs, setNowMs] = useState(() => Date.now());
  const [seekPreviewMs, setSeekPreviewMs] = useState<number | null>(null);
  const [volumePreviewPct, setVolumePreviewPct] = useState<number | null>(null);
  const [artworkFailed, setArtworkFailed] = useState(false);
  const lastVolSendRef = useRef<number>(0);

  useEffect(() => {
    setArtworkFailed(false);
  }, [media?.artwork_id, media?.artwork_url]);

  // Interpolate playback progress only while playing
  useEffect(() => {
    if (!isPlaying) return;
    setNowMs(Date.now());
    const timer = setInterval(() => setNowMs(Date.now()), 500);
    return () => clearInterval(timer);
  }, [isPlaying, media?.position_ms, media?.receipt_ts_ms]);

  const durationMs = media?.duration_ms ?? 0;

  const interpolatedPosMs = useMemo(() => {
    if (!hasMedia || media?.position_ms === null || media?.position_ms === undefined) {
      return 0;
    }
    if (!isPlaying || !media.receipt_ts_ms) {
      return Math.min(durationMs || media.position_ms, media.position_ms);
    }
    const rate = media.playback_speed ?? 1;
    const elapsed = Math.max(0, nowMs - media.receipt_ts_ms);
    const est = media.position_ms + Math.round(elapsed * rate);
    return durationMs > 0 ? Math.min(durationMs, est) : est;
  }, [
    hasMedia,
    isPlaying,
    media?.position_ms,
    media?.receipt_ts_ms,
    media?.playback_speed,
    durationMs,
    nowMs,
  ]);

  const displayPosMs = seekPreviewMs ?? interpolatedPosMs;
  const displayVolumePct =
    volumePreviewPct ??
    (hasAndroid && media?.volume_pct !== null && media?.volume_pct !== undefined
      ? Math.round(media.volume_pct)
      : null);

  const supportsCmd = (cmd: SupportedCommand) => {
    if (!hasAndroid) return false;
    if (!capabilities) return true;
    return capabilities.supported_commands.includes(cmd);
  };

  const canPlayPause =
    hasMedia &&
    hasPermission &&
    (isPlaying ? supportsCmd("MEDIA_PAUSE") : supportsCmd("MEDIA_PLAY"));
  const canPrev = hasMedia && hasPermission && supportsCmd("MEDIA_PREV");
  const canNext = hasMedia && hasPermission && supportsCmd("MEDIA_NEXT");
  const canSeek =
    hasMedia && hasPermission && durationMs > 0 && supportsCmd("MEDIA_SEEK");
  const canVolume =
    hasAndroid &&
    (supportsCmd("MEDIA_SET_VOLUME") ||
      supportsCmd("MEDIA_VOLUME_UP") ||
      supportsCmd("MEDIA_VOLUME_DOWN"));

  const artworkSrc = useMemo(() => {
    if (!hasMedia || artworkFailed) return null;
    if (media?.artwork_url) return media.artwork_url;
    if (media?.artwork_id) return `/api/artwork/${encodeURIComponent(media.artwork_id)}`;
    return null;
  }, [hasMedia, artworkFailed, media?.artwork_url, media?.artwork_id]);

  // Latest media command status for non-intrusive feedback
  const latestCommandFeedback = useMemo(() => {
    const entries = Object.values(pendingCommands)
      .filter((c) => c.cmd.startsWith("MEDIA_"))
      .sort((a, b) => b.sent_at_ms - a.sent_at_ms);
    const latest = entries[0];
    if (!latest) return null;
    if (latest.status === "pending") return { kind: "pending" as const, text: "Updating..." };
    if (
      latest.status === "rejected" ||
      latest.status === "unsupported" ||
      latest.status === "timed_out"
    ) {
      return {
        kind: "error" as const,
        text: "Unable to complete action",
      };
    }
    return null;
  }, [pendingCommands]);

  const commitSeek = (posMs: number) => {
    setSeekPreviewMs(null);
    if (!canSeek) return;
    sendCockpitCommand({ cmd: "MEDIA_SEEK", args: { pos_ms: Math.round(posMs) } });
  };

  const previewVolume = (pct: number) => {
    setVolumePreviewPct(pct);
    const now = Date.now();
    if (now - lastVolSendRef.current >= 180 && supportsCmd("MEDIA_SET_VOLUME")) {
      lastVolSendRef.current = now;
      sendCockpitCommand({ cmd: "MEDIA_SET_VOLUME", args: { volume_pct: pct } });
    }
  };

  const commitVolume = (pct: number) => {
    setVolumePreviewPct(null);
    if (!supportsCmd("MEDIA_SET_VOLUME")) return;
    lastVolSendRef.current = Date.now();
    sendCockpitCommand({ cmd: "MEDIA_SET_VOLUME", args: { volume_pct: pct } });
  };

  return {
    hasAndroid,
    hasPermission,
    hasMedia,
    isPlaying,
    media,
    durationMs,
    displayPosMs,
    displayVolumePct,
    canPlayPause,
    canPrev,
    canNext,
    canSeek,
    canVolume,
    artworkSrc,
    setArtworkFailed,
    latestCommandFeedback,
    setSeekPreviewMs,
    commitSeek,
    previewVolume,
    commitVolume,
    togglePlayPause: () => {
      if (!canPlayPause) return;
      sendCockpitCommand({
        cmd: isPlaying ? "MEDIA_PAUSE" : "MEDIA_PLAY",
        args: {},
      });
    },
    prevTrack: () => {
      if (!canPrev) return;
      sendCockpitCommand({ cmd: "MEDIA_PREV", args: {} });
    },
    nextTrack: () => {
      if (!canNext) return;
      sendCockpitCommand({ cmd: "MEDIA_NEXT", args: {} });
    },
    volumeDown: () => {
      if (!supportsCmd("MEDIA_VOLUME_DOWN")) return;
      sendCockpitCommand({ cmd: "MEDIA_VOLUME_DOWN", args: {} });
    },
    volumeUp: () => {
      if (!supportsCmd("MEDIA_VOLUME_UP")) return;
      sendCockpitCommand({ cmd: "MEDIA_VOLUME_UP", args: {} });
    },
  };
}
