import type { ItemCard } from "@/api/client";

export function isPlaybackContainer(item: ItemCard | null) {
    return !!item && ["series", "season", "collection"].includes(item.kind);
}

export function playbackLabel(item: ItemCard | null, target: ItemCard | null = item) {
    if (target?.resume_active) return "mediaDetail.resume";
    return item?.watched_member_count || item?.watched_episode_count ? "items.continue" : "mediaDetail.play";
}

export function posterPlayback(fileId: number, itemId?: number | null, returnTo?: string, position?: number) {
    return {
        name: "player",
        params: { id: String(fileId) },
        query: {
            ...(itemId ? { item: String(itemId) } : {}),
            ...(position != null ? { position: String(position) } : {}),
            ...(returnTo ? { returnTo } : {}),
        },
    };
}

type Continuation = import("@/api/types").components["schemas"]["ContinuationResponse"];
export function playableNext(result?: Continuation | null) {
    if (result?.status !== "ready" || !result.item) return null;
    const file = result.media_file_id ?? result.item.playable_file_id;
    return file ? { ...result, media_file_id: file } : null;
}
export function playableItem(item: ItemCard | null, continuation?: Continuation | null) {
    if (isPlaybackContainer(item)) return playableNext(continuation)?.item ?? null;
    return item?.availability === "available" && item.playable_file_id && !item.remote ? item : null;
}
export function playbackPosition(item?: ItemCard | null, continuation?: Continuation | null) {
    return (
        playableNext(continuation)?.position_seconds ??
        (item?.resume_active === false ? 0 : (item?.position_seconds ?? 0))
    );
}
