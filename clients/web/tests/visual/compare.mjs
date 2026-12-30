import pixelmatch from "pixelmatch";
import { PNG } from "pngjs";

export function compare(before, after) {
    const a = PNG.sync.read(before),
        b = PNG.sync.read(after);
    const { width, height } = a;
    if (width !== b.width || height !== b.height) return { status: "Resized", changed: true };
    const diff = new PNG({ width, height });
    const count = pixelmatch(a.data, b.data, diff.data, width, height, { threshold: 0.1 });
    const rate = count / (width * height);
    return {
        status: count ? `${(rate * 100).toFixed(3)}%` : "Match",
        changed: rate > 0.001,
        diff: count ? PNG.sync.write(diff) : null,
    };
}
