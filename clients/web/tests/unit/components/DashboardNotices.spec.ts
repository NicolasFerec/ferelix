import { shallowMount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import DashboardView from "@/views/DashboardView.vue";

vi.mock("vue-router", () => ({
    useRoute: () => ({ params: { section: "issues" } }),
    useRouter: () => ({}),
    RouterLink: {},
}));

it("keeps dashboard announcements inside the content column and out of the shared header", () => {
    const view = shallowMount(DashboardView, {
        global: { mocks: { $t: (key: string) => key }, stubs: { RouterLink: true } },
    });
    expect(view.getComponent({ name: "MenuBar" }).props("hideNotices")).toBe(true);
    expect(view.get("main").find("notices-stub").exists()).toBe(true);
});
