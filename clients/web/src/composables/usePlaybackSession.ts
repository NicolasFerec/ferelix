import { ref, shallowRef } from "vue";
import { type MediaAccess, media, type PlaybackInfoResponse, playbackSessions } from "@/api/client";
import i18n from "@/i18n";
import { trackPlaybackClose } from "@/services/playbackBuffer";
import { playbackMutation } from "@/services/playerPlayback";

type Start = Parameters<typeof playbackSessions.create>[0];
type Snapshot = Omit<Parameters<typeof playbackSessions.heartbeat>[1], "playbackGeneration">;

type PlaybackRequest = Parameters<typeof media.getPlaybackInfo>;
type Options = Omit<NonNullable<PlaybackRequest[2]>, "playbackSessionId" | "playbackGeneration">;

export function playbackSource(response: PlaybackInfoResponse) {
    const source = response.MediaSources?.[0];
    if (!source || source.PlayMethod === "None") throw new Error(i18n.global.t("player.noCompatibleMethod"));
    return source;
}

// A single owner for the server lease across source, track and decoder changes.
export function usePlaybackSession() {
    const id = ref<string | null>(null);
    const access = shallowRef<MediaAccess>();
    let generation = 0;
    async function open(payload: Start, lifetime: AbortSignal, preparedToken?: string | null, unknown?: () => void) {
        if (id.value) return id.value;
        const session = await playbackMutation((signal) => playbackSessions.create(payload, signal), unknown);
        id.value = session.id;
        access.value = { sessionId: session.id, token: preparedToken ?? session.media_access_token ?? "" };
        generation = payload.preparedSessionId ? 1 : 0;
        if (lifetime.aborted) {
            await close();
            lifetime.throwIfAborted();
        }
        return session.id;
    }
    async function negotiate(file: number, profile: PlaybackRequest[1], options: Options) {
        if (!id.value) throw new Error(i18n.global.t("errors.noActivePlaybackSession"));
        const response = await media.getPlaybackInfo(file, profile, {
            ...options,
            playbackSessionId: id.value,
            playbackGeneration: generation + 1,
        });
        options.signal?.throwIfAborted();
        return response;
    }
    function heartbeat(snapshot: Snapshot) {
        if (!id.value) throw new Error(i18n.global.t("errors.noActivePlaybackSession"));
        return playbackSessions.heartbeat(id.value, { ...snapshot, playbackGeneration: generation });
    }
    function detach() {
        const previous = id.value;
        id.value = null;
        access.value = undefined;
        return previous;
    }
    function close(departing = false) {
        const previous = detach();
        if (!previous) return Promise.resolve();
        return departing
            ? playbackSessions.endKeepalive(previous)
            : trackPlaybackClose(playbackSessions.end(previous, AbortSignal.timeout(10000)));
    }
    return {
        id,
        access,
        open,
        heartbeat,
        detach,
        close,
        nextGeneration: () => ++generation,
        negotiate,
    };
}
