import { once } from "node:events";
import { mkdir } from "node:fs/promises";
import { resolve } from "node:path";
import { chromium } from "playwright";
import { createServer } from "vite";
import { fixtureServer, grant } from "./catalogue.mjs";

const api = fixtureServer().listen(0, "127.0.0.1");
await once(api, "listening");
const port = api.address().port;
if (process.argv.includes("--api")) {
    console.log(port);
} else {
    try {
        await capture();
    } finally {
        api.close();
    }
}

async function capture() {
    const server = await createServer({
        mode: "visual",
        server: { host: "127.0.0.1", port: 0, hmr: false, proxy: { "/api": { target: `http://127.0.0.1:${port}` } } },
    });
    let browser;
    try {
        await server.listen();
        const origin = server.resolvedUrls.local[0];
        browser = await chromium.launch({ args: ["--font-render-hinting=none"] });
        for (const [platform, width, height] of [
            ["desktop", 1440, 900],
            ["mobile", 390, 844],
        ]) {
            const dir = resolve("../../.visual", platform);
            await mkdir(dir, { recursive: true });
            const page = await browser.newPage({
                viewport: { width, height },
                locale: "en-US",
                isMobile: platform === "mobile",
                hasTouch: platform === "mobile",
                serviceWorkers: "block",
                reducedMotion: "reduce",
            });
            const errors = [];
            await page.routeWebSocket("**/api/**", () => {});
            page.on("pageerror", (error) => errors.push(error));
            await page.route("**/*", (route) =>
                route.request().url().startsWith(origin) ? route.continue() : route.abort(),
            );
            await page.addInitScript((data) => localStorage.setItem("ferelix.account.1", JSON.stringify(data)), grant);
            for (const [name, path, selector] of [
                ["home", "", "[aria-valuenow='42']"],
                ["movie", "items/1", "#audio-stream"],
                ["series", "items/2", ".item-card"],
                ["search", "search?q=night", ".item-card"],
                ["player", "tests/visual/player.html", "[role=timer]"],
            ]) {
                console.log(platform, name);
                await page.goto(origin + path);
                await page.addStyleTag({
                    content:
                        "html {font-family: 'DejaVu Sans',sans-serif} * {animation:none!important;transition:none!important;caret-color:transparent}",
                });
                try {
                    await page.locator(selector).first().waitFor({ timeout: 15000 });
                    await page.evaluate(async () => {
                        await document.fonts.ready;
                        await Promise.all(
                            [...document.images].map((img) => {
                                img.loading = "eager";
                                return img.decode();
                            }),
                        );
                    });
                    if (errors.length) throw errors[0];
                    await page.screenshot({ path: resolve(dir, name + ".png"), animations: "disabled" });
                } catch (error) {
                    console.error(errors, (await page.locator("body").innerText()).slice(0, 500));
                    throw error;
                }
            }
            await page.close();
        }
    } finally {
        await browser?.close();
        await server.close();
    }
}
