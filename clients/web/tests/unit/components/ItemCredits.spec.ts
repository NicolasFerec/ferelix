import { mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import ItemCredits from "@/components/ItemCredits.vue";
import { directorNames } from "@/services/mediaDisplay";

vi.mock("@/api/client", () => ({ items: { artworkUrl: (path: string) => path } }));

const actor = {
    source: "tmdb",
    id: 8,
    name: "Ada",
    role: "The Captain",
    portrait_url: "/api/v1/items/3/portraits/photo",
};

it("groups multiple roles under one portrait and hides the technical crew", async () => {
    const view = mount(ItemCredits, {
        global: { stubs: { RouterLink: { template: "<a><slot/></a>" } } },
        props: {
            credits: [
                actor,
                { ...actor, role: "Narrator" },
                actor,
                { ...actor, role: "Director", group: "crew", department: "Directing" },
                { name: "Ben", character: "Ranger" },
            ],
        },
    });
    expect(view.get("section").text()).toContain("The Captain · Narrator");
    expect(view.get("section").text()).toContain("Ranger");
    expect(view.get("section").text()).not.toContain("Director");
    expect(view.find("details").exists()).toBe(false);
    expect(view.findAll("img")).toHaveLength(1);
    expect(view.get("img").attributes("loading")).toBe("lazy");
    expect(view.get("img").classes()).toContain("object-contain");
    expect(view.get("img").element.parentElement?.classList).toContain("rounded-sm");
    await view.get("img").trigger("error");
    expect(view.find("img").exists()).toBe(false);
    expect(view.get("section").text()).toContain("Ada");
    view.unmount();
});

it("keeps all cast members and never loads an external image URL from editable credits", () => {
    const credits = Array.from({ length: 30 }, (_, id) => ({
        ...actor,
        id,
        name: `Actor ${id}`,
        portrait_url: "https://other.invalid/img.jpg",
    }));
    const view = mount(ItemCredits, {
        global: { stubs: { RouterLink: { template: "<a><slot/></a>" } } },
        props: { credits },
    });
    expect(view.findAll("h3")).toHaveLength(30);
    expect(view.find("img").exists()).toBe(false);
    expect(view.find("details").exists()).toBe(false);
    view.unmount();
});

it("lists each director once, excluding assistant directors and characters named Director", () => {
    expect(
        directorNames([
            { name: "Lana", role: "Director", department: "Directing" },
            { name: "Lilly", job: "Director" },
            { name: "Lana", role: "Director" },
            { name: "Other", role: "First Assistant Director" },
            { name: "Actor", role: "Director", group: "cast" },
        ]),
    ).toEqual(["Lana", "Lilly"]);
    expect(directorNames([])).toEqual([]);
});
