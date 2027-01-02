import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { createI18n } from "vue-i18n";
import { auth, publicClient } from "@/api/client";
import fr from "@/i18n/locales/fr.json";
import LoginView from "@/views/LoginView.vue";

vi.mock("vue-router", () => ({ useRouter: () => ({}), useRoute: () => ({ query: {} }) }));
vi.mock("@/services/desktop", () => ({ desktop: {}, changeDesktopServer: vi.fn() }));
vi.mock("@/composables/useUser", () => ({ useUser: () => ({}) }));
vi.mock("@/services/accounts", () => ({ accounts: () => [], installation: () => ({ device_info: "Desktop" }) }));
vi.mock("@/api/client", () => ({
    auth: { checkSetupStatus: vi.fn() },
    publicClient: { POST: vi.fn() },
}));

it("rechecks a remembered server before login and renews pairing without resetting credentials", async () => {
    vi.mocked(auth.checkSetupStatus)
        .mockResolvedValueOnce({ setup_complete: false })
        .mockResolvedValueOnce({ setup_complete: true });
    const ticket = { code: "ABCD2345", secret: "private" };
    const post = vi.mocked(publicClient.POST);
    post.mockResolvedValueOnce({ error: {}, response: new Response(null, { status: 429 }) })
        .mockResolvedValueOnce({ data: ticket, response: new Response() })
        .mockResolvedValueOnce({ data: undefined, response: new Response(null, { status: 204 }) });
    const view = mount(LoginView, {
        global: {
            plugins: [createI18n({ legacy: false, locale: "fr", messages: { fr } })],
            stubs: { RouterLink: true, QrcodeVue: true },
        },
    });
    try {
        expect(view.find("#username").exists()).toBe(false);
        await flushPromises();
        expect(view.get("[role=alert]").text()).toBe(fr.desktop.failed);
        expect(view.find("#password").exists()).toBe(false);
        expect(post).not.toHaveBeenCalled();
        await view.get("button.button-primary").trigger("click");
        await flushPromises();
        expect(view.get("aside [role=alert]").text()).toBe(fr.tv.error);
        await view.get("#username").setValue("Alex");
        await view.get("#password").setValue("test");
        await view.get("aside button").trigger("click");
        await flushPromises();
        expect(view.get("aside strong").text()).toBe(ticket.code);
        expect(view.get<HTMLInputElement>("#username").element.value).toBe("Alex");
        expect(view.get<HTMLInputElement>("#password").element.value).toBe("test");
    } finally {
        view.unmount();
    }
    expect(post).toHaveBeenLastCalledWith("/api/v1/auth/pairing/cancel", { body: ticket });
});
