import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";
export default defineConfig({
    plugins: [vue()],
    define: { "import.meta.env.VITE_WIDGET": "true" },
    resolve: {
        alias: {
            "vue-router": fileURLToPath(new URL("../web/node_modules/vue-router", import.meta.url)),
            "@": fileURLToPath(new URL("../web/src", import.meta.url)),
        },
        dedupe: ["vue", "vue-i18n", "qrcode.vue"],
    },
    base: "./",
    server: { port: 5190, fs: { allow: [".."] } },
    build: {
        target: "chrome85",
        cssTarget: "chrome85",
        modulePreload: false,
        // Packaged file URLs on TVs cannot rely on cross-origin module loading.
        rolldownOptions: { output: { format: "iife", codeSplitting: false } },
    },
});
