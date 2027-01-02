import assert from "node:assert/strict";
import { once } from "node:events";
import { mkdir } from "node:fs/promises";
import { resolve } from "node:path";
import { chromium } from "playwright";
import { createServer } from "vite";
import { fixtureServer, fixtureState, grant } from "./catalogue.mjs";
import { installFonts } from "./fonts.mjs";
import { checkPlayer } from "./player.mjs";

const state = fixtureState();
const api = fixtureServer(state).listen(0, "127.0.0.1");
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
            Object.assign(state, fixtureState());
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
                ["settings", "settings", "#preferred-audio"],
                ["movie", "items/1", "#audio-stream"],
                ["series", "items/2", ".item-card"],
                ["search", "search?q=night", ".item-card"],
                ["controls", "tests/visual/controls.html", ".progress-fill"],
                ["login", "login", "aside canvas"],
                ["player", "tests/visual/player.html", "[role=timer]"],
            ]) {
                console.log(platform, name);
                if (name === "login") {
                    // A fixed origin keeps the QR payload stable despite Vite's ephemeral port.
                    await page.route("http://localhost:19876/**", (route) => {
                        const url = new URL(route.request().url());
                        if (url.pathname.endsWith("/setup/status"))
                            return route.fulfill({ json: { setup_complete: true } });
                        if (url.pathname.endsWith("/pairing/start"))
                            return route.fulfill({ json: { code: "12345678", secret: "fixture" } });
                        return route.continue({ url: origin + url.pathname.slice(1) + url.search });
                    });
                }
                await page.goto((name === "login" ? "http://localhost:19876/" : origin) + path);
                await installFonts(page);
                await page.addStyleTag({
                    content: `* {animation:none!important;transition:none!important;caret-color:transparent}`,
                });
                try {
                    await page.locator(selector).first().waitFor({ timeout: 15000 });
                    if (name === "home") {
                        await page.locator('a[href="/watchlist"] [role="status"]:visible').first().waitFor();
                        await page.locator('section[aria-label="Watchlist"] a[href^="/items/5"]').first().waitFor();
                    }
                    if (name === "settings")
                        await page.locator("#preferred-audio").evaluate((el) => el.closest("form").scrollIntoView());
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
                    await page.screenshot({
                        path: resolve(dir, name + ".png"),
                        animations: "disabled",
                        fullPage: name === "login",
                    });
                    if (name === "controls") await checkPlayer(page, dir);
                    if (name === "settings") {
                        const form = page.locator("form").filter({ has: page.locator("#preferred-audio") });
                        await form.locator('input[type="checkbox"]:not(#prefer-sdh)').uncheck();
                        await form.locator('button[type="submit"]').click();
                        await form.locator('[role="status"]').waitFor({ timeout: 5000 });
                        assert.equal(state.playback.autoplay_next_episode, false);
                        await page.goto(origin);
                        const shelf = page.locator('section[aria-label="Watchlist"]');
                        await shelf.getByText("Into the Valley", { exact: true }).click();
                        await page.waitForURL("**/items/5**");
                        await page
                            .locator('a[href="/watchlist"] [role="status"]')
                            .first()
                            .waitFor({ state: "detached" });
                        assert.equal(state.fresh, false);
                    }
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
