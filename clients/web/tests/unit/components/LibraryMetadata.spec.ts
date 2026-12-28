import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, expect, it, vi } from "vitest";
import { libraries, settings } from "@/api/client";
import DirectoryBrowser from "@/components/DirectoryBrowser.vue";
import LibraryForm from "@/components/LibraryForm.vue";

vi.mock("@/api/client", () => ({
    settings: { getSettings: vi.fn() },
    libraries: { createLibrary: vi.fn(), updateLibrary: vi.fn() },
}));
beforeEach(() => vi.resetAllMocks());
it("saves per-library metadata settings with the library configuration", async () => {
    vi.mocked(settings.getSettings).mockResolvedValue({ library_watch_enabled: true } as never);
    vi.mocked(libraries.createLibrary).mockResolvedValue({ id: 1 } as never);
    const view = mount(LibraryForm, {
        global: {
            stubs: { ModalDialog: { template: "<div><slot/><slot name='footer'/></div>" }, DirectoryBrowser: true },
        },
    });
    await view.get("#library-name").setValue(" Anime ");
    await view.get("fieldset > button").trigger("click");
    view.getComponent(DirectoryBrowser).vm.$emit("select", "/media/anime");
    expect(view.find("#detect_intros").exists()).toBe(false);
    await view.get('input[value="tv_show"]').setValue();
    await view.get('input[name="library-icon"][value="star"]').setValue();
    await view.get("#detect_intros").setValue("true");
    await view.get("#detect_credits").setValue("false");
    expect(view.get("[aria-controls=library-metadata]").attributes("aria-expanded")).toBe("false");
    await view.get("[aria-controls=library-metadata]").trigger("click");
    expect(view.get("[aria-controls=library-metadata]").attributes("aria-expanded")).toBe("true");
    const language = view.get("#metadata-locale");
    expect(language.get("img").attributes("src")).toContain("/fr.svg");
    await language.trigger("click");
    await flushPromises();
    const options = Array.from(document.querySelectorAll<HTMLButtonElement>('[role="option"]'));
    for (const [region, country] of [
        ["be", "Belgium"],
        ["ca", "Canada"],
        ["ch", "Switzerland"],
    ]) {
        const option = options.find(
            (entry) => entry.textContent?.includes("French") && entry.textContent.includes(country),
        );
        expect(option?.querySelector("img")?.src).toContain(`/${region}.svg`);
    }
    options.find((entry) => entry.textContent?.includes("Japanese"))?.click();
    await flushPromises();
    expect(language.get("img").attributes("src")).toContain("/jp.svg");
    expect(view.find("#metadata-profile").exists()).toBe(false);
    expect(view.get("#metadata-refresh").element).toHaveProperty("value", "0");
    await view.get("#metadata-refresh").setValue("30");
    expect(view.find("#compact-stills").exists()).toBe(false);
    expect(view.get("#watch-enabled").element).toHaveProperty("checked", true);
    await view.get("#watch-enabled").setValue(false);
    await view.get("#export-nfo").setValue(true);
    await view.get("form").trigger("submit");
    await flushPromises();
    expect(libraries.createLibrary).toHaveBeenCalledWith({
        name: "Anime",
        path: "/media/anime",
        paths: ["/media/anime"],
        library_type: "tv_show",
        icon: "star",
        enabled: true,
        watch_enabled: false,
        detect_intros: true,
        detect_credits: false,
        metadata_locale: "ja-JP",
        metadata_export_nfo: true,
        metadata_refresh_days: 30,
    });
    expect(view.emitted("saved")).toHaveLength(1);
    view.unmount();
});

it("hides the library preference and leaves it untouched when monitoring is off globally", async () => {
    vi.mocked(settings.getSettings).mockResolvedValue({ library_watch_enabled: false } as never);
    const library = { id: 1, name: "Movies", path: "/movies", watch_enabled: true };
    vi.mocked(libraries.updateLibrary).mockResolvedValue(library as never);
    const view = mount(LibraryForm, {
        props: { library: library as never },
        global: {
            stubs: { ModalDialog: { template: "<div><slot/><slot name='footer'/></div>" }, DirectoryBrowser: true },
        },
    });
    await flushPromises();
    expect(view.find("#watch-enabled").exists()).toBe(false);
    await view.get("form").trigger("submit");
    expect(vi.mocked(libraries.updateLibrary).mock.calls[0][1].watch_enabled).toBeUndefined();
    view.unmount();
});

it("browses and removes folders independently and rejects overlapping folders", async () => {
    vi.mocked(settings.getSettings).mockResolvedValue({ library_watch_enabled: true } as never);
    const library = { id: 2, name: "Movies", path: "/films", paths: ["/films", "/archives"], watch_enabled: true };
    vi.mocked(libraries.updateLibrary).mockResolvedValue(library as never);
    const view = mount(LibraryForm, {
        props: { library: library as never },
        global: {
            stubs: {
                ModalDialog: { template: "<div><slot/><slot name='footer'/></div>" },
                DirectoryBrowser: {
                    props: ["initialPath"],
                    template: "<button id=\"pick\" @click=\"$emit('select', '/4K')\">Pick</button>",
                },
            },
        },
    });
    await flushPromises();
    expect(view.get("ul").text()).toContain("/archives");
    await view.get("li button").trigger("click");
    expect(view.getComponent(DirectoryBrowser).props("initialPath")).toBe("/films");
    view.getComponent(DirectoryBrowser).vm.$emit("select", "/archives/nested");
    await flushPromises();
    expect(view.get("[role=alert]").text()).toBe("libraries.pathOverlap");
    expect(view.get("ul").text()).toContain("/films");
    await view.get("fieldset > div button").trigger("click");
    await view.get("#pick").trigger("click");
    await view.get('[aria-label="libraries.removeFolder"]').trigger("click");
    await view.get("form").trigger("submit");
    expect(libraries.updateLibrary).toHaveBeenCalledWith(
        2,
        expect.objectContaining({ path: "/archives", paths: ["/archives", "/4K"] }),
    );
    expect(library.paths).toEqual(["/films", "/archives"]);
    view.unmount();
});

it("retains a custom locale and metadata options when saving with the section closed", async () => {
    vi.mocked(settings.getSettings).mockResolvedValue({ library_watch_enabled: true } as never);
    const library = {
        id: 8,
        name: "Shows",
        path: "/tv",
        metadata_locale: "is-IS",
        metadata_refresh_days: -1,
        metadata_export_nfo: true,
        watch_enabled: false,
    };
    const view = mount(LibraryForm, {
        props: { library: library as never },
        global: { stubs: { ModalDialog: { template: "<div><slot/><slot name='footer'/></div>" } } },
    });
    await flushPromises();
    expect(view.get("[aria-controls=library-metadata]").text()).toContain("Icelandic");
    await view.get("#enabled").setValue(false);
    await view.get("form").trigger("submit");
    expect(libraries.updateLibrary).toHaveBeenCalledWith(
        8,
        expect.objectContaining({
            enabled: false,
            watch_enabled: false,
            metadata_locale: "is-IS",
            metadata_export_nfo: true,
            metadata_refresh_days: -1,
        }),
    );
    view.unmount();
});
