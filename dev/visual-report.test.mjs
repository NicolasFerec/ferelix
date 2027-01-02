import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

test("early visual failures report only browser captures and the final check still requires Android", (t) => {
    const dir = mkdtempSync(join(tmpdir(), "ferelix-report-"));
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    for (const early of [true, false]) {
        const args = ["clients/web/tests/visual/report.mjs"];
        if (early) args.push("--web-only");
        const result = spawnSync(process.execPath, args, {
            encoding: "utf8",
            env: { ...process.env, FERELIX_VISUAL_DIR: dir, GITHUB_STEP_SUMMARY: "" },
        });
        assert.equal(result.status, 1, result.stderr);
        assert.match(result.stdout, /FAIL · Missing capture/);
        const html = readFileSync(join(dir, "index.html"), "utf8");
        for (const platform of ["Web desktop", "Web mobile", "Web TV / Samsung"]) {
            assert.ok(html.includes(platform));
        }
        for (const platform of ["Android TV", "Android touch", "Windows", "Linux"]) {
            assert.equal(html.includes(platform), !early);
            assert.equal(result.stdout.includes(platform), !early);
        }
    }
});
