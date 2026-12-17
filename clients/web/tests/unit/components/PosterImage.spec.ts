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
