import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
export function serve(api, path) {
  const [fallback] = api.listeners("request");
  api.removeListener("request", fallback);
  const video = readFileSync(path);
  const calls = [];
  let requestBody = "";
  api.on("request", (req, res) => {
    const url = new URL(req.url, "http://localhost");
    calls.push(url);
    if (url.pathname === "/api/v1/playback-info/9") {
      req.setEncoding("utf8");
      req.on("data", (chunk) => {
        requestBody += chunk;
      });
      res.setHeader("Content-Type", "application/json");
      return res.end(
        JSON.stringify({
          MediaSources: [
            {
              PlayMethod: "DirectPlay",
              DirectStreamUrl: "/api/v1/stream/9",
              AudioStreamIndex: 1,
              SubtitleStreamIndex: -1,
            },
          ],
        }),
      );
    }
    if (url.pathname === "/api/v1/stream/9") {
      const start = Number(req.headers.range?.match(/^bytes=(\d+)-/)?.[1] ?? 0);
      res.writeHead(206, {
        "Content-Type": "video/x-matroska",
        "Content-Range":
          "bytes " + start + "-" + (video.length - 1) + "/" + video.length,
        "Content-Length": video.length - start,
        "Accept-Ranges": "bytes",
      });
      return res.end(video.subarray(start));
    }
    return fallback(req, res);
  });
  return async (page, base) => {
    await page.goto(new URL("/play/9", base).href);
    try {
      await page.waitForFunction(
        () => document.querySelector("video")?.currentTime > 0.3,
        null,
        { timeout: 10000 },
      );
      assert(
        (await page.evaluate(
          () => document.querySelector("video").videoWidth,
        )) > 0,
        "Missing native video output",
      );
      const { DeviceProfile } = JSON.parse(requestBody);
      assert.equal(DeviceProfile.Id, "ferelix-" + process.platform);
      assert(
        DeviceProfile.DirectPlayProfiles[0].VideoCodec.split(",").includes(
          "hevc",
        ),
      );
      const stream = calls.find((u) => u.pathname.endsWith("/stream/9"));
      assert.equal(stream.searchParams.get("media_token"), "offline");
      assert.equal(stream.searchParams.get("session_id"), "s");
      await page.keyboard.press("Space");
      await page.waitForFunction(
        () => document.querySelector("video").paused,
        null,
        { timeout: 5000 },
      );
      await page.evaluate(() => {
        document.querySelector("video").currentTime = 6;
      });
      await page.keyboard.press("Space");
      await page.waitForFunction(
        () => document.querySelector("video").currentTime > 6.1,
        null,
        { timeout: 5000 },
      );
      assert(!calls.some((u) => u.pathname.includes("/hls/")));
      console.log(
        "Native DirectPlay with scoped media URL, pause, seek and resume passed",
      );
    } catch (e) {
      console.error(
        calls.map((x) => x.pathname),
        await page.evaluate(() => document.body.innerText),
      );
      throw e;
    }
  };
}
