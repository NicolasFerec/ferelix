import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { settings } from "@/api/client";
import SettingsPanel from "@/components/SettingsPanel.vue";

vi.mock("@/api/client", () => ({
    startupApi: { read: vi.fn().mockResolvedValue(null) },
    settings: {
        getGpuActivity: vi
            .fn()
            .mockResolvedValue({ readings: {}, jobs: [], history: [], verified: {}, quarantined: [] }),
        getImageUsage: vi.fn().mockResolvedValue({ artwork_bytes: 2000000, thumbnail_bytes: 3000000 }),
        getSettings: vi.fn(),
        updateSettings: vi.fn(),
        getHardwareTranscodingStatus: vi.fn(),
    },
}));
vi.mock("@/composables/useToast", () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn() }) }));
it("persists only changed watch threshold and next-up retention", async () => {
    const original = {
        library_scan_interval_minutes: 120,
        cleanup_schedule_hour: 3,
        cleanup_schedule_minute: 0,
        cleanup_grace_period_days: 30,
        hardware_transcoding_device: "auto",
        watched_threshold_percent: 90,
        next_up_retention_days: 90,
    };
    vi.mocked(settings.getSettings).mockResolvedValue(original as never);
    vi.mocked(settings.getHardwareTranscodingStatus).mockResolvedValue({ devices: [], warnings: [] } as never);
    vi.mocked(settings.updateSettings).mockResolvedValue({
        ...original,
        watched_threshold_percent: 95,
        next_up_retention_days: 180,
    } as never);
    const view = mount(SettingsPanel);
    await flushPromises();
    expect(view.get("section[aria-live] strong").text()).toContain("5");
    expect(view.get<HTMLInputElement>("#watched-threshold").element.value).toBe("90");
    await view.get("#watched-threshold").setValue("95");
    await view.get("#next-up-retention").setValue("180");
    const save = view.findAll("button").find((button) => button.text() === "Save");
    if (!save) throw new Error("Save button missing");
    await save.trigger("click");
    await flushPromises();
    expect(settings.updateSettings).toHaveBeenCalledWith({
        watched_threshold_percent: 95,
        next_up_retention_days: 180,
    });
    view.unmount();
});

it("shows the detected budget and saves a shared scan limit", async () => {
    const original = { scan_workers: 0, automatic_scan_workers: 3, hardware_transcoding_device: "auto" };
    vi.mocked(settings.getSettings).mockResolvedValue(original as never);
    vi.mocked(settings.updateSettings).mockResolvedValue({ ...original, scan_workers: 2 } as never);
    const view = mount(SettingsPanel);
    await flushPromises();
    expect(view.get("#scan-workers option").text()).toContain("3");
    await view.get("#scan-workers").setValue("2");
    await view
        .findAll("button")
        .find((button) => button.text() === "Save")
        ?.trigger("click");
    await flushPromises();
    expect(settings.updateSettings).toHaveBeenLastCalledWith({ scan_workers: 2 });
    view.unmount();
});

