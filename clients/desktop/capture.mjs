import { launch } from "./tests/webview.mjs";
import { once } from "node:events";
import { mkdir, mkdtemp, writeFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { resolve } from "node:path";
import {
  fixtureServer,
  fixtureState,
  grant,
} from "../web/tests/visual/catalogue.mjs";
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
  app = await launch(profile);
  const { page } = app;
  await page.waitForFunction(() => !!window.ferelixDesktop);
  if (
    !(await page.evaluate(() => window.ferelixDesktop.info())).capabilities
      .length
  )
    throw Error("libmpv unavailable");
  // The router may already have redirected the empty profile to /login.
  const base = await page.evaluate(() => new URL("/", location.href).href);
  console.log(
    "WebView",
    base,
    await page.evaluate(() => [location.origin, innerWidth, innerHeight]),
  );
  await page.evaluate(
    (data) => localStorage.setItem("ferelix.account.1", JSON.stringify(data)),
    grant,
  );
  const screens = [
    ["home", "", "[aria-valuenow='42']"],
    ["settings", "settings", "#preferred-audio"],
    ["movie", "items/1", "#audio-stream"],
    ["series", "items/2", ".item-card"],
    ["search", "search?q=night", ".item-card"],
    ["login-native", "login", "aside canvas"],
    ["player", "tests/visual/player.html", "[role=timer]"],
  ];
  for (const [name, path, selector] of screens) {
    console.log(platform, name);
    await page.goto(new URL(path, base).href);
    await page.evaluate((windows) => {
      const style = document.createElement("style");
      style.textContent =
        (windows
          ? "html,body{font-family:Arial,sans-serif!important}"
          : "html,body{font-family:Liberation Sans,sans-serif!important}") +
        "*{animation:none!important;transition:none!important;caret-color:transparent}";
      document.head.append(style);
    }, platform === "windows");
    await page.waitForFunction(
      (selector) => !!document.querySelector(selector),
      selector,
    );
    await page.evaluate(async () => {
      await document.fonts.ready;
      await Promise.all(
        [...document.images].map((img) => {
          img.loading = "eager";
          return img.decode();
        }),
      );
    });
    await page.evaluate(
      () =>
        new Promise((r) =>
          requestAnimationFrame(() => requestAnimationFrame(() => r(true))),
        ),
    );
    await page.screenshot({
      path: resolve(dir, name + ".png"),
      animations: "disabled",
    });
    if (name === "settings") {
      const selector = await page.evaluate(() => {
        const input = [...document.querySelectorAll("label")]
          .find((el) => /passthrough/i.test(el.textContent))
          ?.querySelector("input");
        if (!input) throw Error("passthrough absent");
        input.id = "check-passthrough";
        input.focus();
        return "#check-passthrough";
      });
      await page.keyboard.press("Space");
      await page.waitForFunction(
        (s) => document.querySelector(s).checked,
        selector,
      );
      await page.click(selector);
      await page.waitForFunction(
        (s) => !document.querySelector(s).checked,
        selector,
      );
    }
  }
  if (playback) await playback(page, base);
} catch (error) {
  if (app)
    console.error(
      await app.page
        .evaluate(() => [
          location.pathname,
          document.body.innerText.slice(0, 350),
        ])
        .catch(() => null),
    );
  throw error;
} finally {
  await app?.close();
  api.close();
  await rm(profile, {
    recursive: true,
    force: true,
    maxRetries: 12,
    retryDelay: 200,
  });
}
