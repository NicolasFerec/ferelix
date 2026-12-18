import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { moveAccount } from "@/services/accounts";
import AccountsView from "@/views/AccountsView.vue";

vi.mock("vue-router", () => ({ useRoute: () => ({ query: {} }) }));
vi.mock("@/api/client", () => ({ checkAccount: vi.fn() }));
vi.mock("@/services/accounts", () => ({
    accounts: () =>
        ["Alice", "Bob", "Chloe"].map((username, id) => ({ session_id: String(id), user: { username, id } })),
    MAX_ACCOUNTS: 5,
    observeAccounts: () => () => {},
    moveAccount: vi.fn(),
}));

it("previews arrow moves, cancels with Escape and persists only on Enter", async () => {
    const wrapper = mount(AccountsView, {
        global: {
            stubs: { RouterLink: true, AccountOptions: true, ModalDialog: { template: "<aside><slot /></aside>" } },
        },
    });
    try {
        await flushPromises();
        const order = () => wrapper.findAll("section button span.truncate").map((node) => node.text());
        async function start() {
            await wrapper.findAll("section button")[1]?.trigger("contextmenu");
            await wrapper.get("aside button").trigger("click");
        }
        const key = (key: string) => wrapper.get("[data-selected-profile]").trigger("keydown", { key });
        await start();
        await key("ArrowLeft");
        await key("ArrowLeft");
        expect(order()).toEqual(["Bob", "Alice", "Chloe"]);
        await key("Escape");
        expect(order()).toEqual(["Alice", "Bob", "Chloe"]);
        expect(moveAccount).not.toHaveBeenCalled();
        await start();
        await key("ArrowRight");
        expect(order()).toEqual(["Alice", "Chloe", "Bob"]);
        await key("Enter");
        expect(moveAccount).toHaveBeenCalledExactlyOnceWith("1", 2);
        expect(wrapper.find("[data-selected-profile]").exists()).toBe(false);
    } finally {
        wrapper.unmount();
    }
});
