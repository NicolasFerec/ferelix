import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { metadata } from "@/api/client";
import ManagerSettings from "@/components/ManagerSettings.vue";

vi.mock("@/api/client", () => ({ metadata: { managers: vi.fn(), configure: vi.fn(), removeManager: vi.fn() } }));

it("requires a fresh key on server change, clears it after saving and supports removal", async () => {
    const initial = { url: "http://sonarr:8989", local_root: "/tv", remote_root: "/shows" };
    vi.mocked(metadata.managers).mockResolvedValue({ sonarr: initial });
    const wrapper = mount(ManagerSettings);
    await flushPromises();
    const form = wrapper.get("form");
    const key = form.get<HTMLInputElement>("input[type=password]");
    expect(key.element.required).toBe(false);
    const url = "https://new.example";
    await form.get("input[type=url]").setValue(url);
    expect(key.element.required).toBe(true);
    await key.setValue("new-key");
    vi.mocked(metadata.configure).mockResolvedValue({ ...initial, url });
    await form.trigger("submit");
    await flushPromises();
    expect(metadata.configure).toHaveBeenCalledWith("sonarr", { ...initial, url, api_key: "new-key" });
    expect(key.element.value).toBe("");
    await form.get("button[type=button]").trigger("click");
    await flushPromises();
    expect(metadata.removeManager).toHaveBeenCalledWith("sonarr");
    expect(form.find("button[type=button]").exists()).toBe(false);
    wrapper.unmount();
});
