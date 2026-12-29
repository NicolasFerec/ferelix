/**
 * Vitest global test setup
 */
import { config } from "@vue/test-utils";
import { createI18n } from "vue-i18n";
import en from "@/i18n/locales/en.json";
import fr from "@/i18n/locales/fr.json";

// Most tests assert stable keys. Render translated text for copy and formatting
// checks only, after vue-i18n has resolved and compiled the actual messages.
const translatedKeys = new Set([
    "activity.season",
    "activity.episode",
    "player.seekDistance",
    "home.remainingMinutes",
    "settings.libraryScanner.autoWorkers",
    "jobs.inTime",
    "jobs.dailyAt",
    "jobs.everyMinute",
    "jobs.everyHour",
    "jobs.everyDay",
    "jobs.everyMinutes",
    "jobs.everyInterval",
    "items.tmdbVotes",
    "library.memberCount",
    "discovery.resultsFor",
    "metadata.directedBy",
    "recommendationRows.filterCriteriaPlaceholder",
    "player.originalQuality",
    "player.play",
    "player.pause",
    "player.stop",
    "player.mute",
    "player.unmute",
]);

// Use the application catalogues so missing translations remain visible in tests.
const i18n = createI18n({
    legacy: false,
    locale: "en",
    fallbackLocale: "en",
    messages: { en, fr },
    postTranslation: (message, key) =>
        translatedKeys.has(key) || key.startsWith("mediaDetail.duration.") || /^(common|auth|nav|reader)\./.test(key)
            ? message
            : key,
});

// Configure global plugins for Vue Test Utils
config.global.plugins = [i18n];

// Mock window.matchMedia
Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: (query: string) => ({
        matches: false,
        media: query,
        onchange: null,
        addListener: () => {},
        removeListener: () => {},
        addEventListener: () => {},
        removeEventListener: () => {},
        dispatchEvent: () => false,
    }),
});

// Mock ResizeObserver
global.ResizeObserver = class ResizeObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
};

// Mock IntersectionObserver
global.IntersectionObserver = class IntersectionObserver {
    readonly root: Element | null = null;
    readonly rootMargin: string = "";
    readonly thresholds: readonly number[] = [];

    observe() {}
    unobserve() {}
    disconnect() {}
    takeRecords(): IntersectionObserverEntry[] {
        return [];
    }
};

// Mock localStorage
const localStorageMock = {
    getItem: (_key: string) => null,
    setItem: (_key: string, _value: string) => {},
    removeItem: (_key: string) => {},
    clear: () => {},
    length: 0,
    key: (_index: number) => null,
};
Object.defineProperty(window, "localStorage", { value: localStorageMock });

// Mock sessionStorage
Object.defineProperty(window, "sessionStorage", { value: localStorageMock });
