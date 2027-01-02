import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { startupApi } from "@/api/client";
import NativeStartup from "@/components/NativeStartup.vue";

vi.mock("@/api/client", () => ({ startupApi: { read: vi.fn(), set: vi.fn() } }));

it("hides boot controls outside native installations", async () => {
    vi.mocked(startupApi.read).mockResolvedValue(null);
    const view = mount(NativeStartup);
    await flushPromises();
    expect(view.find("section").exists()).toBe(false);
    view.unmount();
});

it("saves immediately, refreshes after a tray change and shows failed writes", async () => {
    vi.mocked(startupApi.read).mockResolvedValue({ enabled: true });
    vi.mocked(startupApi.set).mockResolvedValueOnce({ enabled: false }).mockRejectedValueOnce(new Error());
    const view = mount(NativeStartup);
    await flushPromises();
    const control = view.get('[role="switch"]');
    await control.trigger("click");
    await flushPromises();
    expect(startupApi.set).toHaveBeenCalledWith(false);
    expect(control.attributes("aria-checked")).toBe("false");
    window.dispatchEvent(new Event("focus"));
    await flushPromises();
    expect(control.attributes("aria-checked")).toBe("true");
    await control.trigger("click");
    await flushPromises();
    expect(control.attributes("aria-checked")).toBe("true");
    expect(view.get('[role="alert"]').exists()).toBe(true);
    view.unmount();
});
