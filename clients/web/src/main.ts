import { createApp } from "vue";
import { restoreLegacyAccount } from "@/api/client";
import { startAccount } from "@/services/accounts";
import App from "./App.vue";
import i18n from "./i18n";
import router from "./router";
import "./style.css";

// Import device profile test in development
if (import.meta.env.DEV) {
    import("./services/deviceProfileTest");
}

async function mount() {
    await restoreLegacyAccount();
    startAccount();
    createApp(App).use(router).use(i18n).mount("#app");
}
void mount();
