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
