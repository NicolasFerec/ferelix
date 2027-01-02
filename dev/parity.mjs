import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import parity from "../specs/parity.json" with { type: "json" };

const android = "clients/android/app/src";
const roots = {
    web: ["clients/web/tests/unit/components", ".spec.ts"],
    unit: [android + "/test/java/app/ferelix", "Test.kt"],
    device: [android + "/androidTest/java/app/ferelix", "Test.kt"],
};
const web = "clients/web/src/";
const compose = android + "/main/java/app/ferelix/";
const states = ["present", "native", "partial", "outside", "planned"];

function screens(row) {
    return row.capture ? [row.capture, ...(row.menus ?? [])] : [];
}

function evidence(row) {
    return [
        ...row.server.map(file => "server/app/" + file),
        ...row.web.map(file => web + file),
        ...row.android.map(file => compose + file),
        ...(row.capture ? ["clients/desktop/capture.mjs"] : []),
        ...(["access","launch"].includes(row.id) ? ["clients/desktop/src-tauri/src/server.rs"] : []),
        ...(["player","tracks"].includes(row.id) ? [
            "clients/web/src/services/desktop.ts", "clients/web/tests/unit/desktop.spec.ts",
            "clients/desktop/src-tauri/src/player.rs", "clients/desktop/src-tauri/src/mpv.rs",
            "clients/desktop/tests/direct.mjs",
        ] : []),
        ...(row.capture || ["access","devices","library","people","state","watchlist","community","profile"].includes(row.id)
            ? ["clients/web/tests/visual/tizen.mjs"] : []),
        ...(["access","library","people","tracks","segments"].includes(row.id) ? ["clients/tizen/tests/tizen.test.ts"] : []),
        ...(row.id === "launch" ? ["clients/tizen/index.html", "clients/tizen/vite.config.ts", "clients/tizen/archive.mjs"] : []),
        ...(row.id === "access" ? ["clients/tizen/src/discovery.ts", "clients/tizen/src/discovery.worker.ts", "clients/tizen/tests/discovery.test.ts", "contracts/fixtures/ferelix-mdns.json"] : []),
        ...(row.id === "tracks" ? ["clients/web/tests/visual/controls.html", "clients/web/tests/visual/player.mjs", "contracts/fixtures/player.json"] : []),
        ...(row.id === "player" ? ["clients/web/tests/unit/services/sharedPlayback.spec.ts","clients/tizen/src/samsung.ts", "clients/tizen/src/platform.ts", "clients/tizen/tests/tizen.test.ts"] : []),
        ...(row.tests ?? []).map(test => {
            const [type, name] = test.split("/");
            const [dir, suffix] = roots[type];
            return dir + "/" + name + suffix;
        }),
        ...(row.scenario ? [
            `contracts/scenarios/${row.scenario}.json`,
            "clients/web/tests/unit/contracts.spec.ts",
            android + "/test/java/app/ferelix/ContractsTest.kt",
            ...(["continue", "launch"].includes(row.scenario) ? [] : ["server/tests/unit/test_client_contracts.py"]),
        ] : []),
        `specs/${row.spec}.md`,
    ];
}

