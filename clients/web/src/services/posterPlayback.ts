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
