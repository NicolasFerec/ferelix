import { mount } from "@vue/test-utils";
import { expect, it } from "vitest";
import DropdownSelect from "@/components/DropdownSelect.vue";
import PlaybackTrackOptions from "@/components/PlaybackTrackOptions.vue";
import PlayerControls from "@/components/player/PlayerControls.vue";
import TrackIcon from "@/components/player/TrackIcon.vue";
import { getSubtitleTrackLabel } from "@/services/playerUi";

const forced = {
    id: 1,
    stream_index: 4,
    title: "forced ca",
    language: "fre",
    is_forced: false,
    is_default: false,
    codec: "subrip",
    presentation: { language: "fr-CA", forced: true, full: false, sdh: false, commentary: false, extra: null },
};
const full = {
    ...forced,
    id: 2,
    stream_index: 5,
    title: "FR Full PGS",
    codec: "hdmv_pgs_subtitle",
    presentation: { ...forced.presentation, language: "fr", forced: false, full: true, sdh: true },
};

it("shows the resolved regional variant, type, accessibility and codec once", () => {
    const t = (key: string) => (key.endsWith("forced") ? "Forcés" : "Complets");
    expect(getSubtitleTrackLabel(forced, "fr", t)).toBe("Français (Canada) · Forcés · SRT");
    expect(getSubtitleTrackLabel(full, "fr", t)).toBe("Français · Complets · SDH · PGS");
});

it("uses the same labels and transcode warning in both menus", async () => {
    const tracks = [forced, full];
    const details = mount(PlaybackTrackOptions, {
        props: { file: { subtitle_tracks: tracks, default_subtitle_stream_index: 5 } as never, modelValue: {} },
    });
    const selection = details.findAllComponents(DropdownSelect)[2];
    const options = selection.props("options").slice(1);
    expect(options.map((o) => o.flag)).toEqual(["CA", "FR"]);
    expect(selection.get("img").attributes("src")).toContain("/fr.svg");
    expect(options.map((o) => o.requiresTranscode)).toEqual([false, true]);
    expect(selection.get('[role="img"]').attributes("title")).toBe("mediaDetail.track.transcode");
    const player = mount(PlayerControls, {
        props: {
            visible: true,
            isPlaying: true,
            displayCurrentTime: 0,
            duration: 500,
            volume: 1,
            isMuted: false,
            isFullscreen: false,
            progressPercent: 0,
            hoverTime: null,
            hoverPercent: 0,
            bufferedPercentages: [],
            subtitleTracks: tracks,
            selectedSubtitleTrack: forced,
            showSubtitleMenu: true,
        },
    });
    const buttons = player.findAll("fieldset button").slice(1);
    expect(buttons.map((b) => b.text())).toEqual(options.map((o) => o.label));
    expect(buttons[0].get("img").attributes("src")).toContain("/ca.svg");
    const trigger = player.get("button[aria-expanded=true]");
    expect(trigger.get("img").attributes("src")).toContain("/ca.svg");
    expect(trigger.getComponent(TrackIcon).props("kind")).toBe("subtitle");
    expect(player.find("fieldset button img").exists()).toBe(true);
    expect(player.findAll("fieldset button")[0].find("img").exists()).toBe(false);
    expect(buttons[0].find('[role="img"]').exists()).toBe(false);
    expect(buttons[1].get('[role="img"]').attributes("title")).toBe("mediaDetail.track.transcode");
    expect(trigger.text()).toBe(options[0].label);
    await player.setProps({ selectedSubtitleTrack: null });
    expect(trigger.text()).toBe("player.subtitle_off");
    expect(trigger.find("img").exists()).toBe(false);
    await buttons[0].trigger("click");
    expect(player.emitted("select-subtitle-track")).toEqual([[forced]]);
    details.unmount();
    player.unmount();
});