it("keeps automatic selection and shares the limits between QSV and VAAPI", async () => {
    const original = {
        hardware_transcoding_device: "auto",
        scan_workers: 0,
        gpu_policy: { strategy: "balanced", devices: {} },
    };
    vi.mocked(settings.getSettings).mockResolvedValue(original as never);
    vi.mocked(settings.updateSettings).mockResolvedValue(original as never);
    const devices = ["qsv", "vaapi"].map((id) => ({
        id,
        name: id === "qsv" ? "Intel Quick Sync /dev/dri/renderD128" : "VAAPI - UHD Graphics 770",
        type: id,
        available: true,
        physical_id: "0000:00:02.0",
        capabilities: [{ codec: "h264", can_decode: true, can_encode: id === "qsv" }],
        hdr_paths: ["hevc 10-bit smpte2084 → qsv-vaapi", "av1 10-bit smpte2084 → vaapi-cpu"],
        warnings: [],
    }));
    vi.mocked(settings.getHardwareTranscodingStatus).mockResolvedValue({
        devices,
        warnings: [],
        active_device_id: "qsv",
    } as never);
    vi.mocked(settings.getGpuActivity).mockResolvedValue({
        readings: { "0000:00:02.0": { watts: 18 } },
        jobs: [{ job: "stream", device: "qsv" }],
        history: [{ job: "stream", device: "qsv", reason: "balanced" }],
        verified: {},
        quarantined: [],
    } as never);
    const view = mount(SettingsPanel, { props: { section: "transcoding" } });
    await flushPromises();
    expect(view.find("#library_watch_enabled").exists()).toBe(false);
    expect(view.get<HTMLInputElement>('article input[role="switch"]').element.checked).toBe(true);
    expect(view.get<HTMLInputElement>("#hardware-acceleration").element.checked).toBe(true);
    expect(view.findAll("article")).toHaveLength(1);
    expect(view.text()).toContain("Intel UHD Graphics 770");
    expect(view.text()).not.toMatch(/qsv|vaapi|renderD|Quick Sync|0000:00:02/i);
    expect(
        view
            .get("article")
            .findAll("dd")
            .map((el) => el.text()),
    ).toEqual(["H.264", "H.264", "HEVC"]);
    expect(view.findAll("article[data-gpu] ~ details")).toHaveLength(0);
    expect(view.find("#gpu-strategy").exists()).toBe(false);
    expect(view.text()).not.toContain("18 W");
    expect(settings.getGpuActivity).not.toHaveBeenCalled();
    expect(view.find("article dd button").exists()).toBe(false);
    expect(view.find("article details").exists()).toBe(false);
    const limit = view.get<HTMLInputElement>('article input[max="128"]');
    expect(limit.element.value).toBe("");
    expect(limit.attributes("placeholder")).toBe("settings.gpu.noLimit");
    await limit.setValue("2");
    await view.get("article button[title]").trigger("click");
    expect(limit.element.value).toBe("");
    await limit.setValue("3");
    await view
        .findAll("button")
        .find((b) => b.text() === "Save")
        ?.trigger("click");
    await flushPromises();
    expect(settings.updateSettings).toHaveBeenLastCalledWith({
        gpu_policy: {
            strategy: "balanced",
            devices: {
                "0000:00:02.0": {
                    enabled: true,
                    priority: 0,
                    sessions: 3,
                },
            },
        },
    });
    view.unmount();
});

it("orders physical GPUs, restores disabled devices and retains preferences when acceleration is off", async () => {
    const original = {
        hardware_transcoding_device: "auto",
        scan_workers: 0,
        gpu_policy: { strategy: "balanced", order: [], devices: {} },
    };
    vi.mocked(settings.getSettings).mockResolvedValue(original as never);
    vi.mocked(settings.updateSettings).mockImplementation(async (patch) => ({ ...original, ...patch }) as never);
    const devices = ["dedicated", "integrated"].map((id) => ({
        id,
        name: id,
        physical_id: id,
        integrated: id === "integrated",
        available: true,
        capabilities: [],
        warnings: [],
    }));
    vi.mocked(settings.getHardwareTranscodingStatus).mockResolvedValue({ devices, warnings: [] } as never);
    const view = mount(SettingsPanel, { props: { section: "transcoding" } });
    await flushPromises();
    await view.get("#gpu-strategy").setValue("energy");
    expect(view.find("article header button").exists()).toBe(false);
    const order = () => view.findAll("article").map((el) => el.attributes("data-gpu"));
    expect(order()).toEqual(["integrated", "dedicated"]);
    expect(view.findAll("[data-rank]").map((el) => el.text())).toEqual(["1", "2"]);
    await view.get('[draggable="true"]').trigger("keydown", { key: "ArrowRight" });
    expect(order()).toEqual(["dedicated", "integrated"]);
    await view.get('[draggable="true"]').trigger("dragstart");
    await view.get('[data-gpu="integrated"]').trigger("drop");
    expect(order()).toEqual(["integrated", "dedicated"]);
    await view.get('[draggable="true"]').trigger("keydown", { key: "ArrowDown" });
    await view.get('article input[type="checkbox"]').setValue(false);
    expect(order()).toEqual(["integrated"]);
    expect(view.find("[data-rank]").exists()).toBe(false);
    expect(view.find("#gpu-strategy").exists()).toBe(false);
    expect(view.get("[data-disabled-gpus]").text()).toContain("dedicated");
    await view.get("[data-disabled-gpus] input").setValue(true);
    expect(view.get<HTMLSelectElement>("#gpu-strategy").element.value).toBe("energy");
    expect(order()).toEqual(["dedicated", "integrated"]);
    await view.get("#hardware-acceleration").setValue(false);
    expect(order()).toEqual([]);
    await view
        .findAll("button")
        .find((b) => b.text() === "Save")
        ?.trigger("click");
    await flushPromises();
    expect(settings.updateSettings).toHaveBeenLastCalledWith(
        expect.objectContaining({
            hardware_transcoding_device: "software",
            gpu_policy: expect.objectContaining({ order: ["dedicated", "integrated"] }),
        }),
    );
    await view.get("#hardware-acceleration").setValue(true);
    expect(order()).toEqual(["dedicated", "integrated"]);
    await view
        .findAll("button")
        .find((b) => b.text() === "settings.gpu.reset")
        ?.trigger("click");
    expect(order()).toEqual(["integrated", "dedicated"]);
    view.unmount();
});

