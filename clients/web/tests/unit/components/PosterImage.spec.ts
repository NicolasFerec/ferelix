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
