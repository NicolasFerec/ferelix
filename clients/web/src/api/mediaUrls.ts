export interface MediaAccess {
    sessionId: string;
    token: string;
}

export function playbackUrl(url: URL, access: MediaAccess): URL {
    url.searchParams.delete("api_key");
    url.searchParams.set("session_id", access.sessionId);
    url.searchParams.set("media_token", access.token);
    return url;
}

export function artworkUrl(server: string, value: string | null | undefined, token: string | null): URL | null {
    if (!value) return null;
    const url = new URL(value, server);
    if (url.origin === "https://image.tmdb.org" && url.pathname.startsWith("/t/p/")) return url;
    if (url.origin !== server) return null;
    if (token) url.searchParams.set("api_key", token);
    return url;
}

export function artwork(server: string, value: string | null | undefined, token: string | null) {
    const base = new URL(server);
    const url = artworkUrl(base.origin, value, token);
    if (url?.origin === base.origin && base.pathname !== "/" && url.pathname.startsWith("/api/v1/"))
        url.pathname = base.pathname + url.pathname;
    return url?.href;
}

export function scoped(server: string, path: string, session: string, token: string) {
    const url = new URL(path, server);
    const base = new URL(server);
    if (base.pathname !== "/" && url.pathname.startsWith("/api/v1/")) url.pathname = base.pathname + url.pathname;
    if (
        url.origin !== base.origin ||
        !url.pathname.startsWith((base.pathname === "/" ? "" : base.pathname) + "/api/v1/") ||
        !session ||
        !token
    )
        throw Error("Invalid media URL");
    return playbackUrl(url, { sessionId: session, token }).href;
}
