import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import QrLogin from "@/components/auth/QrLogin.vue";

vi.mock("@/services/accounts", () => ({ installation: () => ({ device_info: "reader" }) }));
vi.mock("@/api/client", () => ({
    publicClient: { POST: async () => ({ data: { code: "123456", secret: "private" } }) },
}));

it("uses the chosen server, including its base path, for phone pairing", async () => {
    vi.stubGlobal("ferelixDesktop", { info: async () => ({ server: "https://example.org/media" }) });
    const view = mount(QrLogin, {
        props: { destination: "/" },
        global: {
            mocks: { $t: (key: string) => key },
            stubs: { QrcodeVue: { props: ["value"], template: "<output>{{ value }}</output>" } },
        },
    });
    try {
        await flushPromises();
        expect(view.get("output").text()).toBe("https://example.org/media/tv?code=123456");
    } finally {
        view.unmount();
        vi.unstubAllGlobals();
    }
});
