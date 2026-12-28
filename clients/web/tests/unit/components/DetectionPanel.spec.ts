import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { createI18n } from "vue-i18n";
import { segmentsApi } from "@/api/client";
import DetectionPanel from "@/components/DetectionPanel.vue";
import SkipPreferencesPanel from "@/components/SkipPreferencesPanel.vue";
import fr from "@/i18n/locales/fr.json";

const config = {
    enabled: false,
    paused: false,
    intros: true,
    credits: true,
    workers: 1,
    acceleration: "auto",
    start: 1,
    end: 7,
    libraries: [],
};
vi.mock("@/api/client", () => ({
    segmentsApi: {
        status: vi.fn(async () => ({
            config,
            libraries: { 7: "Documentaires" },
            devices: [],
            done: 0,
            pending: 22,
            errors: 0,
            found: {},
            seconds: 0,
            playing: false,
        })),
        update: vi.fn(async (body) => body),
        preferences: vi.fn(async () => ({ intro: "ask", credits: "ask" })),
        save: vi.fn(async (body) => body),
    },
}));
const global = {
    stubs: { RouterLink: true },
    plugins: [createI18n({ legacy: false, locale: "fr", messages: { fr } })],
};

it("submits a numeric library scope and preserves the night window", async () => {
    const view = mount(DetectionPanel, { global });
    try {
        await flushPromises();
        expect(view.text()).toContain("Documentaires");
        expect(view.find("progress").exists()).toBe(false);
        expect(view.get("router-link-stub").attributes("to")).toBe("/dashboard/jobs#segments");
        const checks = view.findAll('input[type="checkbox"]');
        await checks[0]?.setValue(true);
        await checks[3]?.setValue(true);
        await view.get("form").trigger("submit");
        await flushPromises();
        expect(segmentsApi.update).toHaveBeenCalledWith({ ...config, enabled: true, libraries: [7] });
    } finally {
        view.unmount();
    }
});

it("saves each profile preference independently", async () => {
    const view = mount(SkipPreferencesPanel, { global });
    await flushPromises();
    await view.get("select").setValue("off");
    await flushPromises();
    expect(segmentsApi.save).toHaveBeenCalledWith({ intro: "off", credits: "ask" });
    view.unmount();
});

it("keeps unrestricted analysis explicit and restores custom hours when enabled", async () => {
    const view = mount(DetectionPanel, { global });
    try {
        await flushPromises();
        const toggle = view.get("input[type=checkbox][data-window]");
        await toggle.setValue(false);
        expect(view.findAll('input[type="number"]')).toHaveLength(1);
        await view.get("form").trigger("submit");
        await flushPromises();
        expect(segmentsApi.update).toHaveBeenLastCalledWith({ ...config, start: 0, end: 0 });
        await toggle.setValue(true);
        await view.get("form").trigger("submit");
        await flushPromises();
        expect(segmentsApi.update).toHaveBeenLastCalledWith(config);
    } finally {
        view.unmount();
    }
});
