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

import verify from "../prototype/verify.cjs";
const pq = process.env.FERELIX_TEST_PQ === "1";
const fallback = process.env.FERELIX_TEST_FALLBACK === "1";
assert(!(pq && fallback));
const file = resolve(process.argv[2]);
const size = statSync(file).size;
const dir = resolve("target/probe", fallback ? "fallback" : pq ? "pq" : "auto");
mkdirSync(dir, { recursive: true });
let generation = 0;
if (fallback)
  execFileSync(
    "ffmpeg",
    [
      "-nostdin",
      "-loglevel",
      "error",
      "-y",
      "-i",
      file,
      "-t",
      "10",
      "-vf",
      "scale=640:360",
      "-pix_fmt",
      "yuv420p",
      "-c:v",
      "libx264",
      "-preset",
      "ultrafast",
      "-g",
      "48",
      "-an",
      "-f",
      "hls",
      "index.m3u8",
    ],
    { cwd: dir },
  );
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
  if (
    path === "/stream/9" ||
    (fallback && /^\/hls\/j\/(playlist\.m3u8|index\d+\.ts)$/.test(path))
  ) {
    assert.equal(url.searchParams.get("media_token"), "scoped");
    assert.equal(url.searchParams.get("session_id"), "s");
    assert(!req.headers.authorization);
    if (fallback && path === "/stream/9") return res.end("corrupt");
    if (fallback && path.endsWith(".m3u8")) {
      res.setHeader("Content-Type", "application/vnd.apple.mpegurl");
      return res.end(
        readFileSync(resolve(dir, "index.m3u8"), "utf8").replace(
          /index\d+\.ts/g,
          "$&?session_id=s&media_token=scoped",
        ),
      );
    }
    streamed = true;
    if (fallback) {
      res.setHeader("Content-Type", "video/mp2t");
      return res.end(readFileSync(resolve(dir, path.split("/").at(-1))));
    }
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
  if (fallback && path === "/hls/j/status")
    return json({ playlist_ready: true, start_time: 0 });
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
    assert.equal(body.PlaybackGeneration, ++generation);
    if (fallback && generation === 2) {
      for (const key of [
        "EnableDirectPlay",
        "EnableDirectStream",
        "AllowVideoStreamCopy",
        "AllowAudioStreamCopy",
      ])
        assert.equal(body[key], false);
      return json({ method: "hls_transcode", job_id: "j" });
    }
    assert.equal(generation, 1);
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
    assert.equal(body.playback_generation, generation);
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
  env: pq ? { ...process.env, WAYLAND_DEBUG: "client" } : process.env,
  stdio: ["ignore", "pipe", pq ? "pipe" : "inherit"],
});
const protocol = [];
if (pq)
  createInterface({ input: child.stderr }).on("line", (line) => {
    const request = line.match(
      /-> (wp_(?:image_description_creator_params|color_management_surface)_v1[#@]\d+\.(?:set_primaries_named|set_tf_named|create|set_image_description)\(.*\))/,
    );
    if (request && protocol.length < 64) protocol.push(request[1]);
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
  assert.equal(generation, fallback ? 2 : 1);
  if (pq) {
    assert(verify.hasPQSurface(protocol));
    assert(
      stats.some(
        (s) =>
          s["video-target-params/gamma"] === "pq" &&
          s["video-target-params/primaries"] === "bt.2020" &&
          /10|16/.test(s["video-target-params/pixelformat"]),
      ),
    );
  }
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
    JSON.stringify({ summary, stats, samples, protocol, positions }, null, 2),
  );
} finally {
  clearTimeout(timeout);
  clearInterval(timer);
  api.close();
}