it("focuses the requested schedule after loading the settings", async () => {
    vi.mocked(settings.getSettings).mockResolvedValue({
        library_scan_interval_minutes: 120,
        cleanup_schedule_hour: 3,
    } as never);
    const scroll = vi.fn();
    const previous = HTMLElement.prototype.scrollIntoView;
    HTMLElement.prototype.scrollIntoView = scroll;
    const view = mount(SettingsPanel, {
        attachTo: document.body,
        props: { section: "settings", target: "#cleanup_schedule_hour" },
    });
    try {
        await flushPromises();
        expect(document.activeElement?.id).toBe("cleanup_schedule_hour");
        await view.setProps({ target: "#library_scan_interval_minutes" });
        expect(document.activeElement?.id).toBe("library_scan_interval_minutes");
        expect(scroll).toHaveBeenCalledWith({ block: "center" });
    } finally {
        view.unmount();
        HTMLElement.prototype.scrollIntoView = previous;
    }
});

it("changes monitoring without editing the periodic interval", async () => {
    const original = { library_watch_enabled: true, library_scan_interval_minutes: 120 };
    vi.mocked(settings.getSettings).mockResolvedValue(original as never);
    vi.mocked(settings.updateSettings).mockResolvedValue({ ...original, library_watch_enabled: false } as never);
    const view = mount(SettingsPanel, { props: { section: "settings" } });
    await flushPromises();
    expect(view.find("#hardware-acceleration").exists()).toBe(false);
    const toggle = view.get<HTMLInputElement>("#library_watch_enabled");
    expect(toggle.element.checked).toBe(true);
    await toggle.setValue(false);
    await view
        .findAll("button")
        .find((button) => button.text() === "Save")
        ?.trigger("click");
    await flushPromises();
    expect(settings.updateSettings).toHaveBeenLastCalledWith({ library_watch_enabled: false });
    view.unmount();
});

it("distinguishes a decode-only board from a missing GPU", async () => {
    vi.mocked(settings.getSettings).mockResolvedValue({ hardware_transcoding_device: "auto" } as never);
    vi.mocked(settings.getHardwareTranscodingStatus).mockResolvedValue({
        devices: [
            {
                id: "vaapi",
                type: "vaapi",
                name: "Radeon",
                available: false,
                capabilities: [{ codec: "hevc", can_decode: true, can_encode: false }],
            },
        ],
        warnings: [],
    } as never);
    const view = mount(SettingsPanel, { props: { section: "transcoding" } });
    await flushPromises();
    expect(view.text()).toContain("settings.gpu.decodeOnly");
    expect(view.text()).toContain("HEVC");
    view.unmount();
});
