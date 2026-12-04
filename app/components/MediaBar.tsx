import {
  IconArrowsMaximize,
  IconMinus,
  IconMusic,
  IconPlayerPauseFilled,
  IconPlayerPlayFilled,
  IconPlayerSkipBackFilled,
  IconPlayerSkipForwardFilled,
  IconPlus,
} from "@tabler/icons-react";
import { useSetExpandedPanel } from "@/store/cockpitStore";
import {
  formatDurationMs,
  useMediaPlayerController,
} from "@/hooks/useMediaPlayerController";

export function MediaBar() {
  const setExpandedPanel = useSetExpandedPanel();
  const ctrl = useMediaPlayerController();

  const titleText = !ctrl.hasAndroid
    ? "Phone disconnected"
    : !ctrl.hasPermission
      ? "Media access unavailable"
      : ctrl.hasMedia
        ? (ctrl.media?.title ?? "Untitled track")
        : "No media playing";

  const artistText = !ctrl.hasAndroid
    ? "Connect phone for media"
    : !ctrl.hasPermission
      ? "Allow media access on phone"
      : ctrl.hasMedia
        ? [ctrl.media?.artist, ctrl.media?.source_app].filter(Boolean).join(" · ") || "—"
        : "Start playback on phone";

  return (
    <section
      data-testid="media-bar"
      className="cockpit-panel flex h-[clamp(3.6rem,9.5dvh,4.75rem)] shrink-0 items-center gap-2.5 rounded-2xl px-2.5 sm:gap-4 sm:px-4"
    >
      {/* Artwork + Track Info (tap to expand) */}
      <button
        type="button"
        onClick={() => setExpandedPanel("media")}
        data-testid="expand-media-trigger"
        className="flex min-w-0 flex-[1.2] items-center gap-2.5 text-left transition hover:opacity-90 sm:gap-3"
      >
        <div className="grid size-10 shrink-0 place-items-center overflow-hidden rounded-lg border border-primary/25 bg-muted/70 sm:size-12">
          {ctrl.artworkSrc ? (
            <img
              src={ctrl.artworkSrc}
              alt="Album artwork"
              className="h-full w-full object-cover"
              onError={() => ctrl.setArtworkFailed(true)}
            />
          ) : (
            <IconMusic size={20} className="text-primary/80" />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <div className="truncate text-xs font-semibold sm:text-sm">
            {titleText}
          </div>
          <div className="truncate text-[11px] text-muted-foreground sm:text-xs">
            {ctrl.latestCommandFeedback?.kind === "error" ? (
              <span className="text-amber-400">{ctrl.latestCommandFeedback.text}</span>
            ) : (
              artistText
            )}
          </div>
        </div>
      </button>

      {/* Transport Controls */}
      <div className="flex shrink-0 items-center gap-2 sm:gap-3.5">
        <button
          type="button"
          onClick={ctrl.prevTrack}
          disabled={!ctrl.canPrev}
          aria-label="Previous track"
          data-testid="media-prev-btn"
          className="grid h-8 w-8 place-items-center rounded-lg text-foreground/90 transition hover:text-primary disabled:opacity-35 sm:h-9 sm:w-9"
        >
          <IconPlayerSkipBackFilled size={18} />
        </button>

        <button
          type="button"
          onClick={ctrl.togglePlayPause}
          disabled={!ctrl.canPlayPause}
          aria-label={ctrl.isPlaying ? "Pause" : "Play"}
          data-testid="media-play-pause-btn"
          className="grid size-9 place-items-center rounded-full border border-primary bg-primary/15 text-primary shadow-[0_0_12px_hsl(192_100%_50%/0.25)] transition hover:bg-primary/25 disabled:opacity-35 sm:size-11"
        >
          {ctrl.isPlaying ? (
            <IconPlayerPauseFilled size={19} />
          ) : (
            <IconPlayerPlayFilled size={19} />
          )}
        </button>

        <button
          type="button"
          onClick={ctrl.nextTrack}
          disabled={!ctrl.canNext}
          aria-label="Next track"
          data-testid="media-next-btn"
          className="grid h-8 w-8 place-items-center rounded-lg text-foreground/90 transition hover:text-primary disabled:opacity-35 sm:h-9 sm:w-9"
        >
          <IconPlayerSkipForwardFilled size={18} />
        </button>
      </div>

      {/* Progress / Seek Bar */}
      <div className="hidden min-w-0 flex-[1.4] items-center gap-2 md:flex">
        <span className="w-9 shrink-0 text-right text-[11px] tabular-nums text-muted-foreground">
          {formatDurationMs(ctrl.displayPosMs)}
        </span>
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
          aria-label="Playback position"
          data-testid="media-seek-slider"
          className="cockpit-slider w-full"
        />
        <span className="w-9 shrink-0 text-[11px] tabular-nums text-muted-foreground">
          {formatDurationMs(ctrl.durationMs)}
        </span>
      </div>

      {/* Volume Controls */}
      <div className="flex shrink-0 items-center gap-1 sm:gap-2">
        <button
          type="button"
          onClick={ctrl.volumeDown}
          disabled={!ctrl.canVolume}
          aria-label="Decrease volume"
          data-testid="media-vol-down-btn"
          className="grid h-7 w-7 place-items-center rounded text-muted-foreground transition hover:bg-muted hover:text-foreground disabled:opacity-35"
        >
          <IconMinus size={15} />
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
          data-testid="media-volume-slider"
          className="cockpit-slider hidden w-16 sm:block lg:w-24"
        />
        <button
          type="button"
          onClick={ctrl.volumeUp}
          disabled={!ctrl.canVolume}
          aria-label="Increase volume"
          data-testid="media-vol-up-btn"
          className="grid h-7 w-7 place-items-center rounded text-muted-foreground transition hover:bg-muted hover:text-foreground disabled:opacity-35"
        >
          <IconPlus size={15} />
        </button>
        <span
          data-testid="media-volume-pct"
          className="w-8 text-right text-xs font-medium tabular-nums sm:w-9"
        >
          {ctrl.displayVolumePct !== null ? `${ctrl.displayVolumePct}%` : "—"}
        </span>

        <button
          type="button"
          onClick={() => setExpandedPanel("media")}
          data-testid="expand-media-btn"
          aria-label="Expand media player"
          title="Expand media player"
          className="ml-0.5 grid h-8 w-8 place-items-center rounded-lg text-muted-foreground transition hover:bg-muted hover:text-primary"
        >
          <IconArrowsMaximize size={16} />
        </button>
      </div>
    </section>
  );
}
