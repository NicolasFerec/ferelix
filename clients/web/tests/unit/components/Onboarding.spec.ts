import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, expect, it, vi } from "vitest";
import { createI18n } from "vue-i18n";
import { auth, libraries, remoteAccess, serverStorage, settings } from "@/api/client";
import LibraryForm from "@/components/LibraryForm.vue";
import fr from "@/i18n/locales/fr.json";
import OnboardingView from "@/views/OnboardingView.vue";
import SetupView from "@/views/SetupView.vue";

const replace = vi.hoisted(() => vi.fn());
vi.mock("vue-router", () => ({ useRouter: () => ({ replace }) }));
vi.mock("@/composables/useUser", () => ({ useUser: () => ({ loadUser: vi.fn() }) }));
vi.mock("@/api/client", () => ({
    auth: { checkSetupStatus: vi.fn(), createAdmin: vi.fn() },
    libraries: { getAllLibraries: vi.fn() },
    serverStorage: vi.fn(),
    settings: { getHardwareTranscodingStatus: vi.fn() },
    remoteAccess: { read: vi.fn(), save: vi.fn() },
}));
const global = {
    plugins: [createI18n({ legacy: false, locale: "fr", messages: { fr } })],
    stubs: { RouterLink: true, LibraryForm: true },
};

beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(libraries.getAllLibraries).mockResolvedValue([]);
    vi.mocked(settings.getHardwareTranscodingStatus).mockResolvedValue({
        ffmpeg_path: "ffmpeg",
        selected_device: "auto",
        devices: [],
        warnings: [],
    });
    vi.mocked(serverStorage).mockResolvedValue([]);
    vi.mocked(remoteAccess.read).mockResolvedValue({
        config: {
            mode: "proxy" as const,
            tls_port: 8443,
            public_ip: "",
            accept_terms: false,
            enabled: false,
            automatic: false,
            domain: "",
            proxy_port: 443,
            public_port: 443,
        },
        status: {
            state: "disabled",
            hostname: "",
            protocol: "",
            local: "",
            external: "",
            gateway: "",
            cleanup_failed: false,
        },
    });
});

it("opens the admin wizard after initial account creation", async () => {
    vi.mocked(auth.checkSetupStatus).mockResolvedValue({ setup_complete: false });
    const wrapper = mount(SetupView, { global });
    await wrapper.get("#username").setValue("admin");
    await wrapper.get("#password").setValue("test-password");
    await wrapper.get("#confirmPassword").setValue("test-password");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(auth.createAdmin).toHaveBeenCalledOnce();
    expect(replace).toHaveBeenCalledWith("/dashboard/onboarding");
    wrapper.unmount();
});

it("shows slow volumes, presets a TV library and keeps Internet access opt-in", async () => {
    const volume = {
        locations: { server: "/app", transcode: "/cache" },
        total: 1e12,
        free: 5e11,
        medium: "unknown" as const,
        slow: false,
        iops: null,
    };
    vi.mocked(serverStorage)
        .mockResolvedValueOnce([volume])
        .mockResolvedValueOnce([{ ...volume, slow: true, iops: 62 }]);
    const wrapper = mount(OnboardingView, { global, attachTo: document.body });
    await flushPromises();
    expect(wrapper.text()).toContain(fr.onboarding.cpu);
    expect(wrapper.text()).toContain(fr.storage.slow);
    expect(wrapper.text()).toContain("62 IOPS");
    expect(serverStorage).toHaveBeenLastCalledWith(true);
    expect(remoteAccess.read).not.toHaveBeenCalled();
    const next = async () => {
        await wrapper.get("footer button.button-primary").trigger("click");
        await flushPromises();
    };
    await next();
    await wrapper.get("section .grid button:nth-child(2)").trigger("click");
    const dialog = wrapper.getComponent(LibraryForm);
    expect(dialog.props("preset")).toBe("tv_show");
    dialog.vm.$emit("saved", { id: 12, name: "Séries", path: "/media/show" });
    await flushPromises();
    expect(wrapper.text()).toContain("/media/show");
    await next();
    expect(remoteAccess.read).toHaveBeenCalledOnce();
    expect(wrapper.get("footer button.button-primary").text()).toBe(fr.onboarding.finish);
    const toggle = wrapper.get("select");
    await toggle.setValue("ip");
    expect(wrapper.get("footer button.button-primary").attributes("disabled")).toBeUndefined();
    await next();
    expect(remoteAccess.save).not.toHaveBeenCalled();
    expect(replace).not.toHaveBeenCalled();
    await toggle.setValue("local");
    await next();
    expect(remoteAccess.save).not.toHaveBeenCalled();
    expect(replace).toHaveBeenCalledWith("/");
    wrapper.unmount();
});

it("finishes only after saving, retaining the chosen mode on failure", async () => {
    const wrapper = mount(OnboardingView, { global, attachTo: document.body });
    const advance = async () => {
        await wrapper.get("footer button.button-primary").trigger("click");
        await flushPromises();
    };
    await advance();
    await advance();
    await wrapper.get("select").setValue("external");
    expect(wrapper.find("form button[type=submit]").exists()).toBe(false);
    vi.mocked(remoteAccess.save).mockRejectedValueOnce(new Error("offline"));
    await advance();
    expect(wrapper.get('[role="alert"]').text()).toContain(fr.remote.error);
    expect(wrapper.get("select").element.value).toBe("external");
    expect(replace).not.toHaveBeenCalled();
    const pending = Promise.withResolvers<Awaited<ReturnType<typeof remoteAccess.save>>>();
    vi.mocked(remoteAccess.save).mockReturnValueOnce(pending.promise);
    await advance();
    expect(wrapper.get("footer button.button-primary").attributes("disabled")).toBeDefined();
    expect(replace).not.toHaveBeenCalled();
    const config = vi.mocked(remoteAccess.save).mock.calls[1][0];
    expect(config).toMatchObject({ enabled: true, mode: "external", automatic: false });
    pending.resolve({
        config,
        status: {
            state: "externalProxy",
            hostname: "",
            protocol: "",
            local: "",
            external: "",
            gateway: "",
            cleanup_failed: false,
        },
    });
    await flushPromises();
    expect(replace).toHaveBeenCalledExactlyOnceWith("/");
    wrapper.unmount();
});
