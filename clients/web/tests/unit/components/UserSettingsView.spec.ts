import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { auth } from "@/api/client";
import UserSettingsView from "@/views/UserSettingsView.vue";

vi.mock("vue-router", () => ({ useRouter: () => ({}) }));
vi.mock("@/services/accounts", () => ({ viewer: () => false }));
vi.mock("@/composables/useUser", () => ({ useUser: () => ({ user: { value: null }, updateUser: vi.fn() }) }));
vi.mock("@/api/client", () => ({
    auth: {
        getCurrentUser: async () => ({ username: "Alice", language: "en" }),
        updateCurrentUser: vi.fn(async (user) => user),
    },
}));

it("shows the saved language flag and applies the new language only after saving", async () => {
    const view = mount(UserSettingsView, {
        global: {
            stubs: {
                MenuBar: true,
                RouterLink: true,
                AccountOptions: true,
                PlaybackPreferencesForm: true,
                teleport: true,
            },
        },
    });
    const original = view.vm.$i18n.locale;
    try {
        await flushPromises();
        const language = view.get("#language");
        expect(language.get("img").attributes("src")).toContain("/gb.svg");
        await language.trigger("click");
        const french = view.findAll('[role="option"]').find((option) => option.text() === "Français");
        await french?.trigger("click");
        expect(language.get("img").attributes("src")).toContain("/fr.svg");
        expect(view.vm.$i18n.locale).toBe(original);
        expect(auth.updateCurrentUser).not.toHaveBeenCalled();
        await view.get("form").trigger("submit");
        await flushPromises();
        expect(auth.updateCurrentUser).toHaveBeenCalledWith(expect.objectContaining({ language: "fr" }));
        expect(view.vm.$i18n.locale).toBe("fr");
    } finally {
        view.vm.$i18n.locale = original;
        view.unmount();
    }
});
