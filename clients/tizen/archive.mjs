import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync, mkdirSync, copyFileSync, rmSync } from "node:fs";
import { createHash } from "node:crypto";
import { Resvg } from "@resvg/resvg-js";
const version = process.env.TIZEN_VERSION || "0.1.0-alpha.1";
const match = /^(\d+)\.(\d+)\.(\d+)(?:-(alpha|beta|rc)\.(\d+))?$/.exec(version);
if (!match) throw Error("Invalid version");
const [, major, minor, patch, phase, n] = match;
const suffix = phase ? { alpha: 0, beta: 30, rc: 60 }[phase] + Number(n) : 99;
if (Number(n) > 30 || Number(patch) > 999 || Number(major) > 255 || Number(minor) > 255)
    throw Error("Version out of range");
const widget = major + "." + minor + "." + (Number(patch) * 100 + suffix);
const config = readFileSync("dist/config.xml", "utf8").replace('version="0.1.0"', 'version="' + widget + '"');
writeFileSync("dist/config.xml", config);
// Samsung needs a PNG for the launcher. Always render it from the official Web icon.
const icon = new Resvg(readFileSync("../web/public/assets/brand/ferelix-icon.svg"), {
    fitTo: { mode: "width", value: 117 },
});
writeFileSync("dist/icon.png", icon.render().asPng());
const html = readFileSync("dist/index.html", "utf8").replace(
    '<script type="module" crossorigin',
    '<script defer src="$WEBAPIS/webapis/webapis.js"></script><script defer',
);
if (!html.includes("$WEBAPIS/") || html.includes('type="module"')) throw Error("Unexpected Vite output");
writeFileSync("dist/index.html", html);
// Local installs sign dist/ directly, including on Windows without Info-ZIP.
if (process.argv.includes("--no-zip")) {
    console.log(`dist/ ready for signing (widget ${widget})`);
    process.exit(0);
}
const file = "ferelix-tizen-" + version + ".zip";
mkdirSync("build", { recursive: true });
copyFileSync("../../docs/tizen/README.md", "build/INSTALLATION.md");
rmSync("build/" + file, { force: true });
execFileSync("zip", ["-q", "-r", "build/" + file, "dist", "install.sh", "install.ps1"]);
execFileSync("zip", ["-q", "-j", "build/" + file, "build/INSTALLATION.md", "../../docs/tizen/connexion.png", "../../docs/tizen/lecture.png"]);
const hash = createHash("sha256")
    .update(readFileSync("build/" + file))
    .digest("hex");
writeFileSync("build/" + file + ".sha256", hash + "  " + file + "\n");
console.log(file, widget, hash);
