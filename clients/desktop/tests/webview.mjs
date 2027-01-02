import { spawn } from "node:child_process";
import { createServer } from "node:net";
import { writeFile } from "node:fs/promises";
import { setTimeout as sleep } from "node:timers/promises";
import { resolve } from "node:path";
import { chromium } from "../../web/node_modules/playwright/index.mjs";

async function until(fn, timeout = 15000) {
  const end = Date.now() + timeout;
  do {
    const result = await fn();
    if (result) return result;
    await sleep(100);
  } while (Date.now() < end);
  throw Error("WebView did not become ready");
}

export async function launch(profile) {
  const windows = process.platform === "win32";
  const binary = resolve(
    process.env.CARGO_TARGET_DIR || "src-tauri/target",
    "debug",
    "ferelix-desktop" + (windows ? ".exe" : ""),
  );
  const socket = createServer();
  await new Promise((done) => socket.listen(0, "127.0.0.1", done));
  const port = socket.address().port;
  await new Promise((done) => socket.close(done));
  const url = "http://127.0.0.1:" + port;
  const child = spawn(
    windows ? binary : "WebKitWebDriver",
    windows ? [] : ["--port=" + port],
    {
      stdio: "inherit",
      env: {
        ...process.env,
        FERELIX_PROFILE: profile,
        TAURI_WEBVIEW_AUTOMATION: "true",
        FERELIX_DEBUG_PORT: String(port),
      },
    },
  );
  try {
    await until(
      () =>
        fetch(url + (windows ? "/json/version" : "/status"))
          .then((r) => r.ok)
          .catch(() => false),
      45000,
    );
    if (windows) {
      const targets = await fetch(url + "/json/list").then((r) => r.json());
      console.log(
        "WebView2 targets",
        targets.map((t) => [t.type, t.url]),
      );
      const browser = await chromium.connectOverCDP(url);
      const page = await until(() =>
        browser
          .contexts()
          .flatMap((c) => c.pages())
          .find((p) => p.url().startsWith("http://tauri.localhost/")),
      );
      await page.setViewportSize({ width: 1280, height: 800 });
      page.on("pageerror", (err) => console.error(err.message));
      return {
        page,
        close: async () => {
          await browser.close();
          child.kill();
        },
      };
    }
    const request = async (path, body, method = body ? "POST" : "GET") => {
      const response = await fetch(url + path, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal: AbortSignal.timeout(45000),
      }).catch((cause) => {
        throw new Error("WebKitWebDriver " + method + " " + path, { cause });
      });
      const { value } = await response.json();
      if (!response.ok)
        throw Error(path + " " + JSON.stringify(value).slice(0, 350));
      return value;
    };
    const { sessionId } = await request("/session", {
      capabilities: { alwaysMatch: { "webkitgtk:browserOptions": { binary } } },
    });
    const run = (path, body, method) =>
      request("/session/" + sessionId + path, body, method);
    const evaluate = (fn, arg) =>
      run("/execute/async", {
        script: `
      const done=arguments[arguments.length-1];
      Promise.resolve().then(()=> (${fn})(arguments[0])).then(v=>done({result:v??null}),e=>done({error:String(e)}))`,
        args: [arg ?? null],
      }).then((r) => {
        if (r.error) throw Error(r.error);
        return r.result;
      });
    const page = {
      evaluate,
      waitForFunction: (fn, arg, options) =>
        until(() => evaluate(fn, arg), options?.timeout),
      goto: (url) => run("/url", { url }),
      keyboard: {
        press: () =>
          run("/actions", {
            actions: [
              {
                type: "key",
                id: "keyboard",
                actions: [
                  { type: "keyDown", value: " " },
                  { type: "keyUp", value: " " },
                ],
              },
            ],
          }),
      },
      screenshot: async ({ path }) =>
        writeFile(path, Buffer.from(await run("/screenshot"), "base64")),
      click: async (selector) => {
        const el = await run("/element", {
          using: "css selector",
          value: selector,
        });
        await run("/element/" + Object.values(el)[0] + "/click", {});
      },
    };
    return {
      page,
      close: async () => {
        try {
          await run("", undefined, "DELETE");
        } finally {
          child.kill();
        }
      },
    };
  } catch (e) {
    child.kill();
    throw e;
  }
}
