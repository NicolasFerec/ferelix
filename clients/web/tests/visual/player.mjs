import assert from "node:assert/strict";
import { resolve } from "node:path";

async function flags(container, expected) {
    const images = container.locator("img");
    assert.equal(await images.count(), expected.length);
    for (const [index, region] of expected.entries()) {
        const image = images.nth(index);
        await image.evaluate((img) => img.decode());
        assert.ok(await image.isVisible());
        assert.match(await image.getAttribute("src"), new RegExp(`/${region}(?:-[^/]+)?\\.svg`));
    }
}

// Exercise the same visible controls in both responsive layouts, Web TV and the Samsung package.
export async function checkPlayer(page, dir, tvCapture) {
    const tv = !!tvCapture;
    const bar = page.locator(tv ? ".transport" : "#player");
    const button = (name) => bar.getByRole("button", { name });
    assert.equal(await button(/^Stop$/i).count(), 0);
    assert.ok(await button(/Original/).isVisible());
    await flags(button(/^Audio/), ["gb"]);
    await flags(button(/^Subtitles/), ["fr"]);
    for (const [name, pattern, regions] of [
        ["audio", /^Audio/, ["gb", "fr"]],
        ["subtitles", /^Subtitles/, ["fr", "gb"]],
        ["quality", /Original/, []],
    ]) {
        const trigger = button(pattern);
        await trigger.click();
        const menu = page.locator(tv ? ".choices" : "fieldset:visible");
        await menu.waitFor({ timeout: 3000 });
        await flags(menu, regions);
        if (name === "quality") {
            assert.match(await menu.innerText(), /Original/);
            assert.match(await menu.innerText(), /720p/);
            assert.doesNotMatch(await menu.innerText(), /Auto/i);
        }
        if (tvCapture) await tvCapture(`controls-${name}`);
        else await page.screenshot({ path: resolve(dir, `controls-${name}.png`) });
        if (tv) await page.keyboard.press("Escape");
        else await menu.locator("button").first().press("Escape");
        await menu.waitFor({ state: "hidden", timeout: 3000 });
        if (tv) assert.ok(await trigger.evaluate((el) => el === document.activeElement));
    }
}
