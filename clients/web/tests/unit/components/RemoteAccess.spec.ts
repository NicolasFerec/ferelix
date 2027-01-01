import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { createI18n } from "vue-i18n";
import { remoteAccess } from "@/api/client";
import RemoteAccess from "@/components/RemoteAccess.vue";
import fr from "@/i18n/locales/fr.json";

vi.mock("@/api/client", () => ({ remoteAccess: { read: vi.fn(), save: vi.fn(), test: vi.fn() } }));

const config = {
    mode: "proxy" as const,
    tls_port: 8443,
    public_ip: "",
    public_url: "",
    discovery_enabled: false,
    lan_port: 8659,
    accept_terms: false,
    enabled: false,
    automatic: false,
    domain: "",
    proxy_port: 443,
    public_port: 443,
};
const status = {
    state: "disabled",
    hostname: "",
    protocol: "" as const,
    local: "",
    external: "",
    gateway: "",
    cleanup_failed: false,
};
it("requires opt-in and separates local proxy success from Internet reachability", async () => {
    vi.mocked(remoteAccess.read).mockResolvedValue({ config, status });
    const wrapper = mount(RemoteAccess, {
        global: { plugins: [createI18n({ legacy: false, locale: "fr", messages: { fr } })] },
    });
    await flushPromises();
    expect(wrapper.text()).toContain(fr.remote.disabled);
    expect(remoteAccess.test).not.toHaveBeenCalled();
    await wrapper.get("select").setValue("proxy");
    await wrapper.get("input[placeholder]").setValue("media.example.org");
    const auto = wrapper.get("input[type=checkbox]");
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

it("leaves all networking to an external proxy and allows an empty address without discovery", async () => {
    vi.clearAllMocks();
    vi.mocked(remoteAccess.read).mockResolvedValue({ config, status });
    const external = { ...config, mode: "external" as const, enabled: true };
    vi.mocked(remoteAccess.save).mockResolvedValue({ config: external, status: { ...status, state: "externalProxy" } });
    const wrapper = mount(RemoteAccess, {
        global: { plugins: [createI18n({ legacy: false, locale: "fr", messages: { fr } })] },
    });
    await flushPromises();
    await wrapper.get("select").setValue("external");
    expect(wrapper.get('input[name="public-url"]').attributes("required")).toBeUndefined();
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(remoteAccess.save).toHaveBeenCalledWith(external);
    expect(remoteAccess.test).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain(fr.remote.externalProxy);
    expect(wrapper.text()).toContain(fr.remote.serverAddress.external);
    expect(wrapper.find("code").exists()).toBe(false);
    wrapper.unmount();
});

it("requests explicit terms acceptance and uses TCP 443 for native HTTPS", async () => {
    vi.clearAllMocks();
    vi.mocked(remoteAccess.read).mockResolvedValue({ config, status });
    const wrapper = mount(RemoteAccess, {
        global: { plugins: [createI18n({ legacy: false, locale: "fr", messages: { fr } })] },
    });
    await flushPromises();
    await wrapper.get("select").setValue("ip");
    expect(wrapper.find("input[placeholder]").exists()).toBe(false);
    await wrapper.get("input[type=checkbox]:not([required])").setValue(false);
    expect(wrapper.get("input[placeholder]").attributes("maxlength")).toBe("15");
    await wrapper.get("select").setValue("domain");
    await wrapper.get("input[placeholder]").setValue("media.example.org");
    const terms = wrapper.get("input[type=checkbox][required]");
    expect((terms.element as HTMLInputElement).checked).toBe(false);
    await terms.setValue(true);
    const domain = {
        ...config,
        mode: "domain" as const,
        enabled: true,
        domain: "media.example.org",
        automatic: true,
        accept_terms: true,
    };
    vi.mocked(remoteAccess.save).mockResolvedValue({
        config: domain,
        status: { ...status, state: "ready", hostname: domain.domain, expires: "2030-01-01T12:00:00Z" },
    });
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(remoteAccess.save).toHaveBeenCalledWith(domain);
    expect(wrapper.text()).toContain("https://media.example.org");
    expect(wrapper.text()).toContain(fr.remote.ready);
    expect(wrapper.text()).toContain(fr.remote.external);
    wrapper.unmount();
});

it("shows only the public server URL and drops a detected IP when switching to manual settings", async () => {
    vi.mocked(remoteAccess.read).mockResolvedValue({
        config: { ...config, mode: "ip", enabled: true, automatic: true, accept_terms: true },
        status: { ...status, state: "ready", hostname: "203.0.113.42" },
    });
    const wrapper = mount(RemoteAccess, {
        global: { plugins: [createI18n({ legacy: false, locale: "fr", messages: { fr } })] },
    });
    await flushPromises();
    expect(wrapper.get("code").text()).toBe("https://203.0.113.42");
    await wrapper.get("input[type=checkbox]:not([required])").setValue(false);
    expect(wrapper.find("code").exists()).toBe(false);
    await wrapper.get("input[placeholder]").setValue("203.0.113.24");
    expect(wrapper.get("code").text()).toBe("https://203.0.113.24");
    await wrapper.get("select").setValue("domain");
    await wrapper.get("input[placeholder]").setValue("media.example.org");
    expect(wrapper.get("code").text()).toBe("https://media.example.org");
    await wrapper.get("select").setValue("proxy");
    await wrapper.get("input[placeholder]").setValue("proxy.example.org");
    await wrapper.findAll('input[type="number"]')[1].setValue("9443");
    expect(wrapper.get("code").text()).toBe("https://proxy.example.org:9443");
    wrapper.unmount();
});

it("requires a safe HTTPS destination before advertising an external proxy", async () => {
    vi.clearAllMocks();
    vi.mocked(remoteAccess.read).mockResolvedValue({ config, status });
    const wrapper = mount(RemoteAccess, {
        global: { plugins: [createI18n({ legacy: false, locale: "fr", messages: { fr } })] },
    });
    await flushPromises();
    await wrapper.get("select").setValue("external");
    await wrapper.get('input[name="discovery"]').setValue(true);
    const input = wrapper.get('input[name="public-url"]');
    for (const unsafe of ["", "http://example.org", "https://user@example.org", "media.example.org/?token=test"]) {
        await input.setValue(unsafe);
        expect(input.attributes("aria-invalid")).toBe("true");
        await wrapper.get("form").trigger("submit");
    }
    expect(remoteAccess.save).not.toHaveBeenCalled();
    await input.setValue("media.example.org:8443/base");
    expect(input.attributes("aria-invalid")).toBe("false");
    expect(wrapper.text()).not.toMatch(/45821|Docker|UDP/);
    expect(wrapper.text()).toContain(fr.remote.discoveryHelp);
    wrapper.unmount();
});

it("keeps local port settings available under advanced settings", async () => {
    vi.mocked(remoteAccess.read).mockResolvedValue({ config, status });
    const wrapper = mount(RemoteAccess, {
        global: { plugins: [createI18n({ legacy: false, locale: "fr", messages: { fr } })] },
    });
    await flushPromises();
    await wrapper.get('input[name="discovery"]').setValue(true);
    expect(wrapper.get("details").attributes("open")).toBeUndefined();
    expect(wrapper.get<HTMLInputElement>('details input[type="number"]').element.value).toBe("8659");
    expect(wrapper.text()).not.toMatch(/45821|Docker|UDP/);
    wrapper.unmount();
});
