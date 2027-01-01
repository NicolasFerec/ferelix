import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { dashboardUsers } from "@/api/client";
import PersonPlaceholder from "@/components/PersonPlaceholder.vue";
import UserManagementPanel from "@/components/UserManagementPanel.vue";

vi.mock("@/api/client", () => ({
    dashboardUsers: {
        listUsers: async () => [
            { id: 2, username: "Alice", language: "en", is_active: true, last_login_at: "2026-12-02T15:30:00Z" },
        ],
        createUser: vi.fn(async (user) => ({ ...user, id: 3 })),
    },
}));
vi.mock("@/composables/useUser", () => ({ useUser: () => ({ user: { value: null }, loadUser: vi.fn() }) }));

it("uses the current interface language on each creation and preserves the edited user's language", async () => {
    const view = mount(UserManagementPanel, {
        global: {
            stubs: {
                teleport: true,
                RouterLink: true,
                ModalDialog: { template: '<div><slot/><button class="close" @click="$emit(\'close\')" /></div>' },
            },
        },
    });
    const original = view.vm.$i18n.locale;
    try {
        await flushPromises();
        view.vm.$i18n.locale = "fr";
        const create = view.get("button");
        await view.get("tbody button[aria-label]").trigger("click");
        expect(view.get("#managed-user-language").text()).toBe("English");
        await view.get(".close").trigger("click");
        await create.trigger("click");
        const language = view.get("#managed-user-language");
        expect(language.text()).toBe("Français");
        expect(language.get("img").attributes("src")).toContain("/fr.svg");
        expect(view.findComponent(PersonPlaceholder).exists()).toBe(true);
        await view.get('input[autocomplete="username"]').setValue("bob");
        expect(view.findComponent(PersonPlaceholder).exists()).toBe(false);
        await view.get("#managed-user-password").setValue("example-password");
        await language.trigger("click");
        const english = view.get('[role="option"]');
        expect(english.get("img").attributes("src")).toContain("/gb.svg");
        await english.trigger("click");
        await view.get("form").trigger("submit");
        await flushPromises();
        expect(dashboardUsers.createUser).toHaveBeenCalledWith(expect.objectContaining({ language: "en" }));
        expect(view.text()).toContain("bob");
        expect(view.getComponent({ name: "CopyCredentials" }).props("temporary")).toBe(true);
        await view.get(".close").trigger("click");
        expect(view.findComponent({ name: "CopyCredentials" }).exists()).toBe(false);
        await create.trigger("click");
        expect(view.get("#managed-user-language").text()).toBe("Français");
    } finally {
        view.vm.$i18n.locale = original;
        view.unmount();
    }
});

it("formats the last sign-in in the administrator's locale and time zone", async () => {
    const view = mount(UserManagementPanel);
    await flushPromises();
    const timestamp = "2026-12-02T15:30:00Z";
    const format = new Intl.DateTimeFormat(view.vm.$i18n.locale, { dateStyle: "medium", timeStyle: "short" });
    expect(view.get("time").attributes("datetime")).toBe(timestamp);
    expect(view.get("time").text()).toBe(format.format(new Date(timestamp)));
    view.unmount();
});
