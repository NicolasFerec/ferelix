const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const site = process.env.SITE_URL || "http://localhost:8000/";
const base = "https://github.com/NicolasFerec/ferelix/releases/download/";
function tizen(version, options = {}) {
  const name = `ferelix-tizen-${version}.zip`;
  return {
    tag_name: "tizen/v" + version, draft: false, prerelease: false, published_at: "2027-01-01",
    assets: [{ name, state: "uploaded", size: 1024, browser_download_url: base + "tizen%2Fv" + version + "/" + name }],
    ...options,
  };
}

(async () => {
  const browser = await chromium.launch();
  try {
    const context = await browser.newContext({ locale: "fr", reducedMotion: "reduce" });
    const page = await context.newPage();
    const stable = tizen("1.2.3");
    const wrong = tizen("1.2.4");
    wrong.assets[0].browser_download_url = "https://example.org/other.zip";
    const list = [tizen("2.0.0", { draft: true }), tizen("1.3.0", { prerelease: true }), wrong, stable, tizen("1.0.0")];
    await context.route("https://api.github.com/**", route => route.fulfill({
      json: route.request().url().endsWith("/latest") ? {
        tag_name: "server/v2.0.0", body: "docker pull ghcr.io/nicolasferec/ferelix-server:2.0.0",
        draft: false, prerelease: false, published_at: "2027-01-01", assets: [],
      } : list,
    }));
    const zip = stable.assets[0];
    await context.route(zip.browser_download_url, route => route.fulfill({
      contentType: "application/zip", headers: { "Content-Disposition": "attachment; filename=" + zip.name }, body: "fixture",
    }));
    await page.goto(site, { waitUntil: "networkidle" });
    const button = page.locator(".tizen");
    assert.equal(await button.getAttribute("href"), zip.browser_download_url);
    assert.equal((await button.textContent()).trim(), "Samsung");
    assert.equal(await button.locator("svg").getAttribute("fill"), "currentColor");
    assert.equal(await button.locator("svg image").getAttribute("href"), "assets/samsung.svg");
    assert.equal(await page.getAttribute("#client-description a", "href"), "samsung.html");
    assert.equal((await button.textContent()).trim(), "Samsung");
    assert.match(await button.getAttribute("aria-label"), /Samsung.*1\.2\.3/);
    const [download, guide] = await Promise.all([
      page.waitForEvent("download"), context.waitForEvent("page"), button.click(),
    ]);
    assert.equal(download.suggestedFilename(), zip.name);
    await guide.waitForURL("**/samsung.html");
    await guide.waitForSelector("#zip");
    assert.equal(await guide.getAttribute("#zip", "href"), zip.browser_download_url);
    await guide.locator("summary").nth(4).click();
    await guide.fill("#ip", "192.168.1.999");
    assert.ok(await guide.locator("#ready").isHidden());
    await guide.fill("#ip", "192.168.1.40");
    assert.equal(await guide.textContent("#command"), ".\\install.ps1 -Tv 192.168.1.40 -Profile Ferelix");
    await guide.selectOption("#os", "Linux");
    assert.equal(await guide.textContent("#command"), "bash install.sh --tv 192.168.1.40 --profile Ferelix");
    await guide.fill("#profile", "FerelixTV");
    assert.equal(await guide.textContent("#command"), "bash install.sh --tv 192.168.1.40 --profile FerelixTV");
    await guide.selectOption("#os", "Windows");
    assert.equal(await guide.textContent("#command"), ".\\install.ps1 -Tv 192.168.1.40 -Profile FerelixTV");
    await guide.fill("#profile", "wrong; echo test");
    assert.equal(await guide.textContent("#command"), "");
    assert.ok(await guide.locator("#ready").isHidden());
    await guide.fill("#profile", "FerelixTV");
    for (const width of [320, 1440]) {
      await guide.setViewportSize({ width, height: 900 });
      for (const lang of ["fr", "en"]) {
        await guide.click(`.language button[lang="${lang}"]`);
        await guide.evaluate(() => document.querySelectorAll("details").forEach(d => d.open = true));
        assert.ok(await guide.evaluate(() => document.body.scrollWidth <= innerWidth));
        assert.doesNotMatch(await guide.innerText("body"), /node\.js|pnpm/i);
      }
    }
  } finally { await browser.close(); }
})();
