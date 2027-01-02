import { createApp } from "vue";
import App from "./App.vue";
import { restoreLegacyAccount } from "./api/client";
import i18n from "./i18n";
import { account, startAccount } from "./services/accounts";
import { configure, runtime, television } from "./tv/runtime";

async function mount() {
    let reveal: (() => Promise<void>) | undefined;
    if (!import.meta.env.VITE_WIDGET && window.ferelixDesktop && !sessionStorage.getItem("ferelix.launched")) {
        sessionStorage.setItem("ferelix.launched", "1");
        const [{ showLaunch }] = await Promise.all([import("./tv/launch"), import("./tv/launch.css")]);
        reveal = showLaunch("/assets/brand/ferelix-wordmark.svg");
        document.addEventListener("ferelix:ready", reveal, { once: true });
    }
    if (!import.meta.env.VITE_WIDGET && window.ferelixDesktop && !(await window.ferelixDesktop.info()).server) {
        await import("./style.css");
        createApp((await import("./DesktopConnect.vue")).default)
            .use(i18n)
            .mount("#app");
        void reveal?.();
        return;
    }
    if (!runtime?.native) {
        await restoreLegacyAccount();
        startAccount();
    }
    if (television()) {
        if (!runtime) {
            if (!account()) return (await import("./services/viewerAccounts")).switchAccount();
            configure((await import("./tv/browser")).browser);
        }
        const { showLaunch } = await import("./tv/launch");
        const reveal = showLaunch(runtime.wordmark);
        document.addEventListener("ferelix:ready", reveal, { once: true });
        await import("./tv/style.css");
        const { initializeAccounts } = await import("./services/viewerAccounts");
        initializeAccounts();
        const [{ default: fr }, { default: en }] = await Promise.all([import("./tv/fr.json"), import("./tv/en.json")]);
        for (const [language, labels] of [
            ["fr", fr],
            ["en", en],
        ] as const) {
            const web = i18n.global.getLocaleMessage(language);
            i18n.global.setLocaleMessage(language, {
                ...web,
                ...labels,
                web,
                items: web.items,
                common: web.common,
                preferences: web.preferences,
                save: web.common.save,
                cancel: web.common.cancel,
                autoplay: web.items.autoplayPreference,
            } as unknown as typeof web);
        }
    } else if (!import.meta.env.VITE_WIDGET) {
        await import("./style.css");
        if (import.meta.env.DEV) void import("./services/deviceProfileTest");
    }
    if (!window.ferelixDesktop && !runtime && "serviceWorker" in navigator && typeof AbortSignal.any === "function")
        void navigator.serviceWorker
            .register("/playback-worker.js")
            .catch((error) => console.warn("Native video range recovery unavailable", error));
    const { default: router } = await import("./router");
    createApp(App).use(router).use(i18n).mount("#app");
    if (reveal) {
        await router.isReady();
        const name = router.currentRoute.value.name;
        if (name !== "home" && name !== "login") void reveal();
    }
}
void mount();
