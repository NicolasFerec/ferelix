import { mount } from "@vue/test-utils";
import { expect, it } from "vitest";
import HorizontalRow from "@/components/HorizontalRow.vue";

it("keeps the first card's snap position at the left edge of the row", async () => {
    const view = mount(HorizontalRow, {
        global: { stubs: { RouterLink: true } },
        props: { displayName: "Films", count: 8 },
        slots: { default: '<div class="snap-start">Matrix</div>' },
    });
    const row = view.get(".snap-x");
    // jsdom does not perform scroll snapping. The snap inset must match the card gutter.
    const gutter = row.classes().find((name) => name.startsWith("px-"));
    expect(row.classes()).toContain(`scroll-${gutter}`);
    Object.defineProperties(row.element, { clientWidth: { value: 500 }, scrollWidth: { value: 1200 } });
    await row.trigger("scroll");
    const [previous, next] = view.findAll("button");
    expect(previous.element.disabled).toBe(true);
    expect(next.element.disabled).toBe(false);
    row.element.scrollLeft = 700;
    await row.trigger("scroll");
    expect(previous.element.disabled).toBe(false);
    expect(next.element.disabled).toBe(true);
    view.unmount();
});
