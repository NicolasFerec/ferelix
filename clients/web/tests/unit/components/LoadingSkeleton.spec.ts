import { mount } from "@vue/test-utils";
import { expect, it } from "vitest";
import LoadingSkeleton from "@/components/LoadingSkeleton.vue";

it("keeps the shelf heading and card gutters even when scrolling arrows are absent", () => {
    const view = mount(LoadingSkeleton, { props: { layout: "rows" } });
    expect(view.findAll(".shelf-heading")).toHaveLength(2);
    expect(view.findAll(".shelf-strip")).toHaveLength(2);
    expect(view.get(".shelf-strip").classes()).toEqual(expect.arrayContaining(["-mx-1", "px-1"]));
    expect(view.find("button, a, [tabindex]").exists()).toBe(false);
    expect(view.attributes("role")).toBe("status");
});

it("reserves the right poster shape for an episode, a movie and a person", async () => {
    const view = mount(LoadingSkeleton, { props: { layout: "detail", kind: "episode" } });
    expect(view.get(".detail-intro .detail-poster").classes()).toContain("aspect-2/3");
    await view.setProps({ kind: "movie" });
    expect(view.get(".detail-poster").classes()).toContain("aspect-2/3");
    await view.setProps({ layout: "person" });
    expect(view.find(".detail-poster").exists()).toBe(false);
    expect(view.find(".person-intro .person-portrait").exists()).toBe(true);
    expect(view.find(".shelf-heading").exists()).toBe(true);
});

it("uses the virtual grid's measured row height and only the remaining cards", async () => {
    const view = mount(LoadingSkeleton, { props: { count: 3, rowHeight: 318.25, caption: true } });
    const grid = view.get<HTMLElement>(".poster-grid");
    expect(grid.element.style.gridAutoRows).toBe("318.25px");
    expect(grid.classes()).not.toContain("episode-grid");
    expect(grid.element.children).toHaveLength(3);
    const card = grid.element.children[0];
    const withCaption = card.childElementCount;
    await view.setProps({ caption: false });
    expect(card.childElementCount).toBe(withCaption - 1);
    await view.setProps({ kind: "episode" });
    expect(grid.classes()).toContain("episode-grid");
    expect(card.childElementCount).toBe(withCaption);
    expect(view.findAll(".aspect-video")).toHaveLength(3);
});
