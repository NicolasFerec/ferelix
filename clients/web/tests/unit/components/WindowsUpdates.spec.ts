import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { windowsApi } from "@/api/client";
import WindowsUpdates from "@/components/WindowsUpdates.vue";

vi.mock("@/api/client", () => ({ windowsApi: { status: vi.fn(), configure: vi.fn() } }));

it("does not offer native updates on other installations", async () => {
    vi.mocked(windowsApi.status).mockResolvedValue(null);
    const view = mount(WindowsUpdates);
    await flushPromises();
    expect(view.find("section").exists()).toBe(false);
    view.unmount();
});

it("saves automatic updates and supports manual installation", async () => {
    vi.mocked(windowsApi.status).mockResolvedValue({
        local_access: true,
        version: "1.0.0",
        automatic: false,
        status: "available",
        available: "1.1.0",
    });
    const view = mount(WindowsUpdates);
    await flushPromises();
    expect(view.text()).toContain("1.1.0");
    await view.get("button").trigger("click");
    await flushPromises();
    expect(windowsApi.configure).toHaveBeenCalledWith({ automatic: false }, "install");
    expect(view.find("select").exists()).toBe(false);
    await view.get("input").setValue(true);
    await flushPromises();
    expect(windowsApi.configure).toHaveBeenCalledWith({ automatic: true }, "save");
    view.unmount();
});
