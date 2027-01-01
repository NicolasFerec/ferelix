import { engine, profile } from "./htmlVideo";
import type { TvRuntime } from "./runtime";
export const browser: TvRuntime = {
    name: "Web TV",
    native: false,
    wordmark: "/assets/brand/ferelix-wordmark.svg",
    tmdb: "/assets/brand/tmdb-compact.svg",
    engine,
    profile,
    key: (event) => event.key,
    exit: () => location.assign("/"),
};
