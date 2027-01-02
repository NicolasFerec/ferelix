import { mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { createI18n } from "vue-i18n";
import TrackFlag from "@/components/TrackFlag.vue";
import web from "@/i18n/locales/fr.json";
import fr from "@/tv/fr.json";
import Player from "@/tv/Player.vue";
import source from "../../../../../contracts/fixtures/player.json";
import tracks from "../../../../../contracts/fixtures/tracks.json";

vi.mock("@/tv/navigation", () => ({ focus: vi.fn(), restore: vi.fn() }));

vi.mock("@/tv/playback", () => ({
    playback: () => ({
        file: { value: { ...tracks, duration: 120, width: 1920, height: 1080 } },
        state: {
            paused: true,
            method: "Transcode",
            position: 42,
            height: 0,
            heights: source.AvailableResolutions.filter((r) => !r.is_original).map((r) => r.height),
            audio: source.AudioStreamIndex,
            sub: source.SubtitleStreamIndex,
        },
        close: vi.fn(),
    }),
}));

it("keeps the active TV controls and original resolution menu aligned with the Web player", async () => {
    const i18n = createI18n({ legacy: false, locale: "fr", messages: { fr: { ...fr, web } } });
    const player = mount(Player, {
        global: { plugins: [i18n] },
        props: { id: 9, file: 9, position: 0, title: "Test", episode: false },
    });
    try {
        await player.vm.$nextTick();
        const bar = player.get(".transport");
        expect(bar.findAllComponents(TrackFlag).map((flag) => flag.props("region"))).toEqual(["GB", "FR"]);
        expect(bar.find('[aria-label="Arrêter"]').exists()).toBe(false);
        const quality = bar.findAll("button").find((button) => button.text() === "Originale");
        expect(quality).toBeDefined();
        const video = player.get("video");
        Object.defineProperties(video.element, { videoWidth: { value: 1280 }, videoHeight: { value: 720 } });
        await video.trigger("resize");
        expect(quality!.text()).toBe("1280x720");
        await quality!.trigger("click");
        expect(player.get(".choices").text()).toMatch(/Originale.*720p/);
        expect(player.get(".choices").text()).not.toMatch(/auto/i);
    } finally {
        player.unmount();
    }
});
