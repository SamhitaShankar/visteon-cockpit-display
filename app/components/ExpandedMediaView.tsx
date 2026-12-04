import {
  IconArrowLeft,
  IconMinus,
  IconMusic,
  IconPlayerPauseFilled,
  IconPlayerPlayFilled,
  IconPlayerSkipBackFilled,
  IconPlayerSkipForwardFilled,
  IconPlus,
  IconVolume,
} from "@tabler/icons-react";
import {
  useConnection,
  useSetExpandedPanel,
  useVehicle,
  useWsState,
} from "@/store/cockpitStore";
import {
  formatDurationMs,
  useMediaPlayerController,
} from "@/hooks/useMediaPlayerController";

export function ExpandedMediaView() {
  const setExpandedPanel = useSetExpandedPanel();
  const ws = useWsState();
  const connection = useConnection();
  const vehicle = useVehicle();
  const ctrl = useMediaPlayerController();

  const hasAndroid =
    ws.status === "connected" &&
    Boolean(connection?.pi_connected) &&
    Boolean(connection?.android_connected);

  const speed =
    hasAndroid && vehicle?.speed_kmh !== null && vehicle?.speed_kmh !== undefined
      ? Math.round(vehicle.speed_kmh)
      : null;
  const speedLimit =
    hasAndroid && vehicle?.speed_limit_valid && vehicle.speed_limit_kmh !== null
      ? Math.round(vehicle.speed_limit_kmh)
      : null;

  return (
    <section
      data-testid="expanded-media-view"
      className="cockpit-panel flex min-h-0 flex-1 flex-col justify-between gap-4 overflow-hidden rounded-2xl p-4 sm:p-6"
    >
      {/* Header with Back and compact driving HUD */}
      <div className="flex shrink-0 items-center justify-between gap-3">
        <button
          type="button"
          onClick={() => setExpandedPanel("none")}
          data-testid="close-expanded-media-btn"
          className="flex h-9 items-center gap-1.5 rounded-lg border border-primary/40 bg-primary/10 px-3 text-xs font-medium text-primary transition hover:bg-primary/20 sm:text-sm"
        >
          <IconArrowLeft size={16} />
          <span>Back to Dashboard</span>
        </button>

        <div className="flex items-center gap-3 rounded-xl border border-border/70 bg-muted/30 px-3 py-1.5">
          <div className="flex items-baseline gap-1">
            <span className="text-lg font-bold tabular-nums">{speed ?? "—"}</span>
            <span className="text-[11px] text-muted-foreground">km/h</span>
          </div>
          <div className="grid h-7 w-7 place-items-center rounded-full border-2 border-red-600 bg-white text-xs font-bold text-slate-900">
            {speedLimit ?? "—"}
          </div>
        </div>
      </div>

      {/* Main artwork & track details */}
      <div className="flex min-h-0 flex-1 flex-col items-center justify-center gap-5 sm:flex-row sm:gap-8">
        <div className="grid aspect-square h-[clamp(7rem,26dvh,14rem)] shrink-0 place-items-center overflow-hidden rounded-2xl border border-primary/35 bg-muted/60 shadow-[0_0_24px_hsl(192_100%_50%/0.12)]">
          {ctrl.artworkSrc ? (
            <img
              src={ctrl.artworkSrc}
              alt="Album artwork"
              className="h-full w-full object-cover"
              onError={() => ctrl.setArtworkFailed(true)}
            />
          ) : (
            <IconMusic size={54} className="text-primary/70" />
          )}
        </div>

        <div className="flex min-w-0 max-w-xl flex-1 flex-col justify-center gap-4 text-center sm:text-left">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-[0.2em] text-primary">
              {ctrl.hasMedia
                ? (ctrl.media?.source_app ?? "Android Media")
                : "Media"}
            </div>
            <h2 className="mt-1 truncate text-xl font-bold sm:text-3xl">
              {!ctrl.hasAndroid
                ? "Phone disconnected"
                : !ctrl.hasPermission
                  ? "Media access unavailable"
                  : ctrl.hasMedia
                    ? (ctrl.media?.title ?? "Untitled track")
                    : "No media playing"}
            </h2>
            <p className="mt-0.5 truncate text-sm text-muted-foreground sm:text-base">
              {ctrl.hasMedia ? (ctrl.media?.artist ?? "Unknown artist") : "—"}
              {ctrl.hasMedia && ctrl.media?.album ? ` · ${ctrl.media.album}` : ""}
            </p>
          </div>

          {/* Full seek bar */}
          <div className="space-y-1">
            <input
              type="range"
              min={0}
              max={Math.max(1, ctrl.durationMs)}
              value={Math.min(ctrl.displayPosMs, Math.max(1, ctrl.durationMs))}
              disabled={!ctrl.canSeek}
              onChange={(e) => ctrl.setSeekPreviewMs(Number(e.target.value))}
              onMouseUp={(e) =>
                ctrl.commitSeek(Number((e.target as HTMLInputElement).value))
              }
              onTouchEnd={(e) =>
                ctrl.commitSeek(Number((e.target as HTMLInputElement).value))
              }
              aria-label="Seek track"
              className="cockpit-slider w-full"
            />
            <div className="flex justify-between text-xs tabular-nums text-muted-foreground">
              <span>{formatDurationMs(ctrl.displayPosMs)}</span>
              <span>{formatDurationMs(ctrl.durationMs)}</span>
            </div>
          </div>

          {/* Transport + Volume */}
          <div className="flex flex-wrap items-center justify-center gap-4 sm:justify-between">
            <div className="flex items-center gap-4">
              <button
                type="button"
                onClick={ctrl.prevTrack}
                disabled={!ctrl.canPrev}
                aria-label="Previous track"
                className="grid h-11 w-11 place-items-center rounded-xl border border-border bg-muted/40 text-foreground transition hover:border-primary/50 hover:text-primary disabled:opacity-35"
              >
                <IconPlayerSkipBackFilled size={22} />
              </button>
              <button
                type="button"
                onClick={ctrl.togglePlayPause}
                disabled={!ctrl.canPlayPause}
                aria-label={ctrl.isPlaying ? "Pause" : "Play"}
                className="grid h-14 w-14 place-items-center rounded-full border-2 border-primary bg-primary/15 text-primary shadow-[0_0_16px_hsl(192_100%_50%/0.3)] transition hover:bg-primary/25 disabled:opacity-35"
              >
                {ctrl.isPlaying ? (
                  <IconPlayerPauseFilled size={26} />
                ) : (
                  <IconPlayerPlayFilled size={26} />
                )}
              </button>
              <button
                type="button"
                onClick={ctrl.nextTrack}
                disabled={!ctrl.canNext}
                aria-label="Next track"
                className="grid h-11 w-11 place-items-center rounded-xl border border-border bg-muted/40 text-foreground transition hover:border-primary/50 hover:text-primary disabled:opacity-35"
              >
                <IconPlayerSkipForwardFilled size={22} />
              </button>
            </div>

            <div className="flex items-center gap-2">
              <IconVolume size={18} className="text-muted-foreground" />
              <button
                type="button"
                onClick={ctrl.volumeDown}
                disabled={!ctrl.canVolume}
                aria-label="Volume down"
                className="grid h-9 w-9 place-items-center rounded-lg border border-border bg-muted/40 hover:bg-muted disabled:opacity-35"
              >
                <IconMinus size={16} />
              </button>
              <input
                type="range"
                min={0}
                max={100}
                value={ctrl.displayVolumePct ?? 0}
                disabled={!ctrl.canVolume}
                onChange={(e) => ctrl.previewVolume(Number(e.target.value))}
                onMouseUp={(e) =>
                  ctrl.commitVolume(Number((e.target as HTMLInputElement).value))
                }
                onTouchEnd={(e) =>
                  ctrl.commitVolume(Number((e.target as HTMLInputElement).value))
                }
                aria-label="Volume"
                className="cockpit-slider w-28"
              />
              <button
                type="button"
                onClick={ctrl.volumeUp}
                disabled={!ctrl.canVolume}
                aria-label="Volume up"
                className="grid h-9 w-9 place-items-center rounded-lg border border-border bg-muted/40 hover:bg-muted disabled:opacity-35"
              >
                <IconPlus size={16} />
              </button>
              <span className="w-10 text-right text-sm font-semibold tabular-nums">
                {ctrl.displayVolumePct !== null ? `${ctrl.displayVolumePct}%` : "—"}
              </span>
            </div>
          </div>
        </div>
      </div>

      <div className="text-center text-xs text-muted-foreground">
        Audio plays on your connected phone.
      </div>
    </section>
  );
}
