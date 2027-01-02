import { execFileSync } from "node:child_process";
import { appendFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import matrix from "../../../../specs/parity.json" with { type: "json" };
import { compare } from "./compare.mjs";

const root = resolve(import.meta.dirname, "../../../..");
const out = resolve(root, process.env.FERELIX_VISUAL_DIR || ".visual");
mkdirSync(out, { recursive: true });
const base = process.argv.includes("--base");
const screens = matrix.features.flatMap((row) => (row.capture ? [row.capture, ...(row.menus ?? [])] : []));
const webOnly = process.argv.includes("--web-only");
const platforms = webOnly ? ["desktop", "mobile", "webtv"] : Object.keys(matrix.platforms);
const summary = [
    "## Visual regression",
    "",
    "| Screen | " + platforms.map((key) => matrix.platforms[key]).join(" | ") + " |",
    "| --- | " + platforms.map(() => "---").join(" | ") + " |",
];
let failed = false;
function figure(label, bytes) {
    return `<figure data-view="${label}"><figcaption>${label}</figcaption><img alt="${label}" src="data:image/png;base64,${bytes.toString("base64")}"></figure>`;
}
let html = `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Ferelix · Interface review</title>
<style>
body{background:#0b0e14;color:#f3f4f6;margin:3vw;font:16px/1.5 system-ui}a{color:#90c4ff}
nav{display:flex;flex-wrap:wrap;gap:1.6em;position:sticky;top:0;background:#0b0e14;padding:1em 0}
h1,h2{letter-spacing:-.03em}h2{font-size:2em;text-transform:capitalize;scroll-margin-top:4em}
section{padding:1.2em;background:#141923;margin:12px 0;border-radius:12px}
h3{margin:0 0 .4em}span{color:#6edfc1}.failed{color:#ffb577}
div{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(320px,100%),1fr));gap:16px}
figure{margin:0}figcaption{color:#a5afbe;margin:0 0 .4em}img{max-width:100%;max-height:70vh;cursor:zoom-in}
body{margin:auto;max-width:1800px;padding:2vw}nav{z-index:1;align-items:center}
button{color:white;background:#0761ee;border:0;border-radius:6px;padding:.65rem 1rem;font:inherit;cursor:pointer}
body.overview article{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(380px,100%),1fr));gap:12px}
body.overview figure:not([data-view="Current"]){display:none}
@media(min-width:1200px){body.overview article{grid-template-columns:repeat(4,minmax(0,1fr))}}
body.overview section{min-width:0}body.overview img{max-height:46vh}img{display:block;margin:auto}
dialog{background:#0b0e14;border:1px solid #29313e;color:white;max-width:96vw;max-height:92vh;padding:0}
dialog::backdrop{background:#000c}dialog img{max-width:none;max-height:none;cursor:zoom-out}
</style><body class="overview"><h1>Ferelix · Interface review</h1>
<p>Each client is compared with its own reference. Click an image for actual size. Switch to comparison view for previous versions and differences. Controls shows active playback. Player shows the next episode. The TV login is captured from the Samsung widget.</p>
<nav><button id="mode">Show comparisons</button>${screens.map((name) => `<a href="#${name}">${name}</a>`).join("")}</nav>`;
for (const screen of screens) {
    const feature = matrix.features.find((row) => row.capture === screen || row.menus?.includes(screen));
    const results = [];
    html += `<h2 id="${screen}">${screen}</h2><article>`;
    for (const platform of platforms) {
        if (feature.status[platform] === "outside") {
            results.push("—");
            continue;
        }
        const path = `${platform}/${screen}.png`;
        const ref = `design/references/${path}`;
        const current = resolve(out, platform === "webtv" && screen === "login" ? "tizen/login.png" : path);
        const title = matrix.platforms[platform];
        let status = "Missing capture",
            changed = true,
            figures = "";
        if (existsSync(current)) {
            const actual = readFileSync(current);
            figures = figure("Current", actual);
            status = "Missing reference";
            if (existsSync(resolve(root, ref))) {
                const expected = readFileSync(resolve(root, ref));
                const check = compare(expected, actual);
                status = check.status;
                changed = check.changed;
                let before;
                if (base) {
                    try {
                        before = execFileSync("git", ["show", `HEAD^1:${ref}`], {
                            cwd: root,
                            stdio: ["ignore", "pipe", "ignore"],
                            maxBuffer: 16000000,
                        });
                    } catch {
                        status += " (new)";
                    }
                }
                if (before && !before.equals(expected)) {
                    status += " (updated)";
                    const delta = compare(before, actual);
                    figures =
                        figure("PR base", before) +
                        figures +
                        (delta.diff ? figure("Change from base", delta.diff) : "");
                } else {
                    figures =
                        figure("Reference", expected) + figures + (check.diff ? figure("Difference", check.diff) : "");
                }
            }
        }
        failed ||= changed;
        results.push((changed ? "FAIL · " : "") + status);
        html += `<section><h3>${title} · <span class="${changed ? "failed" : ""}">${status}</span></h3><div>${figures}</div></section>`;
    }
    html += "</article>";
    summary.push(`| ${screen} | ${results.join(" | ")} |`);
}
html += `<dialog aria-label="Full resolution"><img alt=""></dialog>
<script>
const dialog=document.querySelector("dialog");
const mode=document.querySelector("#mode");
mode.onclick=()=>{
    mode.textContent=document.body.classList.toggle("overview") ? "Show comparisons" : "Show all clients";
};
document.addEventListener("click",event=>{
    if(dialog.open) dialog.close();
    else if(event.target.tagName==="IMG"){
        dialog.querySelector("img").src=event.target.src;
        dialog.showModal();
    }
});
</script></body></html>`;
writeFileSync(resolve(out, "index.html"), html);
const text = summary.join("\n") + "\n";
console.log(text);
if (process.env.GITHUB_STEP_SUMMARY && (!webOnly || failed)) {
    appendFileSync(process.env.GITHUB_STEP_SUMMARY, text);
}
if (failed) process.exitCode = 1;
