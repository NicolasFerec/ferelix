import { fixtureServer, grant } from "../../web/tests/visual/catalogue.mjs";
import {
  createReadStream,
  readFileSync,
  statSync,
  writeFileSync,
  mkdirSync,
} from "node:fs";
import { once } from "node:events";
import { spawn, execFileSync } from "node:child_process";
import { resolve } from "node:path";
import { createInterface } from "node:readline";
import assert from "node:assert/strict";

const file = resolve(process.argv[2]);
const size = statSync(file).size;
const dir = resolve(
  "target/probe",
  process.env.FERELIX_TEST_PQ === "1" ? "pq" : "auto",
);
mkdirSync(dir, { recursive: true });
const api = fixtureServer();
const [catalogue] = api.listeners("request");
api.removeListener("request", catalogue);
let closed = false,
  authenticated = false,
  streamed = false;
const positions = [];
api.on("request", async (req, res) => {
  const url = new URL(req.url, "http://localhost");
  const path = url.pathname.slice("/api/v1".length);
  function json(value) {
    res.setHeader("Content-Type", "application/json");
    res.end(JSON.stringify(value));
  }
  if (path === "/auth/login") {
    authenticated = true;
    return json(grant);
  }
  if (path === "/stream/9") {
    assert.equal(url.searchParams.get("media_token"), "scoped");
    assert.equal(url.searchParams.get("session_id"), "s");
    assert(!req.headers.authorization);
    streamed = true;
    const start = Number(req.headers.range?.match(/^bytes=(\d+)-/)?.[1] ?? 0);
    if (start >= size) {
      res.writeHead(416);
      return res.end();
    }
    res.writeHead(206, {
      "Content-Type": "video/x-matroska",
      "Content-Range": `bytes ${start}-${size - 1}/${size}`,
      "Content-Length": size - start,
      "Accept-Ranges": "bytes",
    });
    return createReadStream(file, { start }).pipe(res);
  }
  assert.equal(req.headers.authorization, "Bearer offline");
  if (path === "/auth/logout") {
    res.writeHead(204);
    return res.end();
  }
  if (req.method === "GET") return catalogue(req, res);
  if (req.method === "DELETE" && path === "/playback-sessions/s") {
    closed = true;
    res.writeHead(204);
    return res.end();
  }
  let raw = "";
  for await (const chunk of req) raw += chunk;
  const body = JSON.parse(raw);
  if (path === "/playback-sessions") {
    assert.equal(body.media_file_id, 9);
    return json({ id: "s", media_access_token: "scoped" });
  }
  if (path === "/start-stream/9") {
    assert.equal(body.PlaybackSessionId, "s");
    assert.equal(body.PlaybackGeneration, 1);
    assert(
      body.DeviceProfile.DirectPlayProfiles[0].VideoCodec.split(",").includes(
        "hevc",
      ),
    );
    return json({
      method: "direct_play",
      url: "/api/v1/stream/9?session_id=s",
    });
  }
  if (path === "/playback-sessions/s/heartbeat") {
    assert.equal(body.playback_generation, 1);
    positions.push(body.position_seconds);
    return json({ kicked: false });
  }
  assert.fail(path);
});
api.listen(0, "127.0.0.1");
await once(api, "listening");
const program = resolve("target/release/ferelix-native");
const hz = Number(execFileSync("getconf", ["CLK_TCK"]));
const child = spawn(program, ["--probe", String(api.address().port)], {
  cwd: dir,
  stdio: ["ignore", "pipe", "inherit"],
});
const start = performance.now();
const stats = [];
const samples = { idle: [], playing: [] };
let phase;
function measure() {
  if (!phase) return;
  try {
    const read = (path) => readFileSync(`/proc/${child.pid}/${path}`, "utf8");
    const ticks = read("stat").split(" ");
    const mem = read("smaps_rollup");
    const kib = (key) =>
      Number(mem.match(new RegExp("^" + key + ": +([0-9]+)", "m"))[1]);
    samples[phase].push({
      ms: performance.now() - start,
      ticks: Number(ticks[13]) + Number(ticks[14]),
      rss: kib("Rss"),
      pss: kib("Pss"),
      private: kib("Private_Clean") + kib("Private_Dirty"),
    });
  } catch {
    /* Process terminated between reads. */
  }
}
const timer = setInterval(measure, 250);
const timeout = setTimeout(() => child.kill(), 45000);
createInterface({ input: child.stdout }).on("line", (line) => {
  console.log(line);
  if (line === "IDLE") phase = "idle";
  if (line.startsWith("PLAYING ")) phase = "playing";
  if (line === "END") phase = null;
  if (line.startsWith("STATS ")) stats.push(JSON.parse(line.slice(6)));
});
try {
  const [code] = await once(child, "exit");
  assert.equal(code, 0);
  assert(authenticated && closed && streamed && positions.some((t) => t > 3));
  assert(stats.some((s) => s["current-vo"] === "gpu-next"));
  const summary = { binaryBytes: statSync(program).size };
  for (const [name, points] of Object.entries(samples)) {
    const window = points.filter(
      (p) =>
        p.ms - points[0].ms > 450 &&
        p.ms - points[0].ms < (name === "idle" ? 3650 : 7500),
    );
    assert(window.length >= 6, name);
    const first = window[0],
      last = window.at(-1);
    const median = (k) =>
      window.map((p) => p[k]).sort((a, b) => a - b)[
        Math.floor(window.length / 2)
      ] / 1024;
    summary[name] = {
      ms: last.ms - first.ms,
      pssMiB: median("pss"),
      rssMiB: median("rss"),
      privateMiB: median("private"),
      cpuOneCorePct:
        (100000 * (last.ticks - first.ticks)) / hz / (last.ms - first.ms),
    };
  }
  console.log(summary);
  writeFileSync(
    resolve(dir, "results.json"),
    JSON.stringify({ summary, stats, samples }, null, 2),
  );
} finally {
  clearTimeout(timeout);
  clearInterval(timer);
  api.close();
}
