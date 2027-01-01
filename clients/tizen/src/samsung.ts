import { discover } from "./discovery";
import tmdb from "../../web/public/assets/brand/tmdb-compact.svg";
import wordmark from "../../web/public/assets/brand/ferelix-wordmark.svg";
import type { TvRuntime } from "../../web/src/tv/runtime";
import { engine } from "./platform";
import { profile } from "./profile";
import { keyName } from "./remote";

export const samsung: TvRuntime = {
    name: "Samsung TV",
    native: true,
    discover,
    wordmark,
    tmdb,
    key: keyName,
    engine,
    profile,
    exit: () => window.tizen?.application.getCurrentApplication().exit(),
};
