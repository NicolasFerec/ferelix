import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { auth, type ItemCard, type MediaCardInfo } from "@/api/client";
import DropdownSelect from "@/components/DropdownSelect.vue";
import Poster from "@/components/ItemCard.vue";
import PlaybackPreferencesForm from "@/components/PlaybackPreferencesForm.vue";
import PlaybackTrackOptions from "@/components/PlaybackTrackOptions.vue";
import { continueWatching, fileProgress, fileResumePosition, remainingMinutes } from "@/services/cardState";
import { launchReady } from "@/tv/launch";
import tracks from "../../../../contracts/fixtures/tracks.json";
import lists from "../../../../contracts/scenarios/continue.json";
import launches from "../../../../contracts/scenarios/launch.json";
import settings from "../../../../contracts/scenarios/preferences.json";
import preferences from "../../../../contracts/scenarios/tracks.json";
import viewing from "../../../../contracts/scenarios/viewing.json";

it.each(viewing)("renders $name", (example) => {
    const active = example.projectedActive ?? example.active;
    const item = {
        id: 1,
        title: "Test",
        kind: example.links ? "episode" : "movie",
        availability: "available",
        position_seconds: example.position,
        duration_seconds: example.duration,
        remaining_seconds: active && example.end ? example.end - example.position : null,
        watched: example.watched,
        resume_active: active,
        progress_percent: example.percent,
        playable_file_id: 1,
    } as ItemCard;
    const card = mount(Poster, {
        props: { item, resumeRow: true },
        global: { stubs: { RouterLink: { template: "<a><slot/></a>" }, WatchStateMenu: true } },
    });
    const bar = card.find('[role="progressbar"]');
    expect(bar.exists()).toBe(example.percent > 0);
    if (bar.exists()) expect(Number(bar.attributes("aria-valuenow"))).toBe(example.percent);
    expect(card.find('[aria-label="mediaDetail.watched"]').exists()).toBe(example.watched);
    expect(remainingMinutes(item)).toBe(example.minutes);
    if (!example.links) {
        const file = { user_view: item, progress_percent: example.percent } as unknown as MediaCardInfo;
        expect(fileProgress(file)).toBe(example.percent);
        expect(fileResumePosition(file)).toBe(active ? example.position : 0);
    }
    card.unmount();
});

it.each(lists)("orders continue watching %#", ({ active, next, ids }) => {
    expect(continueWatching(active as ItemCard[], next as ItemCard[]).map((card) => card.id)).toEqual(ids);
});

it.each(preferences)("uses resolved $mode tracks", ({ audio, subtitle }) => {
    const file = {
        ...tracks,
        default_audio_stream_index: audio,
        default_subtitle_stream_index: subtitle < 0 ? null : subtitle,
    };
    const view = mount(PlaybackTrackOptions, { props: { file: file as never, modelValue: {} } });
    expect(view.findAllComponents(DropdownSelect).map((field) => field.props("modelValue"))).toEqual([
        null,
        audio,
        subtitle,
    ]);
    view.unmount();
});

it.each(settings)("paired playback defaults – $name", async ({ initial, changes, expected }) => {
    const patch = vi.spyOn(auth, "updatePlaybackPreferences").mockResolvedValue(expected as never);
    const form = mount(PlaybackPreferencesForm, { props: { user: initial as never, paired: true } });
    try {
        await form.get("#preferred-audio").setValue(expected.preferred_audio_language ?? "");
        await form.get("#subtitle-mode").setValue(expected.subtitle_mode);
        if (expected.subtitle_mode !== "off") {
            await form.get("#preferred-subtitle").setValue(expected.preferred_subtitle_language);
            await form.get("#prefer-sdh").setValue(expected.prefer_sdh);
        }
        await form.get('input[type="checkbox"]:not(#prefer-sdh)').setValue(expected.autoplay_next_episode);
        await form.get("form").trigger("submit");
        await flushPromises();
        expect(patch).toHaveBeenCalledWith(changes);
        expect(form.emitted("saved")).toEqual([[expected]]);
    } finally {
        patch.mockRestore();
        form.unmount();
    }
});

it.each(launches)("reveals the TV interface for $name", ({ login, loaded, failed, ready }) => {
    expect(launchReady(login, loaded, failed)).toBe(ready);
});
