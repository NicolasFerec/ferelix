import { mount } from "@vue/test-utils";
import { expect, it } from "vitest";
import DropdownChevron from "@/components/DropdownChevron.vue";
import DropdownSelect from "@/components/DropdownSelect.vue";
import PlaybackTrackOptions from "@/components/PlaybackTrackOptions.vue";
import PlayerControls from "@/components/player/PlayerControls.vue";
import TrackIcon from "@/components/player/TrackIcon.vue";
import { getAudioTrackLabel } from "@/services/playerUi";

const tracks = [
    {
        id: 1,
        stream_index: 1,
        language: "fre",
        effective_language: "fr",
        title: "Français VFF AC3 5.1",
        display_title: "VFF AC3 5.1",
        channels: 6,
        codec: "ac3",
        bitrate: 640000,
        sample_rate: 48000,
    },
    {
        id: 2,
        stream_index: 2,
        language: "fre",
        effective_language: "en",
        title: "English DTS 5.1",
        display_title: "DTS 5.1",
        channels: 6,
        codec: "dts",
        bitrate: 1536000,
        sample_rate: 48000,
    },
];

it("localizes the language and numbers and preserves edition and commentary information", () => {
    expect(getAudioTrackLabel(tracks[0], "fr", "")).toBe("Français (VFF) · AC3 5.1 · 640 Kbps · 48 kHz");
    expect(getAudioTrackLabel(tracks[1], "fr", "")).toBe("Anglais · DTS 5.1 · 1,54 Mbps · 48 kHz");
    expect(getAudioTrackLabel({ ...tracks[1], display_title: "Commentary DTS 5.1" }, "en", "")).toBe(
        "English · Commentary · DTS 5.1 · 1.54 Mbps · 48 kHz",
    );
    expect(getAudioTrackLabel({ id: 1, stream_index: 1 }, "fr", "Piste audio 1")).toBe("Piste audio 1");
});

it("shows the shared chevron only for selectable tracks and follows the menu state", async () => {
    const details = mount(PlaybackTrackOptions, {
        props: { file: { audio_tracks: tracks } as never, modelValue: {} },
    });
    const [video, audio] = details.findAllComponents(DropdownSelect);
    expect(video.findComponent(DropdownChevron).exists()).toBe(false);
    const chevron = audio.getComponent(DropdownChevron);
    expect(chevron.props("open")).toBe(false);
    await audio.get("button").trigger("click");
    expect(chevron.props("open")).toBe(true);
    await audio.get("button").trigger("click");
    expect(chevron.props("open")).toBe(false);
    details.unmount();
});

it("uses identical labels in file details and in the player while keeping the selected stream", async () => {
    const details = mount(PlaybackTrackOptions, {
        props: { file: { audio_tracks: tracks, default_audio_stream_index: 2 } as never, modelValue: {} },
    });
    const selection = details.findAllComponents(DropdownSelect)[1];
    const labels = selection.props("options").map((option) => option.label);
    expect(labels).toEqual(["French (VFF) · AC3 5.1 · 640 Kbps · 48 kHz", "English · DTS 5.1 · 1.54 Mbps · 48 kHz"]);
    expect(selection.props("modelValue")).toBe(2);
    expect(selection.get("img").attributes("src")).toContain("/gb.svg");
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
            audioTracks: tracks,
            selectedAudioTrack: tracks[1],
            showAudioMenu: true,
        },
    });
    const buttons = player.findAll("fieldset button");
    expect(buttons.map((b) => b.text())).toEqual(labels);
    expect(buttons[0].get("img").attributes("src")).toContain("/fr.svg");
    const trigger = player.get("button[aria-expanded=true]");
    expect(trigger.get("img").attributes("src")).toContain("/gb.svg");
    expect(trigger.getComponent(TrackIcon).props("kind")).toBe("audio");
    expect(trigger.text()).toBe("English · DTS 5.1");
    await player.setProps({ selectedAudioTrack: tracks[0] });
    expect(trigger.text()).toBe("French (VFF) · AC3 5.1");
    expect(trigger.get("img").attributes("src")).toContain("/fr.svg");
    await buttons[0].trigger("click");
    expect(player.emitted("select-audio-track")).toEqual([[tracks[0]]]);
    player.unmount();
    details.unmount();
});

it("keeps HDR and immersive badges attached to their own stream", async () => {
    const file = {
        video_tracks: [
            { stream_index: 0, codec: "hevc", technologies: ["Dolby Vision", "HDR10+"], color_transfer: "smpte2084" },
        ],
        audio_tracks: [
            { ...tracks[0], codec: "eac3", display_title: "VFF", technologies: ["Dolby Atmos"] },
            { ...tracks[1], technologies: ["DTS:X"] },
        ],
        default_video_stream_index: 0,
        default_audio_stream_index: 1,
    };
    const details = mount(PlaybackTrackOptions, { props: { file: file as never, modelValue: {} } });
    expect(details.find('#video-stream [aria-label="Dolby Vision"]').exists()).toBe(true);
    expect(details.find('#video-stream [aria-label="HDR10+"]').exists()).toBe(true);
    expect(details.get("#video-stream").text()).not.toContain(" · HDR");
    expect(details.find('#audio-stream [aria-label="Dolby Atmos"]').exists()).toBe(true);
    expect(details.get("#audio-stream").text()).toMatch(/French \(VFF\)\s*ATMOS · EAC3/);
    await details.setProps({ modelValue: { audio: 2 } });
    expect(details.find('[aria-label="Dolby Atmos"]').exists()).toBe(false);
    expect(details.find('#audio-stream [aria-label="DTS:X"]').exists()).toBe(true);
    expect(details.get("#audio-stream").text()).toMatch(/English\s*DTS:X · DTS 5\.1/);
    details.unmount();
});
