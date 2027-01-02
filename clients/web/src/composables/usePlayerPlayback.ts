import type Hls from "hls.js";
import { computed, nextTick, onMounted, onUnmounted, type Ref, ref, shallowRef } from "vue";
import { useI18n } from "vue-i18n";
import type { PlaybackInfoResponse } from "@/api/client";
import { type MediaFile, media, mediaSessionUrl } from "@/api/client";
import { fileResumePosition } from "@/services/cardState";
import { attachNative, desktop } from "@/services/desktop";
import { buildPlaybackProfile } from "@/services/deviceProfile";
import type { BufferedVideo } from "@/services/playbackBuffer";
import {
    createPlaybackOperations,
    defaultAudioStreamIndex,
    type StreamSource,
    startPlaybackJob as startPlaybackJobService,
    type TranscodingJob,
    waitForHlsReady as waitForHlsReadyService,
} from "@/services/playerPlayback";
import {
    type AudioTrackOption,
    formatTime,
    getSubtitleTrackLabel,
    type PlaybackMethod,
    type ResolutionOption,
    reducedVideoSize,
    resolutionLabel,
    type SubtitleTrackOption,
} from "@/services/playerUi";
import { adjustWebVttForOffset, isTextSubtitleCodec } from "@/services/subtitles";
import { playbackSource, usePlaybackSession } from "./usePlaybackSession";

export interface PlaybackRestoreState {
    positionSeconds: number;
    playing: boolean;
    volume?: number;
    muted?: boolean;
    videoStreamIndex?: number;
    audioStreamIndex?: number;
    subtitleStreamIndex?: number;
    resolution?: ResolutionOption;
}

export interface PlayerProps {
    prepared?: BufferedVideo;
    mediaFile: MediaFile;
    restoreState?: PlaybackRestoreState;
    itemId?: number;
    initialPositionSeconds?: number;
    continuationFromItemId?: number;
    initialVideoStreamIndex?: number;
    initialAudioStreamIndex?: number;
    initialSubtitleStreamIndex?: number;
}

