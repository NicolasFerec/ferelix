import { createServer } from "node:http";
import { PNG } from "pngjs";
import library from "../../../../contracts/fixtures/catalogue.json" with { type: "json" };
import player from "../../../../contracts/fixtures/player.json" with { type: "json" };
import tracks from "../../../../contracts/fixtures/tracks.json" with { type: "json" };
import preferences from "../../../../contracts/scenarios/preferences.json" with { type: "json" };

export const grant = {
    session_id: "offline",
    access_token: "offline",
    refresh_token: "offline",
    scope: "viewer",
    user: { id: 1, username: "Alex", language: "en", is_admin: false },
};
const cards = library.map((entry) => ({
    kind: "movie",
    availability: "available",
    metadata_status: "ready",
    hierarchy_complete: true,
    watched: false,
    in_watchlist: false,
    state_revision: 0,
    progress_percent: 0,
    resume_active: false,
    position_seconds: 0,
    duration_seconds: 6000,
    playable_file_id: entry.kind === "series" ? null : entry.id,
    poster_url: `/api/v1/items/${entry.id}/images/poster?v=1`,
    credits: [],
    collections: [],
    genres: [{ name: "Drama" }],
    ...entry,
}));
const [movie, series] = cards;
export const episode = { ...cards[9], series_preview: series };

// Original geometric test patterns. Distinct palettes make wrong image reuse visible.
const patterns = new Map();
function pattern(id, wide) {
    const key = id * 2 + Number(wide);
    if (patterns.has(key)) return patterns.get(key);
    const width = wide ? 800 : 300,
        height = 450;
    const image = new PNG({ width, height });
    const sky = [
        [57, 103, 170],
        [13, 162, 165],
        [243, 119, 68],
        [117, 91, 157],
        [77, 158, 121],
        [209, 89, 99],
        [81, 76, 168],
        [202, 159, 94],
    ][(id - 1) % 8];
    for (let y = 0; y < height; y++) {
        for (let x = 0; x < width; x++) {
            const u = x / width,
                v = y / height;
            let rgb = sky.map((c) => c * (0.46 + v));
            if (Math.hypot((u - 0.25 - (id % 4) * 0.14) * width, (v - 0.41) * height) < 70) rgb = [255, 218, 153];
            for (let k = 0; k < 4; k++) {
                const ridge = 0.5 + 0.13 * k + 0.09 * Math.cos(8 * u + id * k) + 0.04 * Math.sin(13 * u + id);
                if (v > ridge) rgb = sky.map((c) => 10 + c * (0.6 - 0.18 * k));
            }
            image.data.set([...rgb, 255], (y * width + x) * 4);
        }
    }
    const result = PNG.sync.write(image);
    patterns.set(key, result);
    return result;
}

function response(path, query, state) {
    switch (path) {
        case "auth/refresh":
            return grant;
        case "users/me":
        case "users/me/identity":
            return grant.user;
        case "users/me/playback":
            return state.playback;
        case "profile/skipping":
            return { intro: "ask", credits: "ask" };
        case "libraries":
            return [{ id: 1, name: "Cinema", library_type: "movie" }];
        case "items/resume":
            return [movie];
        case "items/next-up":
            return [episode];
        case "homepage/rows":
            return [
                {
                    name: "Spotlight",
                    display_name: "Spotlight",
                    playlist_id: 1,
                    library_id: 1,
                    items: cards.slice(1, 8),
                },
            ];
        case "items":
            return query.has("parent_id")
                ? cards.slice(8)
                : cards.slice(0, 8).filter((c) => c.title.toLowerCase().includes(query.get("q")?.toLowerCase() ?? ""));
        case "setup/status":
            return { setup_complete: true };
        case "auth/pairing/start":
            return { code: "12345678", secret: "fixture" };
        case "auth/pairing/poll":
        case "auth/pairing/cancel":
            return null;
        case "playback-sessions":
            return { id: "s", media_access_token: "offline" };
        case "playback-info/9":
            return { MediaSources: [player] };
        case "start-stream/9":
            return { url: "/api/v1/stream/9" };
        case "playback-sessions/s/heartbeat":
            return { session: { status: "active" } };
        case "items/9/continuation":
        case "items/2/continuation":
            return { status: "ready", media_file_id: episode.id, item: episode, position_seconds: 0 };
        case "users/me/followed":
            return {
                titles:
                    query.get("limit") === "0"
                        ? []
                        : [
                              {
                                  kind: "movie",
                                  title: cards[4].title,
                                  tmdb_id: 501,
                                  item_id: 5,
                                  item: cards[4],
                                  new_arrival: state.fresh,
                              },
                          ],
                arrivals: Number(state.fresh),
                has_more: false,
            };
        case "users/me/watchlist-page":
            return {
                available: response("users/me/followed", query, state).titles.map((card) => ({ card })),
                unavailable: [],
                has_more: false,
            };
        case "discovery/search":
            return { results: [], has_more: false, offline: false };
        case "users/me/watchlist":
            return [];
    }
    const [resource, id, extra] = path.split("/");
    const card = cards.find((c) => c.id === Number(id));
    if (card && !extra) {
        if (resource === "items") return { ...card, backdrop_url: `/api/v1/items/${card.id}/images/backdrop` };
        if (resource === "media")
            return {
                ...tracks,
                id: card.id,
                file_name: "test.mkv",
                duration: card.duration_seconds,
                video_tracks: [{ codec: "h264", stream_index: 0, width: 1920, height: 1080 }],
                default_video_stream_index: 0,
                default_audio_stream_index: 1,
            };
    }
    return [];
}

export const fixtureState = () => ({ fresh: true, playback: { ...preferences[0].initial } });

export function fixtureServer(state = fixtureState()) {
    return createServer(async (req, res) => {
        const { pathname, searchParams } = new URL(req.url, "http://localhost");
        if (pathname === "/api/v1/setup/status" && state.beforeSetup) await state.beforeSetup;
        if (req.method === "PUT" && pathname === "/api/v1/users/me/followed/movie/501/seen") state.fresh = false;
        if (req.method === "PATCH" && pathname === "/api/v1/users/me/playback") {
            let body = "";
            for await (const chunk of req) body += chunk;
            Object.assign(state.playback, JSON.parse(body));
        }
        const match = pathname.match(/^\/api\/v1\/items\/(\d+)\/images\/(poster|backdrop)$/);
        if (match) {
            res.setHeader("Content-Type", "image/png");
            res.end(pattern(Number(match[1]), match[2] === "backdrop" || Number(match[1]) >= 9));
        } else {
            res.setHeader("Content-Type", "application/json");
            res.end(JSON.stringify(response(pathname.replace(/^\/api\/v1\//, ""), searchParams, state)));
        }
    });
}
