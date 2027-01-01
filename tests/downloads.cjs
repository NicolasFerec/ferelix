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
    assert.ok(await page.locator(".products .apk").isVisible());
    const guide = page.locator("#client-downloads .tizen");
    assert.ok(await guide.isVisible());
    assert.equal(await guide.getAttribute("download"), null);
    assert.equal(await guide.getAttribute("href"), "https://github.com/NicolasFerec/ferelix/blob/main/docs/tizen/README.md#archive");
    assert.equal(await guide.textContent().then(s => s.trim()), lang === "fr" ? "TV Samsung · Guide d’installation" : "Samsung TV · Installation guide");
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

async function recommendation(browser, os, ua, hints, file, platform) {
  const page = await browser.newPage({ locale: "fr", userAgent: ua, reducedMotion: "reduce" });
  await page.addInitScript(({ os, hints }) => {
    Object.defineProperty(navigator, "platform", { value: os });
    Object.defineProperty(navigator, "userAgentData", {
      value: hints && {
        platform: os,
        async getHighEntropyValues() {
          if (hints === "blocked") throw new Error("Blocked");
          return hints;
        },
      },
    });
  }, { os, hints });
  await page.route(endpoint, (route) => route.fulfill({ json: latest() }));
  await page.goto(site);
  await page.waitForSelector("#recommended");
  const primary = page.locator("#recommended");
  const all = page.locator("#all-downloads");
  if (platform) {
    assert.equal(await page.locator("#server-downloads .choices > :first-child").getAttribute("id"), platform);
    if (file) assert.equal(await page.locator("#" + platform + " .packages a").first().getAttribute("id"), file);
  }
  if (file) {
    const expected = page.locator(file === "apk" ? ".products .apk" : "#" + file);
    assert.equal(await primary.getAttribute("href"), await expected.getAttribute("href"));
  } else if (platform) {
    await primary.click();
    assert.ok(await page.locator("#" + platform + " .packages").isVisible());
    await page.keyboard.press("Escape");
  } else {
    assert.equal(await primary.getAttribute("href"), "#downloads");
  }
  if (platform || file) {
    assert.match(await primary.innerText(), platform ? /Télécharger le serveur/ : /Télécharger l’application Android/);
    if (file === "arm64") assert.match(await primary.innerText(), /Windows ARM64/);
    assert.ok(await all.isVisible());
    assert.equal(await all.getAttribute("href"), "#downloads");
    await page.click('.language button[lang="en"]');
    assert.equal(await all.innerText(), "All downloads");
    await all.click();
    await page.waitForURL("**/#downloads");
  }
  assert.equal(await page.locator(".platform .packages a[href]").count(), 4);
  assert.ok(await page.locator(".products .apk").isVisible());
  await page.close();
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
  try {
    for (const scenario of [
      ["Windows", "Win64", { architecture: "arm", bitness: "64" }, "arm64", "windows"],
      ["Windows", "Win64", { architecture: "x86", bitness: "64" }, "x64", "windows"],
      ["Windows", "Win64", "blocked", null, "windows"],
      ["Win32", "Windows NT 10.0; Win64; x64; Firefox", null, "x64", "windows"],
      ["Linux", "Ubuntu; Linux x86_64", null, "deb", "linux"],
      ["Linux", "Fedora; Linux x86_64", null, "rpm", "linux"],
      ["Linux", "Linux x86_64", null, null, "linux"],
      ["Linux", "Linux; Android 15", null, "apk"],
      ["MacIntel", "Macintosh"],
    ]) await recommendation(browser, ...scenario);
    for (const width of [320, 1440]) await check(browser, width, { json: latest() });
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
      assert.ok(await page.locator("#recommended").isHidden());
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
        assert.equal(await split.getAttribute("#recommended", "href"), android.assets[0].browser_download_url);
        assert.match(await split.innerText("#recommended"), /0\.2\.0/);
      }
      await split.close();
    }
    const page = await browser.newPage({ userAgent: "Ubuntu Linux" });
    const release = latest("any-public-name");
    release.assets = release.assets.filter(a => !a.name.includes("installer"));
    await page.route(endpoint, route => route.fulfill({ json: release }));
    await page.goto(site);
    await page.waitForSelector("#recommended");
    assert.equal(await page.textContent("#android-version"), "any-public-name");
    assert.ok(await page.locator("#linux").isHidden());
    await page.click("#recommended");
    assert.ok(await page.locator("#docker").isVisible());
    assert.match(await page.textContent("#cmd"), /ferelix-server:0.1.0-alpha.15/);
  } finally {
    await browser.close();
  }
})();
