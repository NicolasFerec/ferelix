import { mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import PlayerSkip from "@/components/player/PlayerSkip.vue";

function player(intro: "auto" | "ask" | "off", automatic = true) {
    return mount(PlayerSkip, {
        props: {
            info: {
                MediaSegments: [{ kind: "intro", start_ms: 10000, end_ms: 40000, automatic }],
                SkipPreferences: { intro, credits: "ask" },
            },
            position: 11,
            hidden: false,
            playing: true,
        },
        global: { mocks: { $t: (key: string) => key } },
    });
}
describe("Skipping", () => {
    it("restores absolute position and suppresses repeat automation", async () => {
        const view = player("auto");
        expect(view.emitted("seek")).toEqual([[40]]);
        await view.setProps({ position: 40 });
        await view.get("button").trigger("click");
        await view.setProps({ position: 11 });
        expect(view.emitted("seek")).toEqual([[40], [11]]);
        view.unmount();
    });
    it("falls back to a button, expires undo, respects hidden and off", async () => {
        vi.useFakeTimers();
        try {
            const view = player("auto", false);
            expect(view.emitted("seek")).toBeUndefined();
            await view.get("button").trigger("click");
            await view.setProps({ position: 40 });
            expect(view.find("button").exists()).toBe(true);
            await vi.advanceTimersByTimeAsync(5000);
            expect(view.find("button").exists()).toBe(false);
            await view.setProps({ position: 12, hidden: true });
            expect(view.find("button").exists()).toBe(false);
            expect(player("off").find("button").exists()).toBe(false);
            view.unmount();
        } finally {
            vi.useRealTimers();
        }
    });
});
