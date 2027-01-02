import { build } from "../web/node_modules/vite/dist/node/index.js";
import { resolve } from "node:path";
process.chdir("../web");
const input = ["index.html"];
if (process.argv.includes("--fixtures")) input.push("tests/visual/player.html", "tests/visual/controls.html");
await build({
  mode: "visual",
  build: {
    outDir: resolve("../desktop/ui"),
    emptyOutDir: true,
    rollupOptions: { input },
  },
});