// Cover the literal Vue routes and Compose destinations used by this repository.
// Android registers its four detail routes through one loop.
export function checkRoutes(features, vue, kotlin) {
    const webRoutes = [...vue.matchAll(/path:\s*"[^"]+",\s*name:\s*"([^"]+)"/g)].map(match => match[1]);
    const androidRoutes = [...kotlin.matchAll(/composable\(\s*"([^"]+)"/g)].map(match => match[1]);
    for (const [, routes] of kotlin.matchAll(/for \(route in\s+listOf\(([^)]*)\)\) composable\(route\)/g)) {
        for (const [, path] of routes.matchAll(/"([^"]+)"/g)) androidRoutes.push(path);
    }
    for (const [client, actual] of Object.entries({web: webRoutes, android: androidRoutes})) {
        assert.ok(actual.length, `Could not read ${client} routes`);
        const listed = features.flatMap(feature => feature.routes?.[client] ?? []);
        assert.deepEqual(actual.sort(), listed.sort(), `Review ${client} routes in specs/parity.json`);
    }
}

export function validate({features, platforms}, views) {
    for (const id of ["desktop", "mobile", "phone", "tv", "webtv", "windows", "linux"]) assert.ok(platforms[id], id);
    assert.equal(new Set(features.map(row => row.id)).size, features.length, "Duplicate feature");
    const captures = new Set();
    for (const row of features) {
        assert.match(row.id, /^[a-z-]+$/);
        assert.deepEqual(Object.keys(row.status).sort(), Object.keys(platforms).sort(), row.id);
        for (const [platform, state] of Object.entries(row.status)) {
            assert.ok(states.includes(state), `${row.id}/${platform}`);
            if (["present","native","partial"].includes(state)) {
                const sources = ["phone","tv"].includes(platform) ? row.android : row.web;
                if (platform === "webtv") assert.ok(sources.some(file => file.startsWith("tv/")), row.id);
                assert.ok(sources.length, `Missing implementation for ${row.id}/${platform}`);
            }
        }
        for (const capture of screens(row)) {
            assert.match(capture, /^[a-z-]+$/);
            assert.ok(!captures.has(capture), capture);
            captures.add(capture);
            for (const profile of Object.keys(platforms)) {
                if (row.status[profile] === "outside") continue;
                const path = `design/references/${profile}/${capture}.png`;
                assert.ok(existsSync(path), path);
            }
        }
        assert.ok(row.notes.trim(), row.id);
        for (const path of evidence(row)) assert.ok(existsSync(path), path);
        if (row.scenario) assert.ok(JSON.parse(readFileSync(`contracts/scenarios/${row.scenario}.json`)).length);
    }
    for (const screen of ["launch", "home", "movie", "series", "search", "settings", "player", "controls", "controls-audio", "controls-subtitles", "controls-quality", "login"]) {
        assert.ok(captures.has(screen), `Missing capture for ${screen}`);
    }
    for (const view of views) assert.ok(features.some(row => row.web.includes("views/" + view)), `Unmapped view ${view}`);
}

function markdown({features, platforms}) {
    const link = path => `[${path.split("/").at(-1)}](../${path})`;
    const columns = Object.keys(platforms);
    const lines = [
        "# Ferelix client coverage", "",
        "Generated from [parity.json](parity.json) with `pnpm design:generate`. See [the audit](audit.md) for scope and known gaps.",
        "Present means implemented, native means adapted input or playback, partial means a known gap, outside means excluded from the current client, and planned means pending. These are code observations. See CI for executed checks.", "",
        `| Feature | ${Object.values(platforms).join(" | ")} | Notes |`,
        `| --- | ${columns.map(() => "---").join(" | ")} | --- |`,
        ...features.map(row => `| [${row.name}](${row.spec}.md) | ${columns.map(key => row.status[key]).join(" | ")} | ${row.notes} |`),
        "", "## Implementations and related tests", "",
    ];
    for (const row of features) {
        lines.push(`### ${row.name}`, "");
        if (row.routes) {
            for (const [client, routes] of Object.entries(row.routes)) {
                if (routes.length) lines.push(`- ${client} — ${routes.map(route => "\`" + route + "\`").join(", ")}`);
            }
            lines.push("");
        }
        lines.push(evidence(row).map(link).join(" · "), "");
        for (const capture of screens(row)) lines.push((capture === row.capture ? "" : `**${capture}** · `) + columns.filter(key => row.status[key] !== "outside").map(key =>
            `[${platforms[key]}](../design/references/${key}/${capture}.png)`).join(" · "), "");
    }
    return lines.join("\n");
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
    validate(parity, readdirSync(web + "views").filter(file => file.endsWith(".vue")));
    checkRoutes(parity.features, readFileSync(web + "router/index.ts", "utf8"), readFileSync(compose + "MainActivity.kt", "utf8"));
    const doc = "specs/coverage.md";
    const content = markdown(parity);
    if (process.argv.includes("--check")) {
        assert.ok(readFileSync(doc, "utf8") === content, "Stale coverage. Run pnpm design:generate");
    } else writeFileSync(doc, content);
    if (process.argv.includes("--impact")) {
        const paths = execFileSync("git", ["diff","--name-only","--no-renames","-z","HEAD^1","HEAD"], {encoding:"utf8"}).split("\0");
        const touched = parity.features.filter(row => evidence(row).some(path => paths.includes(path)));
        console.log("## Cross-platform review\n");
        console.log("Direct matches in the coverage matrix (shared dependencies can affect more screens)\n");
        console.log(touched.map(row => `- **${row.name}** — ${row.notes}`).join("\n") || "No directly mapped file changed.");
    }
}
