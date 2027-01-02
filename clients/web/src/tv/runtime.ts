import type { LocalServer } from "../services/lanDiscovery";
import type { Schema } from "./media";

export type FileInfo = Schema["MediaFileSchema"];
export interface Events {
    time(seconds: number): void;
    end(): void;
    error(): void;
    buffering(waiting: boolean): void;
    bufferProgress?(percent: number): void;
    bufferedUntil?(seconds: number): void;
}
export interface TvRuntime {
    discover?(signal: AbortSignal, found: (server: LocalServer) => void): Promise<boolean>;
    name: string;
    native: boolean;
    wordmark: string;
    tmdb: string;
    key(event: KeyboardEvent): string;
    exit(): void;
    engine(video: HTMLVideoElement): {
        open(url: string, at: number, paused: boolean, events: Events, hls: boolean): void;
        pause(value: boolean): void;
        close(): void;
    };
    profile(file: FileInfo, audio: number, sub: number, height: number, fallback: boolean): object | Promise<object>;
}

// One runtime per application, selected by its entry point before mounting Vue.
export let runtime: TvRuntime;
export function configure(adapter: TvRuntime) {
    runtime = adapter;
}
export const television = () =>
    !!runtime || (location.pathname === "/" && new URLSearchParams(location.search).get("mode") === "tv");
