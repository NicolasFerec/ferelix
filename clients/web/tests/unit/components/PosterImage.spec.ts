import { mount } from "@vue/test-utils";
import { expect, it } from "vitest";
import PosterImage from "@/components/PosterImage.vue";

it("replaces missing and broken images and recovers when the card is reused", async () => {
    const view = mount(PosterImage);
    expect(view.get("svg").attributes("aria-hidden")).toBe("true");
    await view.setProps({ src: "/broken.jpg" });
    expect(view.get("img").attributes("loading")).toBe("lazy");
    await view.get("img").trigger("error");
    expect(view.find("img").exists()).toBe(false);
    expect(view.find("svg").exists()).toBe(true);
    await view.setProps({ src: "/new.jpg" });
    expect(view.get("img").attributes("src")).toBe("/new.jpg");
    expect(view.find("svg").exists()).toBe(false);
});

it("offers small authenticated posters only for local catalogue cards", async () => {
    const src = "/api/v1/items/3/images/poster?v=abc&api_key=xyz";
    const view = mount(PosterImage, { props: { src } });
    expect(view.get("img").attributes("srcset")).toBe(`${src}&card=true 300w, ${src} 780w`);
    expect(view.get("img").attributes("src")).toBe(src);
    await view.setProps({ eager: true });
    expect(view.get("img").attributes("srcset")).toBeUndefined();
    for (const other of ["https://image.tmdb.org/t/p/w500/demo.jpg", src.replace("poster", "still")]) {
        await view.setProps({ eager: false, src: other });
        expect(view.get("img").attributes("srcset")).toBeUndefined();
    }
});

it("retains a loaded catalogue thumbnail until the full poster is ready", async () => {
    const src = "/api/v1/items/3/images/poster?v=preview&api_key=xyz";
    const view = mount(PosterImage, { props: { src } });
    const card = src + "&card=true";
    Object.defineProperty(view.get("img").element, "currentSrc", { value: new URL(card, location.origin).href });
    await view.get("img").trigger("load");
    view.unmount();
    const detail = mount(PosterImage, { props: { src, eager: true } });
    expect(detail.findAll("img").map((img) => img.attributes("src"))).toEqual([card, src]);
    await detail.get('img[fetchpriority="high"]').trigger("load");
    expect(detail.findAll("img").map((img) => img.attributes("src"))).toEqual([src]);
    await detail.setProps({ src: src.replace("preview", "updated") });
    expect(detail.findAll("img")).toHaveLength(1);
    detail.unmount();
});
