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
    remoteAccess: { read: vi.fn(), save: vi.fn(), preview: vi.fn() },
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
            public_url: "",
            discovery_enabled: false,
            lan_port: 8659,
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
    expect(wrapper.get('[aria-current="step"]').text()).toContain(fr.onboarding.account);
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
    expect(wrapper.get('[aria-current="step"]').text()).toContain(fr.onboarding.libraries);
    await wrapper.get("section .grid button:nth-child(2)").trigger("click");
    const dialog = wrapper.getComponent(LibraryForm);
    expect(dialog.props("preset")).toBe("tv_show");
    dialog.vm.$emit("saved", { id: 12, name: "Séries", path: "/media/show" });
    await flushPromises();
    expect(wrapper.text()).toContain("/media/show");
    await next();
    expect(remoteAccess.read).toHaveBeenCalledOnce();
    expect(wrapper.get("footer button.button-primary").text()).toBe(fr.onboarding.finish);
    expect(wrapper.get<HTMLInputElement>('input[value="false"]').element.checked).toBe(true);
    expect(wrapper.find("select").exists()).toBe(false);
    await wrapper.get('input[value="true"]').setValue();
    expect(wrapper.get("select").element.value).toBe("ip");
    expect(wrapper.get("aside h4").text()).toBe("Adresse du serveur");
    expect(wrapper.text()).toContain(fr.remote.serverAddress.detecting);
    expect(wrapper.find("code").exists()).toBe(false);
    expect(wrapper.findAll("option").map((option) => option.element.value)).toEqual([
        "ip",
        "domain",
        "external",
        "proxy",
    ]);
    expect(wrapper.find('[role="status"]').exists()).toBe(false);
    expect(wrapper.get("footer button.button-primary").attributes("disabled")).toBeUndefined();
    await next();
    expect(remoteAccess.save).not.toHaveBeenCalled();
    expect(replace).not.toHaveBeenCalled();
    await wrapper.get('input[value="false"]').setValue();
    expect(wrapper.find("select").exists()).toBe(false);
    await next();
    expect(remoteAccess.save).not.toHaveBeenCalled();
    expect(wrapper.get("h1").text()).toBe(fr.onboarding.completeTitle);
    expect(replace).not.toHaveBeenCalled();
    await next();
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
    await wrapper.get('input[value="true"]').setValue();
    await wrapper.get("select").setValue("external");
    await wrapper.get('input[name="public-url"]').setValue("media.example.org/base/");
    await wrapper.get('input[name="discovery"]').setValue(true);
    await wrapper.get('input[value="false"]').setValue();
    await wrapper.get('input[value="true"]').setValue();
    expect(wrapper.get("select").element.value).toBe("external");
    expect(remoteAccess.save).not.toHaveBeenCalled();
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
    expect(config).toMatchObject({
        enabled: true,
        mode: "external",
        automatic: false,
        public_url: "https://media.example.org/base",
        discovery_enabled: true,
    });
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
    expect(wrapper.get("h1").text()).toBe(fr.onboarding.completeTitle);
    expect(wrapper.find("select").exists()).toBe(false);
    expect(replace).not.toHaveBeenCalled();
    await advance();
    expect(replace).toHaveBeenCalledExactlyOnceWith("/");
    wrapper.unmount();
});

it("reflects existing remote access and disables it only on Finish", async () => {
    const current = await remoteAccess.read();
    current.config = {
        ...current.config,
        enabled: true,
        mode: "domain",
        domain: "media.example.org",
        automatic: true,
        accept_terms: true,
    };
    vi.mocked(remoteAccess.save).mockResolvedValueOnce(current);
    const wrapper = mount(OnboardingView, { global, attachTo: document.body });
    const advance = async () => {
        await wrapper.get("footer button.button-primary").trigger("click");
        await flushPromises();
    };
    await advance();
    expect(wrapper.get<HTMLInputElement>('input[value="true"]').element.checked).toBe(true);
    expect(wrapper.get("select").element.value).toBe("domain");
    await wrapper.get('input[value="false"]').setValue();
    expect(wrapper.text()).toContain(fr.onboarding.remoteDisable);
    expect(remoteAccess.save).not.toHaveBeenCalled();
    await advance();
    expect(remoteAccess.save).toHaveBeenCalledWith(
        expect.objectContaining({ enabled: false, automatic: false, accept_terms: false }),
    );
    expect(wrapper.get("h1").text()).toBe(fr.onboarding.completeTitle);
    await advance();
    expect(replace).toHaveBeenCalledWith("/");
    wrapper.unmount();
});

