// Use the same local server and Playwright setup as tests/language.cjs.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const site = process.env.SITE_URL || "http://localhost:8000/";
const base = "https://github.com/NicolasFerec/ferelix/releases/download/";
const alpha = "0.1.0-alpha.15";

async function check(browser, width, response) {
  const page = await browser.newPage({
    locale: "fr", reducedMotion: "reduce", viewport: { width, height: 900 },
  });
  await page.route("https://api.github.com/**", (route) => route.fulfill(response));
  await page.goto(site, { waitUntil: "networkidle" });
  for (const lang of ["fr", "en"]) {
    await page.click(`.language button[lang="${lang}"]`);
    assert.equal(await page.locator("#server-version").textContent(), alpha);
    assert.equal(await page.locator(".apk:visible").count(), 2);
    for (const link of await page.locator(".apk").all()) {
      assert.equal(await link.getAttribute("href"), base + `android/v${alpha}/ferelix-android-${alpha}.apk`);
    }
    for (const id of ["cmd", "template"]) {
      assert.ok((await page.textContent("#" + id)).includes("ferelix-server:" + alpha));
    }
    for (const [platform, files] of Object.entries({
      windows: { x64: `Ferelix-Server-${alpha}-win-x64.exe`, arm64: `Ferelix-Server-${alpha}-win-arm64.exe` },
      linux: { deb: "ferelix-installer-preview.deb", rpm: "ferelix-installer-preview.rpm" },
    })) {
      const button = page.locator(`#${platform} button`);
      await button.click();
      const bounds = await page.locator(".packages:visible").boundingBox();
      assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= width);
      for (const [id, file] of Object.entries(files)) {
        const link = page.locator("#" + id);
        assert.ok(await link.isVisible());
        assert.equal(await link.getAttribute("href"), base + `server/v${alpha}/${file}`);
      }
      await page.keyboard.press("Escape");
      assert.equal(await button.getAttribute("aria-expanded"), "false");
    }
    assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
  }
  await page.close();
}

function android(version, prerelease) {
  return {
    tag_name: "android/v" + version, prerelease, published_at: "2026-12-30",
    assets: [{ name: `ferelix-android-${version}.apk`, state: "uploaded", size: 8388608 }],
  };
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
  try {
    await check(browser, 320, { status: 403, body: "" });
    await check(browser, 1440, { json: [
      android("0.1.0-alpha.16", true),
      { ...android("0.2.0", false), draft: true },
      android(alpha, true),
    ] });
    const page = await browser.newPage();
    await page.route("https://api.github.com/**", (route) =>
      route.fulfill({ json: [android("0.1.0", false)] }));
    await page.goto(site, { waitUntil: "networkidle" });
    assert.equal(await page.textContent("#android-version"), "0.1.0");
    assert.equal(await page.textContent("#server-version"), alpha);
    assert.equal(await page.locator(".apk").first().getAttribute("href"),
      base + "android/v0.1.0/ferelix-android-0.1.0.apk");
  } finally {
    await browser.close();
  }
})();
