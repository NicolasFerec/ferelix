import assert from "node:assert/strict";
import { once } from "node:events";
import { mkdir, readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { chromium } from "playwright";
import { createServer, preview } from "vite";
import mdns from "../../../../contracts/fixtures/ferelix-mdns.json" with { type: "json" };
import { fixtureServer, fixtureState, grant } from "./catalogue.mjs";
import { compare } from "./compare.mjs";
import { installFonts } from "./fonts.mjs";

const state = fixtureState();
const api = fixtureServer(state).listen(0, "127.0.0.1");
await once(api, "listening");
const packaged = process.argv.includes("--samsung");
const dir = resolve("../../.visual", packaged ? "tizen" : "webtv");
const options = { host: "127.0.0.1", port: 0, proxy: { "/api": "http://127.0.0.1:" + api.address().port } };
const server = packaged
    ? await preview({ root: resolve("../tizen"), preview: options })
    : await createServer({ mode: "visual", server: { ...options, hmr: false } });
let browser, page;
const errors = [];
try {
    await mkdir(dir, { recursive: true });
    if (!packaged) await server.listen();
    browser = await chromium.launch();
    page = await browser.newPage({ viewport: { width: 1920, height: 1080 }, locale: "en-US" });
    page.setDefaultTimeout(10000);
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("console", (msg) => {
        if (msg.location().url.endsWith("/api/v1/auth/login") && msg.text().includes("status of 428")) return;
        if (msg.type() === "error") errors.push(msg.text());
    });
    if (packaged)
        await page.route("**/$WEBAPIS/webapis/webapis.js", (route) =>
            route.fulfill({
                contentType: "text/javascript",
                body: `window.webapis = {avplay:{
                open(url){window.stream=url},close(){},setListener(events){this.events=events},
                setDisplayRect(){},setDisplayMethod(){},setSilentSubtitle(){},
                prepareAsync(ready){ready()},play(){window.started=true},pause(){window.paused=true}
            }};`,
            }),
        );
    if (packaged)
        await page.addInitScript(() => {
            // Exercise the packaged compatibility path on modern Chromium.
            delete AbortSignal.any;
            delete AbortSignal.timeout;
            delete AbortSignal.prototype.throwIfAborted;
            localStorage.accounts = JSON.stringify([
                { server: location.origin, id: "offline", username: "Alex", refresh: "offline" },
            ]);
            localStorage.current = "offline";
            const key = "ferelix.account.offline";
            const account = JSON.parse(localStorage.getItem(key));
            if (account) {
                account.user.language = location.hash === "#fr" ? "fr" : "en";
                localStorage.setItem(key, JSON.stringify(account));
            }
        });
    else
        await page.addInitScript((data) => {
            if (location.hash === "#fr") data.user.language = "fr";
            localStorage.setItem("ferelix.account.1", JSON.stringify(data));
        }, grant);
    await page.goto(server.resolvedUrls.local[0] + (packaged ? "" : "?mode=tv"));
    await installFonts(page);
    const press = (key) =>
        packaged && key === "Escape"
            ? page.evaluate(() => window.dispatchEvent(new KeyboardEvent("keydown", { keyCode: 10009 })))
            : page.keyboard.press(key);
    const focused = (selector) => page.waitForSelector(`${selector}:focus`);
    const capture = async (name) => {
        await page.waitForFunction(() =>
            Array.from(document.images).every((img) => img.complete && img.naturalWidth > 0),
        );
        await page.evaluate(() =>
            Promise.all(
                Array.from(document.images, (img) =>
                    img.decode().catch(() => {
                        throw Error(img.outerHTML);
                    }),
                ),
            ),
        );
        const png = await page.screenshot({ path: resolve(dir, `${name}.png`) });
        if (packaged)
            assert.ok(
                !compare(await readFile(resolve("../../.visual/webtv", name + ".png")), png).changed,
                "Samsung layout differs from Web TV on " + name,
            );
    };
    await focused(".card:first-child");
    await page.waitForSelector(".preview img");
    const rail = page.locator(".sidebar");
    const collapsed = await rail.boundingBox();
    assert.equal(collapsed.x, 0);
    assert.equal(collapsed.height, page.viewportSize().height);
    assert.ok(collapsed.width < page.viewportSize().width / 10);
    await capture("home");
    await press("Enter");
    await focused(".hero .primary");
    await page.waitForSelector(".tracks");
    await capture("movie");
    await press("Escape");
    await focused(".card:first-child");
    await press("ArrowRight");
    await focused(".card:nth-child(2)");
    await page.waitForSelector(".preview img[src*='/items/10/']");
    await press("ArrowLeft");
    await press("ArrowDown");
    await focused("section:nth-child(2) .card");
    await press("ArrowLeft");
    await focused(".sidebar .selected");
    await page.waitForSelector(".preview img[src*='/items/5/']");
    assert.ok((await rail.boundingBox()).width > collapsed.width);
    await capture("menu");
    await press("Escape");
    await focused("section:nth-child(2) .card");
    assert.equal((await rail.boundingBox()).width, collapsed.width);
    await press("ArrowDown");
    await focused("section:nth-child(3) .card:first-child");
    await press("Enter");
    await focused(".hero .primary");
    await page.waitForSelector(".tracks");
    await capture("series");
    await page.route("**/api/v1/items/*/report-targets?*", (route) => {
        const skip = Number(new URL(route.request().url()).searchParams.get("skip"));
        const targets = Array.from({ length: skip ? 50 : 51 }, (_, i) => ({
            id: skip + i + 1,
            title: "Report episode " + (skip + i + 1),
        }));
        return route.fulfill({ json: targets });
    });
    await page.getByRole("button", { name: "Report a problem" }).click();
    const dialog = page.locator("dialog");
    await dialog.getByText("Report episode 50", { exact: true }).waitFor();
    assert.equal(await dialog.getByText("Report episode 51", { exact: true }).count(), 0);
    await dialog.getByText("Next page").click();
    await dialog.getByText("Report episode 51", { exact: true }).waitFor();
    assert.equal(await dialog.getByText("Next page").count(), 0);
    await dialog.getByText("Previous page").click();
    await dialog.getByText("Report episode 1", { exact: true }).waitFor();
    await press("Escape");
    await page.locator(".hero .primary").focus();
    // One second of silent VP8 video made with ffmpeg's solid color source.
    if (!packaged)
        await page.route("**/api/v1/stream/9?*", (route) =>
            route.fulfill({
                path: resolve("../../contracts/fixtures/silent.webm"),
                contentType: "video/webm",
            }),
        );

    await press("ArrowDown");
    await focused(".tracks button:first-of-type");
    await press("Enter");
    await focused("dialog .dismiss");
    await press("Escape");
    await focused(".tracks button:first-of-type");
    await press("ArrowDown");
    await focused(".tracks button:last-of-type");
    await press("ArrowDown");
    await focused(".episodes .card:nth-child(2)");
    await press("ArrowLeft");
    await focused(".episodes .card:first-child");
    await press("Enter");
    await focused(".hero .primary");
    if (packaged) {
        await page.keyboard.down("Enter");
        await focused(".transport button:first-child");
        await page.locator(".transport button:first-child").dispatchEvent("keydown", { key: "Enter", repeat: false });
        await page.keyboard.up("Enter");
        await page.waitForFunction(() => window.started);
        assert.equal(await page.evaluate(() => !!window.paused), false);
    } else await press("Enter");
    // Chromium cannot paint Samsung's hardware plane. Compare controls over the same frame.
    await page.addStyleTag({ content: ".player {background: #0b0e14} .player > video {visibility:hidden}" });
    if (packaged) {
        await page.waitForFunction(() => window.started);
        assert.match(await page.evaluate(() => window.stream), /stream\/9\?session_id=s&media_token=offline/);
        await page.evaluate(() => {
            const events = window.webapis.avplay.events;
            events.onbufferingstart();
            events.onbufferingprogress(63);
        });
        await page.locator(".wait progress[value='63']").waitFor();
        await page.screenshot({ path: resolve(dir, "buffering.png") });
        await page.evaluate(() => window.webapis.avplay.events.onbufferingcomplete());
    } else {
        await page.waitForFunction(() => document.querySelector("video")?.currentTime > 0);
        assert.match(await page.locator("video").getAttribute("src"), /stream\/9\?session_id=s&media_token=offline/);
    }
    await focused(".transport button:first-child");
    await press("Enter");
    await page.waitForSelector(".transport button[aria-label='Play']");
    await page.evaluate(() => {
        if (window.webapis) {
            if (!window.paused) throw Error("AVPlay did not pause");
            window.webapis.avplay.events.oncurrentplaytime(1197000);
        } else {
            const video = document.querySelector("video");
            if (!video.paused) throw Error("HTML player did not pause");
            Object.defineProperty(video, "currentTime", { value: 1197, configurable: true });
            video.dispatchEvent(new Event("timeupdate"));
        }
    });
    await press("ArrowUp");
    await focused(".timeline input");
    await page.waitForFunction(() => document.querySelector(".timeline").style.getPropertyValue("--played") === "42%");
    await capture("controls");

    await press("ArrowDown");
    await focused(".transport button:first-child");
    await page.getByRole("button", { name: "Subtitles" }).click();
    await focused(".choices button");
    await press("Escape");
    assert.ok(await page.getByRole("button", { name: "Subtitles" }).evaluate((el) => el === document.activeElement));
    if (packaged) {
        await page.getByRole("button", { name: "Playback information" }).click();
        await page
            .locator("dialog")
            .getByText(/DirectPlay/)
            .waitFor();
        await press("Escape");
        await page.locator("dialog").waitFor({ state: "detached" });
        await press("ArrowUp");
        await focused(".timeline input");
        await press("ArrowRight");
        await press("ArrowRight");
        assert.equal(await page.locator(".timeline input").inputValue(), "1217");
        await page.evaluate(() => window.webapis.avplay.events.onstreamcompleted());
    } else {
        await page.evaluate(() => {
            const video = document.querySelector("video");
            delete video.currentTime;
            Object.defineProperty(video, "buffered", { value: { length: 1, start: () => 0, end: () => 1624.5 } });
            video.dispatchEvent(new Event("progress"));
        });
        await page.waitForFunction(
            () => Math.round(parseFloat(document.querySelector(".timeline").style.getPropertyValue("--loaded"))) === 57,
        );
        await page.screenshot({ path: resolve(dir, "buffered.png") });
        await press("Space");
    }
    await focused(".next-screen .button-primary");
    await page.getByRole("timer").filter({ hasText: "7 s" }).waitFor();
    await capture("player");
    await press("ArrowRight");
    await focused(".next-screen .button-secondary");
    await press("Enter");
    await focused(".hero .primary");
    await press("Escape");
    await focused(".episodes .card:first-child");

    await press("Escape");
    await focused("section:nth-child(3) .card:first-child");
    await press("ArrowUp");
    await focused("section:nth-child(3) .heading");
    await press("ArrowUp");
    await focused("section:nth-child(2) .card");
    await press("ArrowUp");
    await focused("section:nth-child(2) .heading");
    await press("ArrowUp");
    await focused("section:first-child .card");
    await press("ArrowLeft");
    for (let i = 0; i < 4; i++) await press("ArrowDown");
    await focused(".settings");
    await press("Enter");
    await focused(".preferences select");
    await capture("settings");
    for (let i = 0; i < 4; i++) await press("ArrowDown");
    await focused(".preferences button:last-child");
    await press("Enter");
    await press("ArrowDown");
    if (await page.locator(".preferences footer button:first-of-type:focus").count()) await press("ArrowRight");
    await focused(".preferences footer .primary");
    const saved = page.waitForResponse((response) => response.request().method() === "PATCH");
    await press("Enter");
    assert.ok((await saved).ok());
    assert.equal(state.playback.autoplay_next_episode, false);
    await focused("section:first-child .card");
    await press("ArrowLeft");
    await press("ArrowDown");
    await press("Enter");
    await focused("input");
    await page.keyboard.type("night");
    await press("Enter");
    await page.waitForSelector(".grid .card");
    await press("ArrowDown");
    await focused(".grid .card:first-child");
    await capture("search");
    await press("Enter");
    await focused(".primary");
    await press("Escape");
    await focused(".grid .card");
    await press("ArrowLeft");
    await press("ArrowDown");
    await press("Enter");
    await focused(".grid .card");
    await press("Enter");
    await focused(".primary");
    await page.waitForSelector(".sidebar b", { state: "detached" });
    // Keep TMDB identities distinct from colliding local IDs, including on Back.
    await press("Escape");
    await focused(".grid .card");
    await press("ArrowLeft");
    await press("ArrowUp");
    await press("Enter");
    await focused("input");
    await page.route("**/api/v1/discovery/search?*", (route) =>
        route.fulfill({
            json: {
                results: [
                    { kind: "person", id: 1, name: "River Stone" },
                    { kind: "movie", id: 1, title: "Night Walk", year: 2026 },
                    { kind: "movie", id: 1, title: "Night Walk", year: 2026 },
                ],
            },
        }),
    );
    await page.route("**/api/v1/people/1?*", (route) =>
        route.fulfill({
            json: { name: "River Stone", available: [], works: [{ key: "tmdb:movie:1", title: "Night Walk" }] },
        }),
    );
    await page.route("**/api/v1/discovery/movie/1?*", (route) =>
        route.fulfill({ json: { kind: "movie", title: "Night Walk", genres: [], credits: [] } }),
    );
    await page.keyboard.type("night");
    await press("Enter");
    await page.waitForSelector(".external");
    assert.equal(await page.locator(".external").count(), 2);
    await capture("discovery");
    await press("ArrowDown");
    await press("ArrowDown");
    await focused(".external");
    await press("Enter");
    await page.getByRole("heading", { name: "River Stone" }).waitFor();
    await page.locator(".external").press("Enter");
    await page.getByRole("heading", { name: "Night Walk" }).waitFor();
    assert.equal(await page.locator(".hero .primary").count(), 0);
    await press("Escape");
    await focused(".external");
    await press("Escape");
    await focused(".external");
    await press("ArrowLeft");
    await press("ArrowDown");
    await press("ArrowDown");
    await press("Enter");
    await page.getByRole("button", { name: "Movies", exact: true }).click();
    await page.getByRole("button", { name: "Filters", exact: true }).click();
    await page.getByRole("button", { name: "Add rule" }).click();
    await page.locator("dialog .panel-row input").fill("Night");
    await capture("filters");
    const filtered = page.waitForRequest((r) => r.url().includes("items?") && r.url().includes("advanced="));
    await page.locator("dialog .primary").click();
    assert.deepEqual(JSON.parse(new URL((await filtered).url()).searchParams.get("advanced")), {
        mode: "and",
        rules: [{ field: "title", op: "contains", value: "Night" }],
    });
    await focused(".grid .card");
    await page.keyboard.down("Enter");
    await page.locator("dialog").waitFor();
    await page.keyboard.up("Enter");
    const mutations = [];
    await page.route("**/api/v1/items/selection/watch-state", (route) => {
        const payload = route.request().postDataJSON();
        mutations.push(payload);
        return route.fulfill({ json: { count: 1, revision_token: "reviewed", applied: !payload.preview } });
    });
    await page.getByRole("button", { name: "Viewing history actions" }).click();
    await page.getByRole("button", { name: "Mark as watched", exact: true }).click();
    await page.getByRole("button", { name: "Confirm", exact: true }).click();
    await focused(".grid .card");
    assert.deepEqual(mutations, [
        { item_ids: [1], watched: true, preview: true },
        { item_ids: [1], watched: true, preview: false, revision_token: "reviewed" },
    ]);
    await press("ArrowLeft");
    await press("ArrowDown");
    await press("ArrowDown");
    await press("Enter");
    await page.getByRole("button", { name: "Connected devices" }).waitFor();
    await page.route("**/api/v1/auth/devices", (route) =>
        route.fulfill({ json: [{ current: true, id: "offline", name: "TV", device_type: "tv" }] }),
    );
    await page.getByRole("button", { name: "Connected devices" }).click();
    await page.getByText("This device", { exact: false }).waitFor();
    await capture("devices");
    await page.route("**/api/v1/profile/activity?*", (route) =>
        route.fulfill({
            json: [{ kind: "rating", stars: 4, date: "2026-01-02", item: { id: 1, title: "Night Crossing" } }],
        }),
    );
    await page.getByRole("button", { name: "My activity" }).click();
    await page.locator("dialog").getByRole("button", { name: "Night Crossing" }).click();
    await focused(".hero .primary");
    await page.route("**/api/v1/items/1/issues", (route) =>
        route.fulfill({
            json: {
                issues: [
                    { id: 8, generation: 2, file_id: 7, expires: 123, comments: [], reason: "other", label: "4K" },
                ],
                editions: [
                    { id: 1, label: "HD", tracks: { audio: { 3: "French" } } },
                    { id: 7, label: "4K", tracks: {} },
                ],
                reasons: { audio: ["other"] },
            },
        }),
    );
    await page.getByRole("button", { name: "Report a problem" }).click();
    await page.locator("dialog select").last().selectOption("3");
    await page.locator("dialog input").fill("Missing audio");
    const report = page.waitForRequest((r) => r.url().endsWith("/issues") && r.method() === "POST");
    await page.locator("dialog button").last().click();
    const body = (await report).postDataJSON();
    assert.deepEqual(
        [body.item_id, body.file_id, body.category, body.track, body.comment],
        [1, 1, "audio", 3, "Missing audio"],
    );
    await page.locator("dialog").waitFor({ state: "detached" });
    await page.route("**/api/v1/issues/8/*", (route) => route.fulfill({ json: 1 }));
    for (const [index, endpoint] of ["confirm", "verify"].entries()) {
        await page.getByRole("button", { name: "Report a problem" }).click();
        const response = page.waitForRequest((r) => r.url().endsWith("/issues/8/" + endpoint));
        await page.locator("dialog .panel-row button").nth(index).click();
        assert.equal((await response).postDataJSON().file_id, 7);
        await page.locator("dialog").waitFor({ state: "detached" });
    }
    // A French account on an English TV must override the device language.
    const french = { ...grant, user: { ...grant.user, language: "fr" } };
    await page.route("**/api/v1/auth/refresh", (route) => route.fulfill({ json: french }));
    await page.evaluate(() => {
        location.hash = "fr";
    });
    await page.reload();
    await installFonts(page);
    await focused(".card:first-child");
    await page.waitForSelector(".preview img");
    assert.match(await page.locator(".sidebar").innerText(), /Accueil/i);
    await capture("home-fr");
    await press("Enter");
    await page.waitForSelector(".tracks");
    await capture("movie-fr");
    await page.evaluate(() => {
        location.hash = "";
    });
    await page.unroute("**/api/v1/auth/refresh");
    // Refresh with an empty catalogue. Navigation must still be reachable.
    await page.route("**/api/v1/**", (route) => {
        const url = new URL(route.request().url());
        if (url.pathname.endsWith("/auth/refresh")) return route.continue();
        return route.fulfill({ json: url.pathname.endsWith("/followed") ? { titles: [], arrivals: 0 } : [] });
    });
    await page.reload();
    await page.getByText("No titles available").waitFor();
    assert.equal(await page.locator(".card").count(), 0);
    await press("ArrowLeft");
    await focused(".sidebar .selected");
    await press("ArrowRight");
    await page.waitForSelector(".sidebar:not(.expanded)");
    if (packaged) {
        await page.addInitScript(() => {
            localStorage.autoLogin = "false";
        });
        let attempts = 0;
        // Run the real bundled worker. Substitute only the Samsung socket bindings.
        await page.route("**/discovery.worker-*.js", async (route) => {
            const response = await route.fetch();
            const script = await response.text();
            if (++attempts > 3) return route.fulfill({ response });
            const bindings = `
                self.tizentvwasm={
                    SockFlags:{SOCK_NONBLOCK:1},
                    NetAddress:class{constructor(family,bytes,port){this.bytes=bytes;this.port=port}},
                    SocketsManager:{
                        create(){return 4},
                        setSockOpt(fd,level,option,value){
                            if(${attempts !== 3} || level!=="sol_socket" || option!=="so_broadcast" || value!==1)throw Error();
                            this.broadcast=true;
                        },
                        sendTo(fd,q,flags,dest){
                            if(this.broadcast){
                                if(dest.bytes.join(".")!=="255.255.255.255" || dest.port!==45821)throw Error();
                                const request=new TextDecoder().decode(q);
                                if(!/^FERELIX[/]1 [0-9a-f]{32}$/.test(request))throw Error();
                                this.query=request.slice(10);return q.length;
                            }
                            if(dest.bytes.join(".")!=="224.0.0.251"||dest.port!==5353)throw Error();
                            this.query=q;return q.length;
                        },
                        recvFrom(fd,buffer){
                            if(!this.query||${attempts === 1})throw Error("empty");
                            if(this.broadcast){
                                const reply=new TextEncoder().encode(JSON.stringify({
                                    ferelix:1,nonce:this.query,url:"https://media.example.org/ferelix"
                                }));
                                this.query=null;
                                buffer.set(reply);
                                return {bytesRead:reply.length,peerAddress:{bytes:[192,168,1,40],port:45821}};
                            }
                            const bytes=${JSON.stringify(Array.from(Buffer.from(mdns.reply, "hex")))};
                            buffer.set(bytes);buffer.set(this.query.slice(0,2));
                            this.query=null;
                            return {bytesRead:bytes.length,peerAddress:{bytes:${JSON.stringify(mdns.source.split(".").map(Number))},port:5353}};
                        },
                        close(){}
                    }
                };
`;
            return route.fulfill({ response, body: bindings + script });
        });
        await page.reload();
        await page.getByRole("button", { name: "Add account" }).click();
        const field = page.locator('input[type="url"]');
        await page.getByText("No servers found on the local network.").waitFor();
        await field.fill("https://typed.example");
        await press("ArrowDown");
        await press("ArrowDown");
        await focused(".lan button");
        await press("Enter");
        await page.getByText("Ferelix (salon)", { exact: false }).waitFor();
        assert.equal(await field.inputValue(), "https://typed.example");
        await press("ArrowUp");
        await focused(".lan button:first-of-type");
        await page.screenshot({ path: resolve(dir, "discovery-lan.png") });
        const path = "**/api/v1/setup/status";
        const headers = { "access-control-allow-origin": "*" };
        await page.route(path, (route) => route.fulfill({ headers, json: { setup_complete: false } }));
        assert.equal(await page.locator(".qr, input[type=password]").count(), 0);
        await press("Enter");
        await page.locator(".error").waitFor();
        assert.equal(await field.inputValue(), "http://192.168.1.40:8659");
        assert.equal(await page.locator(".qr, input[type=password]").count(), 0);
        await page.locator('.lan button[aria-disabled="false"]').click();
        await page.getByText("https://media.example.org/ferelix").waitFor();
        assert.equal(await field.inputValue(), "http://192.168.1.40:8659");
        await press("ArrowUp");
        await focused(".lan button:first-of-type");
        await page.screenshot({ path: resolve(dir, "discovery-udp.png") });
        await page.route(path, (route) => route.fulfill({ headers, json: { setup_complete: true } }));
        await page.route("**/api/v1/auth/pairing/start", (route) =>
            route.fulfill({ headers, json: { code: "12345678", secret: "fixture" } }),
        );
        await page.route("**/api/v1/auth/pairing/poll", (route) => route.fulfill({ headers, json: null }));
        await page.route("**/api/v1/auth/pairing/cancel", (route) => route.fulfill({ headers, status: 204 }));
        let logins = 0;
        await page.route("**/api/v1/auth/login", (route) => {
            logins++;
            if (logins === 1) return route.fulfill({ headers, status: 428, json: {} });
            return route.fulfill({ headers, json: grant });
        });
        await press("Enter");
        await page.locator(".code").waitFor();
        await focused("input[autocomplete=username]");
        await page.addStyleTag({ content: "input { caret-color: transparent; }" });
        await installFonts(page);
        await page.screenshot({ path: resolve(dir, "login.png") });
        const done = () =>
            page.evaluate(() =>
                document.activeElement.dispatchEvent(
                    new KeyboardEvent("keydown", { keyCode: 65376, bubbles: true, cancelable: true }),
                ),
            );
        await page.locator("input[autocomplete=username]").fill("Alex");
        await done();
        await focused("input[type=password]");
        await page.locator('input[type="password"]').fill("temporary");
        await done();
        await page.getByText(/change your temporary password/).waitFor();
        assert.equal(logins, 1);
        assert.equal(await page.locator('input[type="password"]').inputValue(), "");
        await press("Escape");
        await field.waitFor();
        await page.locator(".lan").waitFor({ state: "detached" });
        await field.fill(server.resolvedUrls.local[0]);
        await done();
        await page.locator(".qr").waitFor();
        assert.equal(attempts, 4);
        await page.locator("input[autocomplete=username]").fill("Alex");
        await done();
        await focused("input[type=password]");
        await page.locator("input[type=password]").fill("fixture-password");
        const cancelled = page.waitForRequest("**/api/v1/auth/pairing/cancel");
        await done();
        await cancelled;
        await page.getByText("No titles available").waitFor();
        assert.equal(logins, 2);

        // A fresh device in French must be able to enter the URL without discovery.
        await page.addInitScript(() => {
            Object.defineProperty(navigator, "language", { value: "fr-FR" });
            localStorage.clear();
        });
        await page.reload();
        await field.waitFor();
        await installFonts(page);
        await page.getByText("Choisir un serveur").waitFor();
        await field.fill("https://media.example.org");
        await page.screenshot({ path: resolve(dir, "server-fr.png") });
        await done();
        await page.locator(".qr").waitFor();
        await focused("input[autocomplete=username]");
        await page.addStyleTag({ content: "input { caret-color: transparent; }" });
        await page.screenshot({ path: resolve(dir, "login-fr.png") });
        await page.getByRole("button", { name: "Afficher le mot de passe" }).click();
        await focused("input[type=text][autocomplete=current-password]");
        await page.getByRole("button", { name: "Masquer le mot de passe" }).click();
        await focused("input[type=password]");
    }
    assert.deepEqual(errors, []);
} catch (error) {
    console.error(errors, await page?.evaluate(() => document.activeElement?.outerHTML.slice(0, 200)));
    throw error;
} finally {
    await browser?.close();
    await server.close();
    api.close();
}
