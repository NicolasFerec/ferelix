import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, expect, it, vi } from "vitest";
import { defineComponent } from "vue";
import { type ItemCard, type ItemDetail, items } from "@/api/client";
import CataloguePreview from "@/components/CataloguePreview.vue";
import { provideCataloguePreview, usePreviewCard } from "@/composables/useCataloguePreview";

vi.mock("@/api/client", () => ({
    items: { get: vi.fn(), continuation: vi.fn(), artworkUrl: (path?: string) => path },
}));
vi.mock("vue-router", () => ({ useRoute: () => ({ fullPath: "/library/1" }) }));

const film = {
    id: 7,
    kind: "movie",
    title: "Orbite",
    availability: "available",
    playable_file_id: 18,
    resume_active: true,
    position_seconds: 45,
} as ItemCard;
const series = { id: 8, kind: "series", title: "Rivages", availability: "available" } as ItemCard;
const global = {
    stubs: { RouterLink: { name: "RouterLink", props: ["to"], template: "<a><slot /></a>" }, TrailerButton: true },
};

afterEach(() => {
    vi.resetAllMocks();
    vi.unstubAllGlobals();
    vi.useRealTimers();
});

it("resumes the selected title and ignores a late response when switching to a series", async () => {
    let finish!: (item: ItemDetail) => void;
    vi.mocked(items.get)
        .mockReturnValueOnce(
            new Promise((resolve) => {
                finish = resolve;
            }),
        )
        .mockResolvedValueOnce({ ...series, overview: "Au bord du lac", trailer: { media_file_id: 3 } } as ItemDetail);
    vi.mocked(items.continuation).mockResolvedValueOnce({
        status: "ready",
        item: { id: 9, kind: "episode" },
        media_file_id: 27,
        position_seconds: 70,
    } as Awaited<ReturnType<typeof items.continuation>>);
    const view = mount(CataloguePreview, { props: { card: film }, global });
    const destination = () => view.getComponent({ name: "RouterLink" }).props("to");
    expect(destination()).toMatchObject({
        params: { id: "18" },
        query: { position: "45", item: "7", returnTo: "/library/1" },
    });
    await view.setProps({ card: series });
    finish({ ...film, overview: "Obsolete" } as ItemDetail);
    await flushPromises();
    expect(view.text()).toContain("Au bord du lac");
    expect(view.text()).not.toContain("Obsolete");
    expect(view.find("trailer-button-stub").exists()).toBe(true);
    expect(destination()).toMatchObject({ params: { id: "27" }, query: { position: "70", item: "9" } });
    view.unmount();
});

it("keeps the first card until focus settles and disables the preview on touch layouts", async () => {
    vi.useFakeTimers();
    const media = new EventTarget() as EventTarget & { matches: boolean };
    media.matches = true;
    vi.stubGlobal("matchMedia", () => media);
    const Tile = defineComponent({
        setup: () => ({ handlers: usePreviewCard(() => series) }),
        template: '<button v-bind="handlers" />',
    });
    const view = mount(
        defineComponent({
            components: { Tile },
            setup: () => ({ card: provideCataloguePreview(() => [film, series]) }),
            template: "<Tile/><span>{{card?.title}}</span>",
        }),
    );
    await view.get("button").trigger("pointerenter");
    await view.get("button").trigger("pointerleave");
    await vi.advanceTimersByTimeAsync(200);
    expect(view.text()).toBe(film.title);
    await view.get("button").trigger("focusin");
    await vi.advanceTimersByTimeAsync(200);
    expect(view.text()).toBe(series.title);
    media.matches = false;
    media.dispatchEvent(new Event("change"));
    await view.vm.$nextTick();
    expect(view.text()).toBe("");
    view.unmount();
});
