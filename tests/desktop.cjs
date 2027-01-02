const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const site = process.env.SITE_URL || "http://localhost:8000/";
function release(tag, names) {
  return {
    tag_name: tag, draft: false, prerelease: false, published_at: "2027-01-02",
    assets: names.map(name => ({
      name, state: "uploaded", size: 3456789,
      browser_download_url: "https://github.com/NicolasFerec/ferelix/releases/download/" + encodeURIComponent(tag) + "/" + name,
    })),
  };
}
const exe = "Ferelix-Desktop-1.2.3-x64.exe";
const ui = "ferelix-desktop-1.2.3-x86_64.deb";
const host = "ferelix-desktop-host-1.2.3-x86_64.deb";
const desktop = names => release("desktop/v1.2.3", names);
const server = release("server/v1.0.0", ["ferelix-installer-stable.deb", "Ferelix-Server-1.0.0-win-arm64.exe"]);
const deb = "ferelix-desktop-installer-stable.deb";
const rpm = "ferelix-desktop-installer-stable.rpm";
const full = desktop([exe, exe.replace("x64", "arm64"), deb, rpm]);
const android = release("android/v1.0.1", ["ferelix-android-1.0.1.apk"]);
const tizen = release("tizen/v1.0.2", ["ferelix-tizen-1.0.2.zip"]);

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
  async function load(list, latest) {
    const page = await browser.newPage({ locale: "fr", reducedMotion: "reduce" });
    page.setDefaultTimeout(4000);
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    await page.route("https://api.github.com/**", route => {
      const url = route.request().url();
      const json = url.endsWith("/latest") ? latest : list;
      return route.fulfill(json ? { json } : { status: 403, body: "" });
    });
    await page.goto(site, { waitUntil: "networkidle" });
    assert.deepEqual(errors, []);
    return page;
  }
  try {
    const invalid = desktop([exe, deb, rpm, "Ferelix-Desktop-1.2.2-arm64.exe"]);
    invalid.assets[0].browser_download_url = "https://example.org/" + exe;
    invalid.assets[1].size = 0;
    invalid.assets[2].state = "starter";
    for (const list of [[invalid], [desktop([ui, host, "ferelix-installer-stable.rpm", "ferelix-desktop-installer-preview.deb"])],
      [{ ...full, draft: true }, { ...full, prerelease: true }, { ...full, published_at: null },
       { ...full, tag_name: "desktop/v1.2.3-alpha.1" }], [server], []]) {
      const page = await load(list);
      assert.ok(await page.locator("#downloads").isHidden());
      assert.equal(await page.locator('a[href="#downloads"]:visible').count(), 0);
      await page.close();
    }
    const partial = await load([desktop([exe]), android]);
    assert.ok(await partial.isHidden("#server-downloads"));
    assert.ok(await partial.isHidden('[data-dialog="browser"]'));
    assert.ok(await partial.isVisible(".apk"));
    assert.ok(await partial.isHidden("#client-linux"));
    await partial.click("#client-windows button");
    assert.equal(await partial.locator("#client-installers a").count(), 1);
    assert.equal(await partial.getAttribute("#client-installers a", "href"), full.assets[0].browser_download_url);
    await partial.close();

    for (const file of [deb, rpm]) {
      const release = desktop([file, ui, host]);
      const linux = await load([release]);
      assert.ok(await linux.isHidden("#client-windows"));
      await linux.click("#client-linux button");
      const links = linux.locator("#client-packages a");
      assert.equal(await links.count(), 1);
      assert.equal(await links.getAttribute("href"), release.assets[0].browser_download_url);
      assert.equal(await links.getAttribute("download"), file);
      assert.match(await links.innerText(), /x64 .*ARM64 .*Installation en ligne/);
      await linux.close();
    }

    const onlyServer = await load(undefined, server);
    assert.ok(await onlyServer.isVisible("#windows"));
    assert.ok(await onlyServer.isVisible("#linux"));
    for (const selector of [".tizen", ".apk", "#client-linux", "#client-windows", '[data-dialog="docker"]', '[data-dialog="unraid"]'])
      assert.ok(await onlyServer.isHidden(selector));
    await onlyServer.click("#linux button");
    assert.ok(await onlyServer.isHidden("#rpm"));
    assert.ok(await onlyServer.isVisible("#deb"));
    await onlyServer.close();

    const page = await load([full, android, tizen], { ...server, body: "docker pull ghcr.io/nicolasferec/ferelix-server:1.0.0" });
    for (const width of [320, 420, 768, 1024, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      for (const lang of ["fr", "en"]) {
        await page.click(`.language button[lang="${lang}"]`);
        for (const id of ["client-windows", "client-linux"]) {
          const button = page.locator("#" + id + " button");
          await button.click();
          const menu = page.locator("#" + id + " .packages");
          const bounds = await menu.boundingBox();
          assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= width);
          const links = await menu.locator("a").evaluateAll(items => items.map(a => a.href));
          assert.deepEqual(links.sort(), full.assets.filter(a => a.name.endsWith(".exe") === (id === "client-windows"))
            .map(a => a.browser_download_url).sort());
          await page.keyboard.press("Escape");
          assert.equal(await button.getAttribute("aria-expanded"), "false");
        }
        assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
      }
    }
  } finally { await browser.close(); }
})();