it("waits for the automatic IP and copies the full public URL without another save", async () => {
    const current = await remoteAccess.read();
    const config = { ...current.config, mode: "ip" as const, enabled: true, automatic: true, accept_terms: true };
    vi.mocked(remoteAccess.save).mockResolvedValueOnce({ config, status: { ...current.status, state: "checking" } });
    const writeText = vi.fn().mockResolvedValue(undefined);
    const clipboard = Object.getOwnPropertyDescriptor(navigator, "clipboard");
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const wrapper = mount(OnboardingView, { global, attachTo: document.body });
    try {
        const advance = async () => {
            await wrapper.get("footer button.button-primary").trigger("click");
            await flushPromises();
        };
        await advance();
        await wrapper.get('input[value="true"]').setValue();
        expect(remoteAccess.preview).not.toHaveBeenCalled();
        vi.mocked(remoteAccess.preview).mockResolvedValueOnce("1.2.3.4");
        await vi.advanceTimersByTimeAsync(400);
        await flushPromises();
        expect(wrapper.get("aside code").text()).toBe("https://1.2.3.4");
        expect(wrapper.text()).toContain(fr.remote.serverAddress.preview);
        expect(remoteAccess.save).not.toHaveBeenCalled();
        await wrapper.get("aside button").trigger("click");
        expect(writeText).toHaveBeenCalledWith("https://1.2.3.4");
        await wrapper.get('input[required][type="checkbox"]').setValue(true);
        await advance();
        expect(wrapper.text()).toContain(fr.remote.serverAddress.pending);
        expect(wrapper.find("aside button").exists()).toBe(false);
        vi.mocked(remoteAccess.read).mockResolvedValue({
            config,
            status: { ...current.status, hostname: "203.0.113.42", state: "issuing" },
        });
        await vi.advanceTimersByTimeAsync(3000);
        await flushPromises();
        expect(wrapper.get("aside code").text()).toBe("https://203.0.113.42");
        expect(wrapper.text()).toContain(fr.remote.issuing);
        await wrapper.get("aside button").trigger("click");
        await flushPromises();
        expect(writeText).toHaveBeenCalledWith("https://203.0.113.42");
        expect(wrapper.text()).toContain(fr.remote.serverAddress.copied);
        writeText.mockRejectedValueOnce(new Error("blocked"));
        await wrapper.get("aside button").trigger("click");
        await flushPromises();
        expect(wrapper.text()).toContain(fr.remote.serverAddress.manual);
        expect(window.getSelection()?.toString()).toBe("https://203.0.113.42");
        await advance();
        expect(remoteAccess.save).toHaveBeenCalledOnce();
        expect(replace).toHaveBeenCalledExactlyOnceWith("/");
    } finally {
        wrapper.unmount();
        vi.useRealTimers();
        if (clipboard) Object.defineProperty(navigator, "clipboard", clipboard);
        else Reflect.deleteProperty(navigator, "clipboard");
    }
});

it("ignores late address previews after switching to an external proxy and handles unavailable previews", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const wrapper = mount(OnboardingView, { global, attachTo: document.body });
    try {
        await wrapper.get("footer button.button-primary").trigger("click");
        await flushPromises();
        await vi.advanceTimersByTimeAsync(1000);
        expect(remoteAccess.preview).not.toHaveBeenCalled();
        const response = Promise.withResolvers<string>();
        vi.mocked(remoteAccess.preview).mockReturnValueOnce(response.promise).mockResolvedValueOnce(null);
        await wrapper.get('input[value="true"]').setValue();
        await vi.advanceTimersByTimeAsync(400);
        await wrapper.get("select").setValue("external");
        expect(vi.mocked(remoteAccess.preview).mock.calls[0][0].aborted).toBe(true);
        response.resolve("1.2.3.4");
        await flushPromises();
        expect(wrapper.find("aside code").exists()).toBe(false);
        await wrapper.get("select").setValue("ip");
        await vi.advanceTimersByTimeAsync(400);
        await flushPromises();
        expect(wrapper.text()).toContain(fr.remote.serverAddress.after);
        expect(wrapper.find("aside button").exists()).toBe(false);
        expect(remoteAccess.save).not.toHaveBeenCalled();
    } finally {
        wrapper.unmount();
        vi.useRealTimers();
    }
});