/** Owns the playback session, stream transitions, HLS instance and subtitle resources. */
export function usePlayerPlayback(
    props: PlayerProps,
    videoElement: Ref<HTMLVideoElement | null>,
    volume: Ref<number>,
    isMuted: Ref<boolean>,
    onControls: () => void,
    lifecycle: { onSuspend: () => void; onRestore: (state: PlaybackRestoreState) => void },
) {
    const { t, locale } = useI18n();

    const hlsInstance = shallowRef<Hls | null>(null);

    const currentJobId = ref<string | null>(null);

    const lease = usePlaybackSession();
    const { id: playbackSessionId, access: mediaAccess } = lease;
    const skipInfo = shallowRef<PlaybackInfoResponse>();

    const canRetry = ref(true);

    let mediaSourceRevision = 0;
    let initialTracksResolved = false;
    const initialAudioStreamIndex = props.restoreState?.audioStreamIndex ?? props.initialAudioStreamIndex;
    const initialSubtitleStreamIndex = props.restoreState?.subtitleStreamIndex ?? props.initialSubtitleStreamIndex;
    const initialVideoStreamIndex = props.restoreState?.videoStreamIndex ?? props.initialVideoStreamIndex;
    let audioSelectionExplicit = initialAudioStreamIndex !== undefined;
    let subtitleSelectionExplicit = initialSubtitleStreamIndex !== undefined;
    const selectedVideoTrack = computed(
        () =>
            props.mediaFile.video_tracks?.find((track) => track.stream_index === initialVideoStreamIndex) ||
            props.mediaFile.video_tracks?.find((track) => track.is_default) ||
            props.mediaFile.video_tracks?.[0],
    );

    const playbackProfile = computed(() => buildPlaybackProfile(selectedVideoTrack.value, props.mediaFile.bitrate));
    const playbackAbort = new AbortController();

    const playbackOperations = createPlaybackOperations(playbackAbort.signal);

    const transitionPosition = ref<number | null>(null);

    let subtitleRequest = 0;

    let subtitleAbort: AbortController | undefined;

    let appliedBurnedSubtitle: number | undefined;

    let retryTimer: ReturnType<typeof setTimeout> | undefined;

    let reconnectId = 0;
    let reconnecting = false;
    let stableAfter = 0;

    function cancelReconnect() {
        clearTimeout(retryTimer);
        reconnecting = false;
        reconnectId++;
    }

    let waitingForData = false;
    let heartbeatQueued = false;
    let heartbeatInFlight: Promise<void> | null = null;
    let endedRevision: number | null = null;

    const requestedPlaying = ref(props.restoreState?.playing ?? true);

    let resumeDirectPlayback = false;

    function absolutePosition(): number {
        return transitionPosition.value ?? displayCurrentTime.value;
    }

    async function transitionPlayback(
        position: number,
        message: string,
        operation: (signal: AbortSignal) => Promise<void>,
        errorKey = "player.start_failed",
    ) {
        if (playbackAbort.signal.aborted) return;
        waitingForData = false;
        transitionPosition.value = position;
        isLoading.value = true;
        isInitializing.value = true;
        loadingMessage.value = message;
        errorMessage.value = "";
        cancelReconnect();
        try {
            await playbackOperations.run(async (signal) => {
                try {
                    await operation(signal);
                    signal.throwIfAborted();
                    transitionPosition.value = null;
                } catch (error) {
                    if (!signal.aborted) {
                        cleanup();
                        currentTime.value = position;
                        transitionPosition.value = null;
                        errorMessage.value = t(errorKey, {
                            error: error instanceof Error ? error.message : t("common.unknown"),
                        });
                    }
                } finally {
                    if (!signal.aborted) {
                        isInitializing.value = false;
                        onControls();
                    }
                }
            });
        } catch (error) {
            if (!(error && typeof error === "object" && "name" in error && error.name === "AbortError")) throw error;
        }
    }

    const heartbeatTimer = ref<ReturnType<typeof setInterval> | null>(null);

    const isEndingPlaybackSession = ref(false);

    const jobStartOffset = ref<number>(0);

    const pendingInitialSeek = ref<number | null>(null);

    const videoSrc = ref("");
    let native: ReturnType<typeof attachNative> | undefined;
    let nativeGamma = 1;
    function setNativeGamma(value: number) {
        nativeGamma = value;
        void native?.control("gamma", value);
    }
    function detachNative() {
        native?.dispose();
        native = undefined;
    }

    const isPlaying = ref(false);

    const currentTime = ref(0);

    const duration = ref(0);

    const bufferedRanges = ref<{ start: number; end: number }[]>([]);

    const isLoading = ref(true);

    const loadingMessage = ref("");

    const errorMessage = ref("");

    const selectedAudioTrack = ref<AudioTrackOption | null>(null);

    const selectedSubtitleTrack = ref<SubtitleTrackOption | null>(null);

    const selectedResolution = ref<ResolutionOption | null>(props.restoreState?.resolution ?? null);

    const availableResolutions = ref<ResolutionOption[]>([]);

    const subtitleBlobUrls = ref<string[]>([]);

    const playMethod = ref<PlaybackMethod>("DirectPlay");

    const isHlsPlayback = ref(false);

    const isInitializing = ref(true);

    const hasSourceSet = ref(false);

    const transcodeReasons = ref<string[]>([]);

    const retryCount = ref(0);

    const maxRetries = 3;

    const currentSource = ref<StreamSource | null>(null);

    const preferredSource = ref<StreamSource | null>(null);

    let preferredSourceKey: string | null = null;

    let activePlaybackKey: string | null = null;

    const audioTracks = computed(() => {
        return props.mediaFile?.audio_tracks || [];
    });

    const subtitleTracks = computed(() => {
        return props.mediaFile?.subtitle_tracks || [];
    });

    const progressPercent = computed(() => {
        if (duration.value === 0) return 0;
        // For HLS playback, video currentTime is relative to job start, so convert to absolute
        const absoluteCurrent = displayCurrentTime.value;
        return (absoluteCurrent / duration.value) * 100;
    });

    const displayCurrentTime = computed(() => {
        return (
            transitionPosition.value ??
            (isHlsPlayback.value ? jobStartOffset.value + currentTime.value : currentTime.value)
        );
    });

    const bufferedPercentages = computed(() => {
        if (duration.value === 0) return [];

        return bufferedRanges.value.map((range) => ({
            start: (range.start / duration.value) * 100,
            width: ((range.end - range.start) / duration.value) * 100,
        }));
    });

    const reducedSize = ref<string>();
    const selectedResolutionLabel = computed(() => {
        if (playMethod.value === "Transcode" && !requestedResolution() && reducedSize.value) return reducedSize.value;
        if (selectedResolution.value) {
            const option = selectedResolution.value;
            return option.is_original
                ? resolutionLabel(option, t("player.originalQuality"))
                : option.label.split(" ")[0];
        }
        return t("player.originalQuality");
    });

    const isHdrVideo = computed(() => {
        // Full/video transcodes are tone-mapped to SDR by the server.
        if (playMethod.value === "Transcode" && currentSource.value?.TranscodingType !== "audio-only") return false;
        const transfer = selectedVideoTrack.value?.color_transfer?.toLowerCase();
        return transfer === "smpte2084" || transfer === "arib-std-b67" || transfer === "hlg";
    });

    const playbackInfo = computed(() => {
        let displayMethod = t("player.info.directPlay");
        if (playMethod.value === "Transcode") {
            const type = currentSource.value?.TranscodingType;
            displayMethod =
                type === "audio-only"
                    ? t("player.info.audioTranscode")
                    : type === "video-only"
                      ? t("player.info.videoTranscode")
                      : t("player.info.fullTranscode");
        } else if (playMethod.value === "DirectStream" || currentSource.value?.IsRemuxOnly) {
            displayMethod = t("player.info.directStream");
        }

        return {
            playMethod: displayMethod,
            isRemuxOnly: playMethod.value === "DirectStream",
        };
    });

    const mediaInfo = computed(() => {
        const videoTrack = selectedVideoTrack.value;
        const unknown = t("common.unknown");
        const originalResolution = videoTrack
            ? `${videoTrack.width || unknown}x${videoTrack.height || unknown}`
            : unknown;
        const currentResolution =
            selectedResolution.value && !selectedResolution.value.is_original
                ? `${selectedResolution.value.width}x${selectedResolution.value.height}`
                : originalResolution;

        return {
            originalResolution,
            currentResolution: reducedSize.value ?? currentResolution,
            duration: duration.value,
            bitrate: props.mediaFile?.bitrate,
        };
    });

    const codecInfo = computed(() => {
        const videoTrack = selectedVideoTrack.value;
        const converted = currentSource.value?.TranscodingType;
        const audioTrack = selectedAudioTrack.value
            ? props.mediaFile?.audio_tracks?.find((track) => track.id === selectedAudioTrack.value?.id)
            : props.mediaFile?.audio_tracks?.[0];

        return {
            video: videoTrack
                ? {
                      technologies: videoTrack.technologies,
                      converted: converted === "full" || converted === "video-only",
                      codec: videoTrack.codec || t("common.unknown"),
                      profile: videoTrack.profile,
                      level: videoTrack.level,
                      bitDepth: videoTrack.bit_depth,
                  }
                : null,
            audio: audioTrack
                ? {
                      technologies: audioTrack.technologies,
                      converted: converted === "full" || converted === "audio-only",
                      codec: audioTrack.codec || t("common.unknown"),
                      channels: audioTrack.channels,
                      sampleRate: audioTrack.sample_rate,
                  }
                : null,
        };
    });

    function applyInitialTrackSelection() {
        const initialAudio = audioTracks.value.find(
            (track: AudioTrackOption) => track.stream_index === initialAudioStreamIndex,
        );
        selectedAudioTrack.value =
            initialAudio ||
            audioTracks.value.find((track: AudioTrackOption) => track.is_default) ||
            audioTracks.value[0] ||
            null;

        selectedSubtitleTrack.value =
            subtitleTracks.value.find(
                (track: SubtitleTrackOption) => track.stream_index === initialSubtitleStreamIndex,
            ) || null;
    }

    function selectedAudioStreamIndex(): number | undefined {
        return selectedAudioTrack.value?.stream_index ?? defaultAudioStreamIndex(audioTracks.value);
    }

    function selectedBurnedSubtitleStreamIndex(): number | undefined {
        if (!selectedSubtitleTrack.value || isTextSubtitleCodec(selectedSubtitleTrack.value.codec)) {
            return undefined;
        }
        return selectedSubtitleTrack.value.stream_index;
    }

    function requestedResolution() {
        const resolution = selectedResolution.value;
        return resolution && !resolution.is_original ? { width: resolution.width, height: resolution.height } : null;
    }

    function sourceSettingsKey(): string {
        const resolution = requestedResolution();
        return `${selectedVideoTrack.value?.stream_index ?? "default"}/${selectedAudioStreamIndex() ?? "default"}/${resolution ? `${resolution.width}x${resolution.height}` : "original"}/${selectedBurnedSubtitleStreamIndex() ?? "off"}`;
    }

    function playbackSettingsKey(): string {
        return `${sourceSettingsKey()}/${selectedBurnedSubtitleStreamIndex() ?? "off"}`;
    }

    async function sourceForCurrentSelection(signal: AbortSignal) {
        if (preferredSource.value && preferredSourceKey === sourceSettingsKey()) return preferredSource.value;
        return requestPlaybackSource(signal, requestedResolution(), isHlsPlayback.value);
    }

    async function ensurePlaybackSession(signal: AbortSignal, hot?: BufferedVideo) {
        if (playbackSessionId.value || !props.mediaFile?.id) return playbackSessionId.value;

        isEndingPlaybackSession.value = false;
        const sessionId = await lease.open(
            {
                mediaFileId: props.mediaFile.id,
                ...(hot ? { preparedSessionId: hot.grant.id } : {}),
                itemId: props.itemId ?? props.mediaFile.item_id ?? undefined,
                continuationFromItemId: props.continuationFromItemId,
                videoStreamIndex: selectedVideoTrack.value?.stream_index,
                durationSeconds: props.mediaFile.duration ?? null,
                audioStreamIndex: selectedAudioStreamIndex() ?? null,
                subtitleStreamIndex: selectedSubtitleTrack.value?.stream_index ?? null,
            },
            playbackAbort.signal,
            hot?.grant.media_access_token,
            invalidateUnknownSession,
        );
        startHeartbeat();
        signal.throwIfAborted();
        return sessionId;
    }

    function startHeartbeat() {
        if (playbackAbort.signal.aborted || heartbeatTimer.value) return;
        heartbeatTimer.value = setInterval(() => {
            sendHeartbeat().catch((error) => console.warn("Playback heartbeat failed:", error));
        }, 3000);
    }

    function stopHeartbeat() {
        if (heartbeatTimer.value) {
            clearInterval(heartbeatTimer.value);
            heartbeatTimer.value = null;
        }
    }

    async function sendHeartbeat() {
        const sessionId = playbackSessionId.value;
        if (heartbeatInFlight) {
            // Coalesce rapid wait/play/pause transitions without racing an older snapshot.
            heartbeatQueued = true;
            return heartbeatInFlight;
        }
        if (!sessionId || isEndingPlaybackSession.value) return;
        const revision = mediaSourceRevision;
        const job = currentJobId.value;
        const pending = (async () => {
            const response = await lease
                .heartbeat({
                    positionSeconds: displayCurrentTime.value,

                    durationSeconds: duration.value || props.mediaFile?.duration || null,
                    isPaused: !isPlaying.value,
                    isBuffering: isPlaying.value && waitingForData,
                    playMethod: playMethod.value,
                    transcodingType: currentSource.value?.TranscodingType as string | undefined,
                    transcodingJobId: currentJobId.value,
                    audioStreamIndex: selectedAudioStreamIndex() ?? null,
                    videoStreamIndex: selectedVideoTrack.value?.stream_index ?? null,
                    subtitleStreamIndex: selectedSubtitleTrack.value?.stream_index ?? null,
                })
                .catch((error) => {
                    if (
                        job &&
                        job === currentJobId.value &&
                        revision === mediaSourceRevision &&
                        (error?.status === 404 || error?.status === 410)
                    ) {
                        // Only a missing/stopped encoder, never a kick (returned in the response).
                        reconnect();
                    }
                    throw error;
                });
            if (sessionId !== playbackSessionId.value || playbackAbort.signal.aborted) return;
            if (response.kicked) handleAdminKick();
            else if (response.session?.status === "ended") {
                throw Object.assign(new Error(t("errors.playbackSessionEnded")), { status: 409 });
            }
        })();
        heartbeatInFlight = pending;
        try {
            await pending;
        } finally {
            if (heartbeatInFlight === pending) {
                heartbeatInFlight = null;
                if (heartbeatQueued && !playbackAbort.signal.aborted && endedRevision === null) {
                    heartbeatQueued = false;
                    sendHeartbeat().catch((error) => console.warn("Playback heartbeat failed:", error));
                }
            }
        }
    }

    async function onEnded(): Promise<boolean> {
        const revision = mediaSourceRevision;
        if (
            !videoElement.value?.ended ||
            isInitializing.value ||
            playbackAbort.signal.aborted ||
            endedRevision === revision
        )
            return false;
        cancelReconnect();
        endedRevision = revision;
        requestedPlaying.value = false;
        isPlaying.value = false;
        onTimeUpdate();
        onControls();
        // Drain the previous snapshot before persisting the actual final position.
        await heartbeatInFlight?.catch(() => undefined);
        if (revision !== mediaSourceRevision || playbackAbort.signal.aborted || !videoElement.value?.ended)
            return false;
        await sendHeartbeat().catch((error) => console.warn("Final playback heartbeat failed:", error));
        return revision === mediaSourceRevision && !playbackAbort.signal.aborted && !!videoElement.value?.ended;
    }

    function handleAdminKick() {
        canRetry.value = false;
        playbackAbort.abort();
        cancelReconnect();
        stopHeartbeat();
        lease.detach();
        errorMessage.value = t("player.kickedByAdmin");
        isLoading.value = false;

        if (videoElement.value) {
            videoElement.value.pause();
            videoElement.value.removeAttribute("src");
            videoElement.value.load();
        }

        cleanup(false);
    }

    function invalidateUnknownSession() {
        // Stop renewing the lease and revoke the whole session: a timed-out POST may
        // already have started an encoder whose job ID never reached this browser.
        canRetry.value = false;
        playbackAbort.abort();
        stopHeartbeat();
        markPlaybackSessionEnded();
        cleanup();
        errorMessage.value = t("player.sessionUnknown");
    }

    function markPlaybackSessionEnded() {
        if (!playbackSessionId.value) return;
        isEndingPlaybackSession.value = true;
        lease.close().catch((error) => console.warn("Failed to end playback session:", error));
    }

    function getResumePosition(): number {
        if (props.restoreState) return props.restoreState.positionSeconds;
        if (
            props.initialPositionSeconds !== undefined &&
            Number.isFinite(props.initialPositionSeconds) &&
            props.initialPositionSeconds >= 0
        )
            return props.initialPositionSeconds;
        return fileResumePosition(props.mediaFile);
    }

    function sourceWithBurnedSubtitle(source: StreamSource): StreamSource {
        if ((desktop && source.PlayMethod === "DirectPlay") || selectedBurnedSubtitleStreamIndex() === undefined) {
            return source;
        }

        return {
            ...source,
            PlayMethod: "Transcode",
            TranscodingUrl: `/api/v1/hls/${props.mediaFile.id}/start`,
            TranscodingType: "full",
            IsRemuxOnly: false,
            TranscodingVideoCodec: "h264",
            TranscodeSettings: { ...source.TranscodeSettings, VideoCodec: "h264" },
        };
    }

    async function loadSelectedTextSubtitle() {
        if (native) return;
        clearExternalSubtitles();
        if (selectedSubtitleTrack.value && isTextSubtitleCodec(selectedSubtitleTrack.value.codec)) {
            await loadExternalSubtitle(selectedSubtitleTrack.value);
        }
    }

    let decoderFailed = false;
    async function requestPlaybackSource(signal: AbortSignal, resolution = requestedResolution(), forceHls = false) {
        await ensurePlaybackSession(signal);
        signal.throwIfAborted();
        const { profile: deviceProfile, allowVideoStreamCopy } = await playbackProfile.value;
        signal.throwIfAborted();
        const video = videoElement.value;
        const canSelectNativeAudio = !!desktop || (!!video && "audioTracks" in video && video.audioTracks != null);
        const response = await lease.negotiate(
            props.mediaFile.id,
            deviceProfile as unknown as Parameters<typeof media.getPlaybackInfo>[1],
            {
                allowVideoStreamCopy: allowVideoStreamCopy && !decoderFailed,
                enableDirectPlay:
                    !decoderFailed &&
                    !resolution &&
                    !forceHls &&
                    selectedVideoTrack.value?.stream_index ===
                        (
                            props.mediaFile.video_tracks?.find((track) => track.is_default) ||
                            props.mediaFile.video_tracks?.[0]
                        )?.stream_index &&
                    (selectedAudioStreamIndex() === defaultAudioStreamIndex(audioTracks.value) || canSelectNativeAudio),
                enableDirectStream: !resolution && !decoderFailed,
                requestedResolution: resolution,
                audioStreamIndex:
                    initialTracksResolved || audioSelectionExplicit ? selectedAudioStreamIndex() : undefined,
                subtitleStreamIndex:
                    initialTracksResolved || subtitleSelectionExplicit
                        ? (selectedSubtitleTrack.value?.stream_index ?? -1)
                        : undefined,
                videoStreamIndex: selectedVideoTrack.value?.stream_index,
                signal,
            },
        );
        signal.throwIfAborted();
        return acceptPlaybackInfo(response);
    }

    function acceptPlaybackInfo(response: PlaybackInfoResponse) {
        skipInfo.value = response;
        const source = playbackSource(response) as StreamSource;
        if (!initialTracksResolved) {
            // The server owns language aliases, fallback and forced/image-subtitle decisions.
            // Resolve once: subsequent transitions always send the user's current explicit choices.
            if (typeof source.AudioStreamIndex === "number") {
                selectedAudioTrack.value =
                    audioTracks.value.find((track) => track.stream_index === source.AudioStreamIndex) ||
                    selectedAudioTrack.value;
            }
            if ("SubtitleStreamIndex" in source) {
                selectedSubtitleTrack.value =
                    subtitleTracks.value.find((track) => track.stream_index === source.SubtitleStreamIndex) || null;
            }
            initialTracksResolved = true;
        }
        return source;
    }

    function setResolutions(source: StreamSource) {
        reducedSize.value = undefined;
        availableResolutions.value = (source.AvailableResolutions || []).map((r) => ({
            width: r.width as number,
            height: r.height as number,
            label: r.label as string,
            is_original: r.is_original as boolean,
        }));
        selectedResolution.value ??= availableResolutions.value.find((r) => r.is_original) || null;
    }

    let prepared = props.prepared;
    async function activate(hot: BufferedVideo, signal: AbortSignal) {
        const video = hot.video;
        const source = acceptPlaybackInfo(hot.grant.info);
        setResolutions(source);
        preferredSource.value = currentSource.value = source;
        preferredSourceKey = sourceSettingsKey();
        activePlaybackKey = playbackSettingsKey();
        playMethod.value = source.PlayMethod as PlaybackMethod;
        transcodeReasons.value = source.TranscodeReasons || [];
        appliedBurnedSubtitle = selectedBurnedSubtitleStreamIndex();
        isHlsPlayback.value = !!hot.grant.job_id;
        jobStartOffset.value = hot.grant.job_id ? hot.position : 0;
        currentTime.value = video.currentTime;
        hasSourceSet.value = true;
        video.volume = volume.value;
        video.muted = isMuted.value;
        if (!isHlsPlayback.value && selectedAudioTrack.value) selectNativeAudioTrack(selectedAudioTrack.value);
        if (hot.hls) hlsInstance.value = hot.hls;
        isLoading.value = false;
        if (requestedPlaying.value) playCurrentSource();
        try {
            await ensurePlaybackSession(signal, hot);
        } catch (error) {
            video.pause();
            cleanup(false);
            video.removeAttribute("src");
            video.load();
            signal.throwIfAborted();
            if ((error as { status?: number })?.status !== 409) throw error;
            initialTracksResolved = false;
            hasSourceSet.value = false;
            isLoading.value = true;
            return false;
        }
        currentJobId.value = hot.grant.job_id ?? null;
        if (hot.hls) {
            await setupHlsPlayer("", 0, signal, (await import("hls.js")).default, hot.hls);
        }
        onProgress();
        void sendHeartbeat().catch((error) => console.warn("Playback heartbeat failed:", error));
        void loadSelectedTextSubtitle();
        return true;
    }

    async function initializePlayback() {
        if (!props.mediaFile?.id) return;
        const position = hasSourceSet.value ? absolutePosition() : getResumePosition();
        retryCount.value = 0;
        await transitionPlayback(position, t("player.analyzing"), async (signal) => {
            const hot = prepared;
            prepared = undefined;
            if (hot && (await activate(hot, signal))) return;
            const source = await requestPlaybackSource(signal);
            setResolutions(source);
            await replacePlayback(source, position, signal);
        });
    }

    async function setupDirectPlay(url: string, position: number, signal: AbortSignal) {
        signal.throwIfAborted();
        isHlsPlayback.value = false;
        jobStartOffset.value = 0;
        currentTime.value = position;
        pendingInitialSeek.value = position;
        resumeDirectPlayback = true;
        const directUrl = mediaSessionUrl(url, mediaAccess.value);
        videoSrc.value = desktop ? "" : directUrl;
        hasSourceSet.value = true;
        await nextTick();
        signal.throwIfAborted();
        if (videoElement.value) {
            videoElement.value.volume = volume.value;
            videoElement.value.muted = isMuted.value;
            videoElement.value.load();
            if (desktop) {
                native = attachNative(
                    videoElement.value,
                    {
                        url: directUrl,
                        gamma: nativeGamma,
                        position,
                        audio: selectedAudioStreamIndex(),
                        video: selectedVideoTrack.value?.stream_index,
                        subtitle: selectedSubtitleTrack.value?.stream_index ?? -1,
                    },
                    (network) => {
                        if (signal.aborted) return;
                        if (network) reconnect();
                        else if (canRetryWithTranscoding()) void retryWithTranscoding();
                    },
                );
            }
        }
    }

    async function replacePlayback(baseSource: StreamSource, position: number, signal: AbortSignal) {
        signal.throwIfAborted();
        mediaSourceRevision++;
        detachNative();
        const sourceKey = sourceSettingsKey();
        const playbackKey = playbackSettingsKey();
        const previousJob = currentJobId.value;
        currentJobId.value = null;
        activePlaybackKey = null;
        hlsInstance.value?.destroy();
        hlsInstance.value = null;
        videoElement.value?.pause();
        clearExternalSubtitles();
        if (previousJob) {
            try {
                await media.stopHls(previousJob);
            } catch (error) {
                invalidateUnknownSession();
                throw error;
            }
        }
        signal.throwIfAborted();

        preferredSource.value = baseSource;
        preferredSourceKey = sourceKey;
        const source = sourceWithBurnedSubtitle(baseSource);
        currentSource.value = source;
        playMethod.value = source.PlayMethod as PlaybackMethod;
        transcodeReasons.value = source.TranscodeReasons || [];
        appliedBurnedSubtitle = selectedBurnedSubtitleStreamIndex();
        bufferedRanges.value = [];
        if (source.PlayMethod === "DirectPlay" && source.DirectStreamUrl) {
            await setupDirectPlay(source.DirectStreamUrl, position, signal);
        } else if (source.TranscodingUrl) {
            if (!playbackSessionId.value) throw new Error(t("errors.noActivePlaybackSession"));
            isHlsPlayback.value = true;
            // Fetch the HLS engine while FFmpeg starts. DirectPlay never downloads it.
            const engine = import("hls.js").then((module) => module.default).catch(() => null);
            const job = await startPlaybackJobService({
                mediaId: props.mediaFile.id,
                source,
                audioStreamIndex: selectedAudioStreamIndex(),
                subtitleStreamIndex: selectedBurnedSubtitleStreamIndex(),
                startTime: position,
                sessionId: playbackSessionId.value,
                signal,
                videoStreamIndex: selectedVideoTrack.value?.stream_index,
                playbackGeneration: lease.nextGeneration(),
                onUnknownOutcome: invalidateUnknownSession,
            });
            currentJobId.value = job.id;
            try {
                const status = job.playlist_ready
                    ? job
                    : await waitForHlsReadyService(
                          job.id,
                          (status) => {
                              loadingMessage.value = t("player.transcodingProgress", {
                                  progress: Math.round(status.progress_percent || 0),
                              });
                          },
                          120000,
                          signal,
                          mediaAccess.value,
                      );
                signal.throwIfAborted();
                jobStartOffset.value = status.start_time ?? position;
                currentTime.value = Math.max(0, position - jobStartOffset.value);
                pendingInitialSeek.value = null;
                await setupHlsPlayer(
                    media.getHlsPlaylistUrl(job.id, mediaAccess.value),
                    currentTime.value,
                    signal,
                    await engine,
                );
            } catch (error) {
                if (currentJobId.value === job.id) currentJobId.value = null;
                await media.stopHls(job.id).catch((error) => {
                    invalidateUnknownSession();
                    console.warn("Failed to stop HLS:", error);
                });
                throw error;
            }
        } else {
            throw new Error(t("errors.noValidPlaybackUrlAvailable"));
        }
        signal.throwIfAborted();
        activePlaybackKey = playbackKey;
        void loadSelectedTextSubtitle();
        sendHeartbeat().catch((error) => console.warn("Playback heartbeat failed:", error));
    }

    async function setupHlsPlayer(
        playlistUrl: string,
        startPosition: number,
        signal: AbortSignal,
        Hls: typeof import("hls.js").default | null,
        warmed?: import("hls.js").default,
    ) {
        signal.throwIfAborted();
        // Cleanup existing HLS instance
        if (!warmed && hlsInstance.value) {
            hlsInstance.value.destroy();
            hlsInstance.value = null;
        }

        if (!videoElement.value) return;
        videoElement.value.volume = volume.value;
        videoElement.value.muted = isMuted.value;

        // Clear any direct play source
        videoSrc.value = "";
        hasSourceSet.value = true;
        resumeDirectPlayback = false;
        await nextTick();
        signal.throwIfAborted();
        if (!videoElement.value) return;

        if (Hls?.isSupported()) {
            const hlsConfig = {
                debug: false,
                autoStartLoad: false,
                enableWorker: true,
                testBandwidth: false,
                lowLatencyMode: false,
                maxBufferLength: 90,
                maxMaxBufferLength: 180,
                maxBufferSize: 60 * 1000 * 1000,
                maxBufferHole: 0.5,
                startLevel: -1,
                enableSoftwareAES: true,
                xhrSetup: (xhr, url) => {
                    const parsed = new URL(url, window.location.origin);
                    if (parsed.origin === window.location.origin) {
                        xhr.open("GET", mediaSessionUrl(url, mediaAccess.value), true);
                    }
                },
            };

            const hls = warmed ?? new Hls(hlsConfig);
            if (warmed) {
                hls.config.maxBufferLength = hlsConfig.maxBufferLength;
                hls.config.maxMaxBufferLength = hlsConfig.maxMaxBufferLength;
                hls.config.xhrSetup = hlsConfig.xhrSetup;
            }

            hlsInstance.value = hls;

            // Track if we should seek when buffer is ready
            let pendingStartPosition: number | undefined = warmed ? undefined : startPosition;
            const isCurrent = () => hlsInstance.value === hls && !playbackAbort.signal.aborted;
            let mediaRecoveries = 0;

            hls.on(Hls.Events.MANIFEST_PARSED, () => {
                if (!isCurrent()) return;
                hls.startLoad(startPosition ?? 0);
                isLoading.value = false;
            });

            hls.on(Hls.Events.BUFFER_APPENDED, () => {
                if (!isCurrent()) return;
                if (pendingStartPosition !== undefined && videoElement.value) {
                    const seekPos = pendingStartPosition;
                    pendingStartPosition = undefined;

                    videoElement.value.currentTime = seekPos;
                    if (requestedPlaying.value)
                        videoElement.value.play().catch((e) => {
                            if (!isCurrent() || (e instanceof DOMException && e.name === "AbortError")) return;
                            requestedPlaying.value = false;
                            onControls();
                            console.warn("Autoplay blocked:", e);
                        });
                }
            });

            hls.on(Hls.Events.ERROR, (_event, data) => {
                if (!isCurrent()) return;
                console.error("HLS error:", data);

                // Log more details about audio buffer errors
                if (data.details?.includes("bufferAppend")) {
                    console.error("Buffer append error details:", {
                        sourceBufferName: data.sourceBufferName,
                        mediaSource: data.parent,
                        error: data.error,
                    });
                }

                if (data.fatal) {
                    switch (data.type) {
                        case Hls.ErrorTypes.NETWORK_ERROR:
                            if (data.response?.code === 401 || data.response?.code === 403) {
                                errorMessage.value = t("player.retry_failed");
                                cleanup();
                            } else reconnect();
                            break;
                        case Hls.ErrorTypes.MEDIA_ERROR:
                            if (++mediaRecoveries <= maxRetries) hls.recoverMediaError();
                            else if (canRetryWithTranscoding()) void retryWithTranscoding();
                            else {
                                errorMessage.value = t("player.retry_failed");
                                cleanup();
                            }
                            break;
                        default:
                            errorMessage.value = t("player.playback_error", { error: data.details });
                            cleanup();
                    }
                }
            });

            if (warmed) return;
            hls.loadSource(playlistUrl);
            hls.attachMedia(videoElement.value);
        } else if (videoElement.value.canPlayType("application/vnd.apple.mpegurl")) {
            // Native HLS support (Safari)
            videoSrc.value = playlistUrl;
            pendingInitialSeek.value = startPosition ?? 0;
            resumeDirectPlayback = true;
            isLoading.value = false;
        } else {
            throw new Error(t("errors.hlsIsNotSupportedInThisBrowser"));
        }
    }

    function cleanup(stopCurrentJob = true) {
        detachNative();
        mediaSourceRevision++;
        cancelReconnect();
        clearExternalSubtitles();
        // Stop HLS job if running
        if (stopCurrentJob && currentJobId.value) {
            media.stopHls(currentJobId.value).catch((e) => console.warn("Failed to stop HLS:", e));
        }
        currentJobId.value = null;
        activePlaybackKey = null;

        // Reset job start offset
        jobStartOffset.value = 0;

        // Destroy HLS instance
        if (hlsInstance.value) {
            hlsInstance.value.destroy();
            hlsInstance.value = null;
        }

        // Clear HLS playback flag
        isHlsPlayback.value = false;
        isLoading.value = false;

        // Reset buffered ranges
        bufferedRanges.value = [];
    }

    async function selectAudioTrack(track: AudioTrackOption) {
        audioSelectionExplicit = true;
        selectedAudioTrack.value = track;
        if (!isHlsPlayback.value && transitionPosition.value === null && selectNativeAudioTrack(track)) {
            activePlaybackKey = playbackSettingsKey();
            return;
        }
        const position = absolutePosition();
        await transitionPlayback(
            position,
            t("player.switchingAudio"),
            async (signal) => {
                // Re-negotiate the selected audio codec on the server. HLS is needed when
                // the browser cannot switch the direct file's AudioTrackList.
                const source = await requestPlaybackSource(signal, requestedResolution(), true);
                await replacePlayback(source, position, signal);
            },
            "player.audio_switch_failed",
        );
    }

    function selectNativeAudioTrack(track: AudioTrackOption): boolean {
        if (native) {
            void native.control("audio", track.stream_index);
            return true;
        }
        const video = videoElement.value as
            | (HTMLVideoElement & { audioTracks?: { length: number; [index: number]: { enabled: boolean } } })
            | null;
        const tracks = video?.audioTracks;
        // ffprobe indexes include video and subtitle streams; the browser list contains audio only.
        const index = audioTracks.value.findIndex(
            (candidate: AudioTrackOption) => candidate.stream_index === track.stream_index,
        );
        if (!tracks || index < 0 || index >= tracks.length) return false;
        for (let i = 0; i < tracks.length; i++) tracks[i].enabled = i === index;
        return true;
    }

    function clearExternalSubtitles() {
        subtitleAbort?.abort();
        subtitleRequest++;
        for (const track of videoElement.value?.querySelectorAll("track[data-external]") || []) track.remove();
        for (const url of subtitleBlobUrls.value) URL.revokeObjectURL(url);
        subtitleBlobUrls.value = [];
        const tracks = videoElement.value?.textTracks;
        if (tracks) for (let i = 0; i < tracks.length; i++) tracks[i].mode = "disabled";
    }

    async function selectSubtitleTrack(track: SubtitleTrackOption | null) {
        subtitleSelectionExplicit = true;
        selectedSubtitleTrack.value = track;
        if (native) {
            void native.control("sub", track?.stream_index ?? -1);
            activePlaybackKey = playbackSettingsKey();
            return;
        }
        clearExternalSubtitles();
        if (!initialTracksResolved || selectedBurnedSubtitleStreamIndex() !== appliedBurnedSubtitle) {
            const position = absolutePosition();
            await transitionPlayback(
                position,
                t("player.switchingSubtitles"),
                async (signal) => {
                    const source = await sourceForCurrentSelection(signal);
                    await replacePlayback(source, position, signal);
                },
                "player.subtitle_burn_failed",
            );
        } else if (track && isTextSubtitleCodec(track.codec)) {
            await loadExternalSubtitle(track);
        }
    }

    async function loadExternalSubtitle(track: SubtitleTrackOption) {
        if (!videoElement.value) return;

        const request = ++subtitleRequest;
        subtitleAbort?.abort();
        subtitleAbort = new AbortController();
        const video = videoElement.value;
        const offset = jobStartOffset.value;
        const subtitleUrl = media.getSubtitleUrl(props.mediaFile.id, track.stream_index, mediaAccess.value);
        let finalSubtitleUrl = subtitleUrl;

        // If we have a jobStartOffset, we need to adjust the subtitle timestamps
        // Fetch the WebVTT file, adjust timestamps, and create a blob URL
        if (isHlsPlayback.value && jobStartOffset.value > 0) {
            try {
                const response = await fetch(subtitleUrl, { signal: subtitleAbort.signal });
                if (!response.ok) throw new Error(t("errors.failedToLoadSubtitles"));
                const vttContent = await response.text();
                if (request !== subtitleRequest || playbackAbort.signal.aborted) return;
                const adjustedVtt = adjustWebVttForOffset(vttContent, offset);

                // Create blob URL
                const blob = new Blob([adjustedVtt], { type: "text/vtt" });
                finalSubtitleUrl = URL.createObjectURL(blob);
                subtitleBlobUrls.value.push(finalSubtitleUrl);
            } catch (error) {
                if (request === subtitleRequest && !playbackAbort.signal.aborted)
                    console.warn("Failed to load subtitles:", error);
                return; // Unshifted subtitles would be out of sync after a seek.
            }
        }

        if (request !== subtitleRequest || playbackAbort.signal.aborted || video !== videoElement.value) return;
        const trackElement = document.createElement("track");
        trackElement.kind = "subtitles";
        trackElement.label = getSubtitleTrackLabel(track, locale.value, t);
        trackElement.srclang = track.presentation?.language || track.language || "und";
        trackElement.src = finalSubtitleUrl;
        trackElement.default = true;
        trackElement.setAttribute("data-external", "true");

        video.appendChild(trackElement);

        // Wait for track to load and enable it
        trackElement.addEventListener("load", () => {
            if (request !== subtitleRequest || !trackElement.isConnected) return;
            const textTracks = video.textTracks;
            for (let i = 0; i < textTracks.length; i++) {
                if (textTracks[i].label === trackElement.label) {
                    textTracks[i].mode = "showing";
                    break;
                }
            }
        });
    }

    function hasBufferedTime(video: HTMLVideoElement, time: number, margin = 0) {
        const ranges = video.buffered;
        for (let i = 0; i < ranges.length; i++) {
            if (ranges.start(i) <= time && ranges.end(i) > time + margin) return true;
        }
        return false;
    }

    function seek(absoluteSeek: number) {
        if (!videoElement.value || !Number.isFinite(absoluteSeek)) return;
        const position = Math.max(0, Math.min(duration.value, absoluteSeek));
        const localTime = position - jobStartOffset.value;
        const bufferedSeek =
            activePlaybackKey === playbackSettingsKey() && hasBufferedTime(videoElement.value, localTime);
        if ((!isHlsPlayback.value || bufferedSeek) && transitionPosition.value === null) {
            const resume = videoElement.value.ended && requestedPlaying.value && position < duration.value;
            if (pendingInitialSeek.value !== null) pendingInitialSeek.value = localTime;
            videoElement.value.currentTime = localTime;
            onTimeUpdate();
            if (resume) playCurrentSource();
            return;
        }
        void handleSeekForHls(position);
    }

    async function handleSeekForHls(position: number) {
        await transitionPlayback(
            position,
            t("player.seeking_to", { time: formatTime(position) }),
            async (signal) => {
                const jobId = currentJobId.value;
                let status: TranscodingJob | undefined;
                if (jobId) {
                    try {
                        status = await media.getHlsStatus(jobId, signal);
                    } catch {
                        signal.throwIfAborted();
                    }
                }
                signal.throwIfAborted();
                const jobStart = status?.start_time ?? jobStartOffset.value;
                const jobEnd = jobStart + (status?.transcoded_duration ?? 0);
                if (
                    activePlaybackKey === playbackSettingsKey() &&
                    status &&
                    ["running", "completed"].includes(status.status) &&
                    position >= jobStart &&
                    position <= jobEnd - 2
                ) {
                    if (videoElement.value) videoElement.value.currentTime = position - jobStart;
                    currentTime.value = position - jobStart;
                    isLoading.value = false;
                } else {
                    const source = await sourceForCurrentSelection(signal);
                    await replacePlayback(source, position, signal);
                }
            },
            "player.seek_failed",
        );
    }

    function onLoadedMetadata() {
        if (videoElement.value) {
            reducedSize.value = reducedVideoSize(
                videoElement.value,
                availableResolutions.value.find((r) => r.is_original) ?? props.mediaFile,
            );
            // For HLS playback, use media file duration instead of videoElement.duration
            // because event playlists only report duration of transcoded segments so far
            if (!isHlsPlayback.value || !props.mediaFile?.duration) {
                duration.value = videoElement.value.duration;
            }
            videoElement.value.muted = isMuted.value;

            // Set default audio track
            if (!selectedAudioTrack.value && audioTracks.value.length > 0) {
                const defaultAudio =
                    audioTracks.value.find((t: { is_default: boolean }) => t.is_default) || audioTracks.value[0];
                selectedAudioTrack.value = defaultAudio;
            }
            if (!isHlsPlayback.value && selectedAudioTrack.value) {
                selectNativeAudioTrack(selectedAudioTrack.value);
            }

            if (pendingInitialSeek.value !== null) {
                videoElement.value.currentTime = pendingInitialSeek.value;
                pendingInitialSeek.value = null;
            }

            // Ensure controls are visible when metadata loads
            onControls();
        }
    }

    function onTimeUpdate() {
        if (videoElement.value) {
            currentTime.value = videoElement.value.currentTime;
            if (retryCount.value && displayCurrentTime.value >= stableAfter) retryCount.value = 0;
        }
    }

    function onProgress() {
        if (!videoElement.value) return;

        const buffered = videoElement.value.buffered;
        const ranges: { start: number; end: number }[] = [];

        // Extract all buffered time ranges from the video element
        for (let i = 0; i < buffered.length; i++) {
            const start = buffered.start(i);
            const end = buffered.end(i);

            // For HLS playback, convert relative times to absolute times
            const absoluteStart = isHlsPlayback.value ? (jobStartOffset.value ?? 0) + start : start;
            const absoluteEnd = isHlsPlayback.value ? (jobStartOffset.value ?? 0) + end : end;

            ranges.push({
                start: absoluteStart,
                end: absoluteEnd,
            });
        }

        bufferedRanges.value = ranges;
    }

    function togglePlay() {
        requestedPlaying.value = !requestedPlaying.value;
        if (!requestedPlaying.value) videoElement.value?.pause();
        else if (!isInitializing.value && !isLoading.value) playCurrentSource();
        onControls();
    }

    function playCurrentSource() {
        const revision = mediaSourceRevision;
        void videoElement.value?.play().catch((error) => {
            if (
                revision !== mediaSourceRevision ||
                playbackAbort.signal.aborted ||
                (error instanceof DOMException && error.name === "AbortError")
            )
                return;
            requestedPlaying.value = false;
        });
    }

    function onPlay() {
        endedRevision = null;
        if (!requestedPlaying.value) {
            videoElement.value?.pause();
            return;
        }
        isPlaying.value = true;
        isLoading.value = false;
        sendHeartbeat().catch((error) => console.warn("Playback heartbeat failed:", error));
        // Show controls when play starts
        onControls();
    }

    function onPause() {
        waitingForData = false;
        isPlaying.value = false;
        // Natural completion sends pause before ended. Let onEnded decide whether
        // playback is complete, since a queued rewind can supersede that event.
        if (!videoElement.value?.ended && !videoElement.value?.error && !isInitializing.value && !isLoading.value)
            requestedPlaying.value = false;
        sendHeartbeat().catch((error) => console.warn("Playback heartbeat failed:", error));
        onControls();
    }

    // A failed segment request need not interrupt samples already appended to MSE.
    // Probe the owned session before replacing a source: a failed start POST has
    // an ambiguous outcome and must never be replayed blindly.
    function reconnect() {
        if (reconnecting || playbackAbort.signal.aborted || endedRevision !== null || !playbackSessionId.value) return;
        reconnecting = true;
        const id = ++reconnectId;
        let attempts = 0;
        const current = () => id === reconnectId && !playbackAbort.signal.aborted && endedRevision === null;
        const fail = () => {
            errorMessage.value = t("player.retry_failed");
            isLoading.value = false;
            cleanup();
        };
        async function probe() {
            const video = videoElement.value;
            if (!current() || !video || video.ended) return;
            if (
                !video.error &&
                !waitingForData &&
                video.readyState >= 3 &&
                hasBufferedTime(video, video.currentTime, 2)
            ) {
                retryTimer = setTimeout(probe, 500);
                return;
            }
            if (retryCount.value >= maxRetries) return fail();
            let missingJob = false;
            try {
                await sendHeartbeat();
            } catch (error) {
                if (!current()) return;
                const status = error && typeof error === "object" && "status" in error ? Number(error.status) : 0;
                missingJob = !!currentJobId.value && (status === 404 || status === 410);
                if (!missingJob) {
                    if ((status >= 400 && status < 500 && status !== 408 && status !== 429) || ++attempts >= 31)
                        return fail();
                    retryTimer = setTimeout(probe, Math.min(500 * attempts, 2000));
                    return;
                }
            }
            if (!current() || video.ended) return;
            if (missingJob) currentJobId.value = null;
            const position = jobStartOffset.value + (pendingInitialSeek.value ?? video.currentTime);
            retryCount.value++;
            stableAfter = position + 10;
            await transitionPlayback(position, t("player.buffering"), async (signal) => {
                await replacePlayback(await sourceForCurrentSelection(signal), position, signal);
            });
        }
        retryTimer = setTimeout(probe, 500);
    }

    function onError(e: Event) {
        console.error("Video error:", e);

        // Ignore errors during initialization or if no source was ever set
        if (isInitializing.value || !hasSourceSet.value) {
            return;
        }

        const error = videoElement.value?.error;
        if (!error || hlsInstance.value) return; // hls.js has its own recovery budget.
        if (error.code === error.MEDIA_ERR_NETWORK) {
            reconnect();
            return;
        }
        if (error.code === error.MEDIA_ERR_SRC_NOT_SUPPORTED || error.code === error.MEDIA_ERR_DECODE) {
            if (canRetryWithTranscoding()) void retryWithTranscoding();
            else errorMessage.value = t("player.retry_failed");
        }
    }

    function canRetryWithTranscoding() {
        return (
            !decoderFailed &&
            (playMethod.value !== "Transcode" || currentSource.value?.TranscodingType === "audio-only")
        );
    }

    async function retryWithTranscoding() {
        decoderFailed = true;
        const position = absolutePosition();
        await transitionPlayback(
            position,
            t("player.transcodingFallback"),
            async (signal) => {
                await replacePlayback(
                    await requestPlaybackSource(signal, requestedResolution(), true),
                    position,
                    signal,
                );
            },
            "player.unsupported_format",
        );
    }

    function onCanPlay() {
        isLoading.value = false;
        if (resumeDirectPlayback) {
            resumeDirectPlayback = false;
            const revision = mediaSourceRevision;
            if (requestedPlaying.value)
                videoElement.value?.play().catch((error) => {
                    if (
                        revision !== mediaSourceRevision ||
                        playbackAbort.signal.aborted ||
                        (error instanceof DOMException && error.name === "AbortError")
                    )
                        return;
                    requestedPlaying.value = false;
                    onControls();
                    console.warn("Autoplay blocked:", error);
                });
        }
    }

    function onWaiting() {
        if (isPlaying.value && !waitingForData) {
            waitingForData = true;
            sendHeartbeat().catch((error) => console.warn("Playback heartbeat failed:", error));
        }
        isLoading.value = true;
        loadingMessage.value = t("player.buffering");
    }

    function onPlaying() {
        if (waitingForData) {
            waitingForData = false;
            sendHeartbeat().catch((error) => console.warn("Playback heartbeat failed:", error));
        }
        isLoading.value = false;
        onControls();
    }

    async function selectResolution(resolution: {
        width: number;
        height: number;
        label: string;
        is_original: boolean;
    }) {
        if (selectedResolution.value === resolution) return;

        selectedResolution.value = resolution;

        if (resolution.is_original) {
            // Switch back to original resolution - restart with no resolution override
            await restartPlaybackWithResolution(null);
        } else {
            // Request specific resolution - force transcode
            await restartPlaybackWithResolution({
                width: resolution.width,
                height: resolution.height,
            });
        }
    }

    async function restartPlaybackWithResolution(resolution: { width: number; height: number } | null) {
        const position = absolutePosition();
        await transitionPlayback(
            position,
            t("player.switchingResolution"),
            async (signal) => {
                const source = await requestPlaybackSource(signal, resolution);
                await replacePlayback(source, position, signal);
            },
            "player.resolution_switch_failed",
        );
    }
    let suspendedState: PlaybackRestoreState | null = null;
    function onPageHide() {
        if (playbackAbort.signal.aborted) return;
        suspendedState = {
            positionSeconds: absolutePosition(),
            playing: requestedPlaying.value,
            volume: volume.value,
            muted: isMuted.value,
            videoStreamIndex: selectedVideoTrack.value?.stream_index,
            audioStreamIndex: initialTracksResolved || audioSelectionExplicit ? selectedAudioStreamIndex() : undefined,
            subtitleStreamIndex:
                initialTracksResolved || subtitleSelectionExplicit
                    ? (selectedSubtitleTrack.value?.stream_index ?? -1)
                    : undefined,
            resolution: selectedResolution.value ? { ...selectedResolution.value } : undefined,
        };
        // A cached page also releases its lease. Restoration owns a fresh instance.
        lifecycle.onSuspend();
        playbackAbort.abort();
        cancelReconnect();
        stopHeartbeat();
        isEndingPlaybackSession.value = true;
        void lease.close(true).catch((error) => console.warn("Failed to close departing playback session:", error));
        videoElement.value?.pause();
        videoElement.value?.removeAttribute("src");
        videoElement.value?.load();
        videoSrc.value = "";
        cleanup(false);
    }
    function onPageShow(event: PageTransitionEvent) {
        if (!event.persisted || !suspendedState) return;
        const state = suspendedState;
        suspendedState = null;
        lifecycle.onRestore(state);
    }
    onMounted(() => {
        window.addEventListener("pagehide", onPageHide);
        window.addEventListener("pageshow", onPageShow);
    });
    onUnmounted(() => {
        window.removeEventListener("pagehide", onPageHide);
        window.removeEventListener("pageshow", onPageShow);
        suspendedState = null;
        playbackAbort.abort();
        cancelReconnect();
        stopHeartbeat();
        markPlaybackSessionEnded();
        cleanup();
    });
    return {
        canRetry,
        videoSrc,
        currentJobId,
        isPlaying: requestedPlaying,
        togglePlay,
        currentTime,
        duration,
        isLoading,
        loadingMessage,
        errorMessage,
        audioTracks,
        subtitleTracks,
        progressPercent,
        displayCurrentTime,
        skipInfo,
        bufferedPercentages,
        selectedResolutionLabel,
        selectedVideoTrack,
        playbackInfo,
        isHdrVideo,
        setNativeGamma,
        mediaInfo,
        codecInfo,
        transcodeReasons,
        selectedAudioTrack,
        selectedSubtitleTrack,
        selectedResolution,
        availableResolutions,
        isHlsPlayback,
        initializePlayback,
        applyInitialTrackSelection,
        selectAudioTrack,
        selectSubtitleTrack,
        selectResolution,
        seek,
        absolutePosition,
        playbackSessionId,
        onLoadedMetadata,
        onTimeUpdate,
        onProgress,
        onPlay,
        onEnded,
        onPause,
        onError,
        onCanPlay,
        onWaiting,
        onPlaying,
    };
}
