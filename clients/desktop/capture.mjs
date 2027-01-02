import { createRequire } from "node:module";
import { once } from "node:events";
import { mkdir, mkdtemp, writeFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { resolve } from "node:path";
import {
  fixtureServer,
  fixtureState,
  grant,
} from "../web/tests/visual/catalogue.mjs";
import { installFonts } from "../web/tests/visual/fonts.mjs";
const require = createRequire(import.meta.url);
const { _electron } = require("../web/node_modules/playwright");
const api = fixtureServer(fixtureState()).listen(0, "127.0.0.1");
const playback = process.env.FERELIX_TEST_MEDIA
  ? (await import("./tests/direct.mjs")).serve(
      api,
      process.env.FERELIX_TEST_MEDIA,
    )
  : null;
await once(api, "listening");
const profile = await mkdtemp(resolve(tmpdir(), "ferelix-"));
const platform = process.platform === "win32" ? "windows" : "linux";
const dir = resolve("../../.visual", platform);
await mkdir(dir, { recursive: true });
await writeFile(
  resolve(profile, "server.txt"),
  "http://127.0.0.1:" + api.address().port,
);
let app;
try {
  app = await _electron.launch({
    executablePath: require("electron"),
    args: [
      ".",
      "--user-data-dir=" + profile,
      "--disable-gpu",
      "--no-sandbox",
      "--lang=en-US",
      "--force-device-scale-factor=1",
      "--font-render-hinting=none",
    ],
  });
  const page = await app.firstWindow();
  if (
    !(await page.evaluate(() => window.ferelixDesktop.info())).capabilities
      .length
  )
    throw Error("libmpv unavailable");
  await app.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows()[0].setContentSize(1280, 800),
  );
  page.on("pageerror", (error) => console.error(error.message));
  await page.evaluate(
    (data) => localStorage.setItem("ferelix.account.1", JSON.stringify(data)),
    grant,
  );
  for (const [name, path, selector] of [
    ["home", "", "[aria-valuenow='42']"],
    ["settings", "settings", "#preferred-audio"],
    ["movie", "items/1", "#audio-stream"],
    ["series", "items/2", ".item-card"],
    ["search", "search?q=night", ".item-card"],
    ["player", "tests/visual/player.html", "[role=timer]"],
  ]) {
    console.log(platform, name);
    await page.goto("ferelix://app/" + path);
    if (platform === "linux") await installFonts(page);
    else
      await page.addStyleTag({
        content: "html,body{font-family:Arial,sans-serif!important}",
      });
    await page.addStyleTag({
      content:
        "*{animation:none!important;transition:none!important;caret-color:transparent}",
    });
    await page.locator(selector).first().waitFor({ timeout: 10000 });
    await page.evaluate(async () => {
      await document.fonts.ready;
      await Promise.all(
        [...document.images].map((img) => {
          img.loading = "eager";
          return img.decode();
        }),
      );
    });
    await page.screenshot({
      path: resolve(dir, name + ".png"),
      animations: "disabled",
    });
    if (name === "settings") {
      const box = page
        .locator("label")
        .filter({ hasText: /passthrough/i })
        .locator("input");
      await box.focus();
      await page.keyboard.press("Space");
      if (!(await box.isChecked()))
        throw Error("Passthrough keyboard interaction");
      await box.click();
      if (await box.isChecked()) throw Error("Passthrough pointer interaction");
    }
  }
  if (playback) await playback(page);
} finally {
  await app?.close();
  api.close();
  await rm(profile, { recursive: true, force: true });
}
