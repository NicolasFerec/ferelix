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

it("persists the selected channel and explicitly requests installation", async () => {
    vi.mocked(windowsApi.status).mockResolvedValue({ local_access: true, version: "1.0.0", automatic: false, channel: "latest", status: "available", available: "1.1.0" });
    const view = mount(WindowsUpdates);
    await flushPromises();
    expect(view.text()).toContain("1.1.0");
    await view.get("button").trigger("click");
    await flushPromises();
    expect(windowsApi.configure).toHaveBeenCalledWith({ automatic: false, channel: "latest" }, "install");
    await view.get("select").setValue("rolling");
    await flushPromises();
    expect(windowsApi.configure).toHaveBeenCalledWith({ automatic: false, channel: "rolling" }, "check");
    view.unmount();
});
