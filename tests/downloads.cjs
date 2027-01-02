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
    const button = page.locator(".actions a");
    assert.equal(await button.count(), 1);
    assert.equal(await button.innerText(), lang === "fr" ? "Téléchargement" : "Download");
    assert.equal(await button.getAttribute("href"), "#downloads");
    assert.equal(await button.getAttribute("download"), null);
    await button.click();
    await page.waitForURL("**/#downloads");
    assert.deepEqual(await page.locator("#server-downloads .choices > *").evaluateAll(
      items => items.map(item => item.dataset.dialog || item.id)
    ), ["docker", "unraid", "linux", "windows"]);
    assert.equal(await page.locator("#server-version").textContent(), alpha);
    assert.ok(await page.locator(".products .apk").isVisible());
    const guide = page.locator("#client-downloads .tizen");
    assert.ok(await guide.isVisible());
    assert.equal(await guide.getAttribute("download"), null);
    assert.equal(await guide.getAttribute("href"), "samsung.html");
    assert.equal((await guide.textContent()).trim(), "Samsung");
    assert.equal(await guide.locator("svg").getAttribute("fill"), "currentColor");
    assert.equal(await guide.locator("svg image").getAttribute("href"), "assets/samsung.svg");
    assert.equal(await page.locator('[data-dialog="browser"]').innerText(), "Web");
    assert.equal(await page.locator(".apk").innerText(), "Android");
    for (const link of await page.locator(".apk").all()) {
      assert.equal(await link.getAttribute("href"), base + `v${alpha}/ferelix-android-${alpha}.apk`);
    }
    for (const id of ["cmd", "template"]) {
      assert.ok((await page.textContent("#" + id)).includes("ferelix-server:" + alpha));
    }
    for (const [platform, files] of Object.entries({
      windows: { x64: `Ferelix-Server-${alpha}-win-x64.exe`, arm64: `Ferelix-Server-${alpha}-win-arm64.exe` },
      linux: { deb: "ferelix-installer-stable.deb", rpm: "ferelix-installer-stable.rpm" },
    })) {
      const button = page.locator(`#${platform} button`);
      await button.click();
      const bounds = await page.locator(".packages:visible").boundingBox();
      assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= width);
      for (const [id, file] of Object.entries(files)) {
        const link = page.locator("#" + id);
        assert.ok(await link.isVisible());
        assert.equal(await link.getAttribute("href"), base + `v${alpha}/${file}`);
      }
      await page.keyboard.press("Escape");
      assert.equal(await button.getAttribute("aria-expanded"), "false");
    }
    assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
  }
  await page.close();
}

const endpoint = "https://api.github.com/repos/NicolasFerec/ferelix/releases/latest";
function latest(tag = "v" + alpha) {
  return {
    tag_name: tag, draft: false, prerelease: false, published_at: "2026-12-30",
    body: "docker pull ghcr.io/nicolasferec/ferelix-server:" + alpha,
    assets: [
      `ferelix-android-${alpha}.apk`,
      `Ferelix-Server-${alpha}-win-x64.exe`,
      `Ferelix-Server-${alpha}-win-arm64.exe`,
      "ferelix-installer-stable.deb", "ferelix-installer-stable.rpm",
    ].map(name => ({
      name, state: "uploaded", size: 8388608, browser_download_url: base + tag + "/" + name,
    })),
  };
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
  try {
    for (const width of [320, 768, 1024, 1440]) await check(browser, width, { json: latest() });
    for (const response of [
      { status: 403, body: "" },
      { status: 404, body: "" },
      { json: { ...latest(), draft: true } },
      { json: { ...latest(), prerelease: true } },
      { json: { ...latest(), body: "", assets: [] } },
    ]) {
      const page = await browser.newPage();
      await page.route(endpoint, route => route.fulfill(response));
      await page.goto(site, { waitUntil: "networkidle" });
      assert.ok(await page.locator("#downloads").isHidden());
      assert.ok(await page.locator(".actions a").isHidden());
      await page.close();
    }
    for (const available of [true, false]) {
      const split = await browser.newPage({ userAgent: "Android 15", locale: "fr" });
      const server = latest("server/v0.1.0");
      server.assets = server.assets.filter(a => !a.name.endsWith(".apk"));
      const android = latest("android/v0.2.0");
      android.assets = android.assets.filter(a => a.name.endsWith(".apk")).map(a => ({
        ...a, name: "ferelix-android-0.2.0.apk",
        browser_download_url: base + "android/v0.2.0/ferelix-android-0.2.0.apk",
      }));
      await split.route(endpoint, route => route.fulfill({ json: server }));
      await split.route(endpoint.replace("/latest", "?per_page=100"), route => route.fulfill({
        json: [{ ...android, prerelease: true }, { ...android, draft: true }, server, ...(available ? [android] : [])],
      }));
      await split.goto(site, { waitUntil: "networkidle" });
      assert.ok(await split.locator(".tizen").isVisible());
      assert.equal(await split.textContent("#server-version"), "0.1.0");
      assert.equal(await split.locator(".products .apk").isVisible(), available);
      assert.equal(await split.textContent("#android-version"), available ? "0.2.0" : "");
      if (available) {
        assert.equal(await split.getAttribute(".products .apk", "href"), android.assets[0].browser_download_url);
        assert.equal(await split.getAttribute(".actions a", "href"), "#downloads");
      }
      await split.close();
    }
    const page = await browser.newPage({ userAgent: "Ubuntu Linux" });
    const release = latest("any-public-name");
    release.assets = release.assets.filter(a => !a.name.includes("installer"));
    await page.route("https://api.github.com/**", route => route.fulfill({ json: release }));
    await page.goto(site);
    await page.waitForSelector(".actions a");
    assert.equal(await page.textContent("#android-version"), "any-public-name");
    assert.ok(await page.locator("#linux").isHidden());
    await page.click('[data-dialog="docker"]');
    assert.ok(await page.locator("#docker").isVisible());
    assert.match(await page.textContent("#cmd"), /ferelix-server:0.1.0-alpha.15/);
  } finally {
    await browser.close();
  }
})();
