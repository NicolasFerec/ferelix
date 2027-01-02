import { readFile } from "node:fs/promises";

// Use the same fallback order for every capture, including the packaged widget
// where Vite's node_modules URLs are unavailable.
const files = [
    "../../node_modules/@fontsource/adwaita-sans/files/adwaita-sans-extra-400-normal.woff2",
    "../../node_modules/@fontsource/noto-sans-math/files/noto-sans-math-math-400-normal.woff2",
    "../../node_modules/@fontsource/adwaita-mono/files/adwaita-mono-extra-400-normal.woff2",
    "./DroidSansFallback-symbols.ttf",
];
const sources = await Promise.all(
    files.map(async (file) => {
        const data = await readFile(new URL(file, import.meta.url), "base64");
        return `url(data:font/${file.split(".").pop()};base64,${data})`;
    }),
);

export async function installFonts(page) {
    await page.evaluate(async (sources) => {
        const base = new FontFace("ReferenceSans", 'local("Liberation Sans")');
        await base.load().catch(() => {
            throw new Error("Install Liberation Sans to reproduce the Web references");
        });
        const faces = sources.map((src, i) => new FontFace("Fallback" + i, src));
        await Promise.all(faces.map((face) => face.load()));
        for (const face of faces) document.fonts.add(face);
        const stack = ["'Liberation Sans'", ...faces.map((face) => face.family), "sans-serif"];
        document.documentElement.style.fontFamily = document.body.style.fontFamily = stack.join(", ");
        await document.fonts.ready;
    }, sources);
}
