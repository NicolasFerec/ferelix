// Use a separate process to avoid binding libmpv to Chromium's FFmpeg.
const { player } = require("./mpv.cjs");
let playing;
const probe = player();
const capabilities = [
  ...new Set(
    Array.from({ length: Number(probe.get("decoder-list/count")) }, (_, i) =>
      probe.get("decoder-list/" + i + "/codec"),
    ).filter(Boolean),
  ),
];
probe.close();
process.send({ capabilities });
function start({
  source,
  wid,
  id,
  passthrough,
  audio,
  subtitle,
  video,
  volume,
  muted,
  position,
}) {
  const mpv = player({
    wid,
    vo: "gpu-next",
    hwdec: "auto-safe",
    "target-colorspace-hint": "auto",
    pause: "yes",
    start: Number(position),
    volume: 100 * volume,
    mute: muted ? "yes" : "no",
    "audio-spdif": passthrough ? "ac3,eac3,dts,dts-hd,truehd" : "",
    "demuxer-lavf-o": "protocol_whitelist=[http,https,tcp,tls,crypto]",
    "access-references": "no",
  });
  playing = { mpv, id };

  let ready = false;
  playing.timer = setInterval(() => {
    const events = mpv.poll();
    if (events.includes("loaded")) {
      ready = true;
      for (const [type, index] of [
        ["audio", audio],
        ["sub", subtitle],
        ["video", video],
      ])
        if (index != null && !mpv.track(type, index)) events.push("error");
    }
    if (!ready && !events.length) return;
    process.send({
      id,
      events,
      time: Number(mpv.get("time-pos")),
      duration: Number(mpv.get("duration")),
      paused: mpv.get("pause") === "yes",
    });
  }, 150);
  if (!mpv.send("loadfile", source)) {
    stop();
    throw Error("Load failed");
  }
}
function control(id, key, value) {
  if (id !== playing?.id || !playing) return;
  const m = playing.mpv;

  if (key === "seek" && Number.isFinite(value))
    return m.send("seek", value, "absolute+exact");
  if (key === "volume" && Number.isFinite(value))
    return m.send("set", "volume", Math.min(100, Math.max(0, value * 100)));
  if (key === "pause" || key === "mute")
    return m.send("set", key, value ? "yes" : "no");
  if (["audio", "sub"].includes(key) && Number.isInteger(value))
    return m.track(key, value);
}

function stop() {
  if (!playing) return;
  clearInterval(playing.timer);
  playing.mpv.close();
  playing = null;
}
process.on("message", (data) => {
  if (data.key === "stop") return stop();
  if (data.key) return control(data.id, data.key, data.value);
  try {
    start(data);
  } catch {
    stop();
    process.send({ id: data.id, events: ["error"] });
  }
});
process.on("disconnect", () => {
  stop();
  process.exit();
});
