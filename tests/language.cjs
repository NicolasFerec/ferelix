// Serve the site on localhost with python3 -m http.server 8000.
// Run with node tests/language.cjs using Playwright and its Chromium browser.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function check(browser, locale, expected, blocked = false) {
  const page = await browser.newPage({ locale, reducedMotion: "reduce" });
  await page.route("https://api.github.com/**", (route) => route.fulfill({ json: [] }));
  if (blocked) {
    await page.addInitScript(() => {
      Object.defineProperty(window, "localStorage", {
        get() { throw new Error("Storage blocked"); },
      });
    });
  }
  async function verify(lang) {
    assert.equal(await page.locator("html").getAttribute("lang"), lang);
    assert.equal(await page.locator('[aria-pressed="true"]').getAttribute("lang"), lang);
    assert.equal(await page.locator("h1:visible").count(), 1);
  }

  await page.goto(process.env.SITE_URL || "http://localhost:8000/");
  await verify(expected);
  if (!blocked)
    assert.equal(await page.evaluate(() => localStorage.getItem("ferelix.language")), null);

  const other = expected === "fr" ? "en" : "fr";
  await page.click(`.language button[lang="${other}"]`);
  await verify(other);
  assert.match(await page.textContent("#cmd"), other === "en" ? /path\/to/ : /chemin\/vers/);
  await page.reload();
  await verify(blocked ? expected : other);
  await page.click('footer a[href="privacy.html"]');
  await page.waitForURL("**/privacy.html");
  await verify(blocked ? expected : other);
  await page.click(`.language button[lang="${expected}"]`);
  await page.goBack();
  await verify(expected);
  await page.close();
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
  try {
    await check(browser, "fr-CA", "fr");
    await check(browser, "en-GB", "en");
    await check(browser, "de-DE", "en");
    await check(browser, "fr-FR", "fr", true);
  } finally {
    await browser.close();
  }
})();
