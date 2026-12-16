import { mount } from "@vue/test-utils";
import { expect, it } from "vitest";
import TrailerButton from "@/components/TrailerButton.vue";

const trailer = { site: "Vimeo", url: "https://vimeo.com/123", embed_url: "https://player.vimeo.com/video/123" };

it("loads the hosted player only on request and unloads it on close", async () => {
    const view = mount(TrailerButton, {
        props: { title: "Test", trailer },
        global: { stubs: { ModalDialog: { template: '<div><slot/><button class="dismiss" @click="$emit(\'close\')"/></div>' } } },
    });
    expect(view.find("iframe").exists()).toBe(false);
    await view.get("button").trigger("click");
    expect(view.get("iframe").attributes("src")).toBe(trailer.embed_url);
    expect(view.get("a").attributes("href")).toBe(trailer.url);
    await view.get(".dismiss").trigger("click");
    expect(view.find("iframe").exists()).toBe(false);
    view.unmount();
});

it("supports an external-only provider", () => {
    const view = mount(TrailerButton, { props: { title: "Test", trailer: { ...trailer, embed_url: null } } });
    expect(view.get("a").attributes("href")).toBe(trailer.url);
    expect(view.find("iframe").exists()).toBe(false);
    view.unmount();
});
