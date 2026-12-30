import { PNG } from "pngjs";
import { expect, it } from "vitest";
import { compare } from "../visual/compare.mjs";

function frame(width = 100, changed = 0) {
    const image = new PNG({ width, height: 100 });
    image.data.fill(255);
    for (let i = 0; i < changed; i++) image.data.fill(0, i * 4, i * 4 + 3);
    return PNG.sync.write(image);
}

it("reports visual differences separately from the acceptance threshold", () => {
    expect(compare(frame(), frame())).toEqual({ status: "Match", changed: false, diff: null });
    expect(compare(frame(), frame(99))).toEqual({ status: "Resized", changed: true });
    expect(compare(frame(), frame(100, 1)).changed).toBe(false);
    const regression = compare(frame(), frame(100, 100));
    expect(regression.changed).toBe(true);
    expect(PNG.sync.read(regression.diff).width).toBe(100);
});
