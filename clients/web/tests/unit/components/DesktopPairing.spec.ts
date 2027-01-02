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
        props: { destination: "/", busy: false },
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

it("checks a discovered address immediately and keeps it editable on failure", async () => {
    const url = "https://media.example.org/ferelix";
    const connect = vi.fn().mockRejectedValue(new Error("not configured"));
    vi.stubGlobal("ferelixDesktop", {
        connect,
        discover: async (bytes: Uint8Array) => {
            const nonce = new TextDecoder().decode(bytes).split(" ")[1];
            return [
                {
                    address: "192.168.1.40",
                    bytes: new TextEncoder().encode(JSON.stringify({ ferelix: 1, nonce, url })),
                },
            ];
        },
    });
    try {
        const { default: DesktopConnect } = await import("@/DesktopConnect.vue");
        const { createI18n } = await import("vue-i18n");
        const en = (await import("@/i18n/locales/en.json")).default;
        const view = mount(DesktopConnect, {
            global: { plugins: [createI18n({ legacy: false, locale: "en", messages: { en } })] },
        });
        await flushPromises();
        expect(view.find("input[type=password], canvas").exists()).toBe(false);
        await view
            .findAll("button")
            .find((b) => b.text() === url)
            ?.trigger("click");
        await flushPromises();
        expect(connect).toHaveBeenCalledWith(url);
        expect(view.get<HTMLInputElement>("input").element.value).toBe(url);
        expect(view.get<HTMLInputElement>("input").element.readOnly).toBe(false);
        expect(view.get("[role=alert]").text()).toBe(en.desktop.failed);
        view.unmount();
    } finally {
        vi.unstubAllGlobals();
    }
});
