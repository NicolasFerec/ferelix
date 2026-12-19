import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { createI18n } from "vue-i18n";
import { tvPairing } from "@/api/client";
import en from "@/i18n/locales/en.json";
import TvPairingView from "@/views/TvPairingView.vue";

vi.mock("vue-router", () => ({ useRoute: () => ({ query: { code: "ABCD2345" } }) }));
vi.mock("@/components/MenuBar.vue", () => ({ default: { template: "<nav/>" } }));
vi.mock("@/api/client", () => ({
    tvPairing: {
        preview: vi.fn().mockResolvedValue("My TV"),
        devices: vi.fn().mockResolvedValue([{ id: "tv", name: "Kitchen" }]),
        approve: vi.fn(),
        revoke: vi.fn(),
    },
}));

it("previews QR codes, requires confirmation, and revokes a paired TV", async () => {
    const view = mount(TvPairingView, {
        global: { plugins: [createI18n({ legacy: false, locale: "en", messages: { en } })] },
    });
    await flushPromises();
    expect(view.text()).toContain("My TV");
    expect(tvPairing.approve).not.toHaveBeenCalled();
    await view.get("input").setValue("efgh 6789");
    await view.get("form").trigger("submit");
    await flushPromises();
    expect(tvPairing.approve).not.toHaveBeenCalled();
    expect(tvPairing.preview).toHaveBeenLastCalledWith("EFGH6789");
    await view.get("form").trigger("submit");
    await flushPromises();
    expect(tvPairing.approve).toHaveBeenCalledWith("EFGH6789");
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    await view.get(".button-secondary").trigger("click");
    expect(tvPairing.revoke).not.toHaveBeenCalled();
    await view.get(".button-secondary").trigger("click");
    confirm.mockRestore();
    expect(tvPairing.revoke).toHaveBeenCalledWith("tv");
    view.unmount();
});
