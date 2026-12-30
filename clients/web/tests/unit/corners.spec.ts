import { globSync, readFileSync } from "node:fs";
import { expect, it } from "vitest";

import tokens from "../../../../design/foundations/tokens.json";

it("keeps all Tailwind corner sizes on the shared radius", () => {
    const theme = readFileSync("src/style.css", "utf8");
    expect(theme).toContain('@import "./tokens.css"');
    expect(readFileSync("src/tokens.css", "utf8")).toContain(`--ui-radius: ${tokens.radius}px;`);
    for (const size of ["", "-xs", "-sm", "-md", "-lg", "-xl", "-2xl", "-3xl", "-4xl"]) {
        expect(theme).toContain(`--radius${size}: var(--ui-radius);`);
    }
});

it("prevents individual views from overriding the shared radius", () => {
    const views = globSync("src/**/*.vue");
    expect(views.length).toBeGreaterThan(0);
    for (const file of [...views, "src/style.css"]) {
        const source = readFileSync(file, "utf8");
        expect(source, file).not.toMatch(/\brounded(?:-[a-z]+)?-\[/);
        for (const [, radius] of source.matchAll(/border[-a-z]*radius:\s*([^;}]+)/g)) {
            expect(["var(--ui-radius)", "50%", "0"], file).toContain(radius.trim());
        }
    }
});
