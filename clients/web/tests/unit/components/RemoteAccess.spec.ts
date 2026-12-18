import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { createI18n } from "vue-i18n";
import { remoteAccess } from "@/api/client";
import RemoteAccess from "@/components/RemoteAccess.vue";
import fr from "@/i18n/locales/fr.json";

vi.mock("@/api/client", () => ({ remoteAccess: { read: vi.fn(), save: vi.fn(), test: vi.fn() } }));

it("requires opt-in and separates local proxy success from Internet reachability", async () => {
    const config = { enabled: false, automatic: false, domain: "", proxy_port: 443, public_port: 443 };
    const status = {
        state: "disabled",
        protocol: "" as const,
        local: "",
        external: "",
        gateway: "",
        cleanup_failed: false,
    };
    vi.mocked(remoteAccess.read).mockResolvedValue({ config, status });
    const wrapper = mount(RemoteAccess, {
        global: { plugins: [createI18n({ legacy: false, locale: "fr", messages: { fr } })] },
    });
    await flushPromises();
    expect(wrapper.text()).toContain(fr.remote.disabled);
    expect(remoteAccess.test).not.toHaveBeenCalled();
    await wrapper.get("input").setValue(true);
    await wrapper.get("input[placeholder]").setValue("media.example.org");
    const auto = wrapper.findAll("input[type=checkbox]")[1];
    expect((auto.element as HTMLInputElement).checked).toBe(false);
    await auto.setValue(true);
    const enabled = { ...config, enabled: true, automatic: true, domain: "media.example.org" };
    vi.mocked(remoteAccess.save).mockResolvedValue({
        config: enabled,
        status: { ...status, state: "mapped", protocol: "PCP" },
    });
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(remoteAccess.save).toHaveBeenCalledWith(enabled);
    expect(wrapper.text()).toContain(fr.remote.mapped);
    expect(wrapper.text()).toContain(fr.remote.external);
    wrapper.unmount();
});
