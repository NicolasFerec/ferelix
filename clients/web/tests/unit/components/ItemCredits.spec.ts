import { mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import ItemCredits from "@/components/ItemCredits.vue";

vi.mock("@/api/client", () => ({ items: { artworkUrl: (path: string) => path } }));

const actor = {
    source: "tmdb",
    id: 8,
    name: "Ada",
    role: "The Captain",
    portrait_url: "/api/v1/items/3/portraits/photo",
};

it("groups multiple roles under one portrait and separates crew", async () => {
    const view = mount(ItemCredits, {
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
    expect(view.get("details").text()).toContain("Director");
    expect(view.findAll("img")).toHaveLength(1);
    expect(view.get("img").attributes("loading")).toBe("lazy");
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
    const view = mount(ItemCredits, { props: { credits } });
    expect(view.findAll("h3")).toHaveLength(30);
    expect(view.find("img").exists()).toBe(false);
    expect(view.find("details").exists()).toBe(false);
    view.unmount();
});
