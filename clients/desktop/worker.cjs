// Use a separate process to avoid binding libmpv to Chromium's FFmpeg.
const { player } = require("./mpv.cjs");
const probe = process.argv.includes("--wayland-probe")
  ? require("./prototype/render.cjs")
  : null;
let playing;
const inventory = player();
const capabilities = [
  ...new Set(
    Array.from({ length: Number(inventory.get("decoder-list/count")) }, (_, i) =>
      inventory.get("decoder-list/" + i + "/codec"),
    ).filter(Boolean),
  ),
];
inventory.close();
process.send({ capabilities });
// Vue uses an exponent, mpv exposes the inverse on a logarithmic scale.
function gammaLevel(exponent) {
  return Number.isFinite(exponent) && exponent >= 0.7 && exponent <= 1.3
    ? Math.round((-100 * Math.log(exponent)) / Math.log(8))
    : 0;
}
function start({
  source,
  wid,
  id,
  passthrough,
  gamma,
  audio,
  subtitle,
  video,
  volume,
  muted,
  position,
}) {
  const mpv = player({
    ...(probe ? {} : { wid }),
    vo: "gpu-next",
    "gpu-sw": "yes",
    "gpu-context": process.platform === "linux" ? "x11egl" : "d3d11",
    hwdec: "auto-safe",
    "target-colorspace-hint": "auto",
    pause: "yes",
    "keep-open": "yes",
    gamma: gammaLevel(gamma),
    start: Number(position),
    volume: 100 * volume,
    mute: muted ? "yes" : "no",
    "audio-spdif": passthrough ? "ac3,eac3,dts,dts-hd,truehd" : "",
    "demuxer-lavf-o": "protocol_whitelist=[http,https,tcp,tls,crypto]",
    "access-references": "no",
    ...probe?.options,
  });
  playing = { mpv, id };
  const render = probe?.setup(mpv, id);

  let ready = false;
  let missingVideo = 0;
  let atEnd = false;
  playing.timer = setInterval(() => {
    const events = mpv.poll(render?.input);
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
    const eof = ready && mpv.get("eof-reached") === "yes";
    if (eof && !atEnd && !events.includes("ended")) events.push("ended");
    atEnd = eof;
    const paused = mpv.get("pause") === "yes";
    const time = Number(mpv.get("time-pos"));
    const videoWidth = mpv.get("current-vo")
      ? Number(mpv.get("video-out-params/w"))
      : 0;
    if (videoWidth) render?.tick(time);
    // mpv can keep playing audio after the video output failed to initialize.
    if (ready && !paused && time > 0 && !videoWidth && !events.length) {
      if (++missingVideo === 10) events.push("error");
    } else missingVideo = 0;
    process.send({
      id,
      videoWidth,
      events,
      time,
      duration: Number(mpv.get("duration")),
      paused,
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
  if (key === "gamma") return m.send("set", "gamma", gammaLevel(value));
  if (key === "volume" && Number.isFinite(value))
    return m.send("set", "volume", Math.min(100, Math.max(0, value * 100)));
  if (key === "pause" || key === "mute")
    return m.send("set", key, value ? "yes" : "no");
  if (["audio", "sub"].includes(key) && Number.isInteger(value))
    if (!m.track(key, value)) process.send({ id, events: ["error"] });
}

function stop() {
  if (!playing) return;
  clearInterval(playing.timer);
  playing.mpv.close();
  playing = null;
}
process.on("message", (data) => {
  if (probe && data.probe) return probe.command(playing, data);
  if (data.key === "stop") return stop();
  if (data.key) return control(data.id, data.key, data.value);
  try {
    start(data);
  } catch (error) {
    if (probe) console.error(error);
    stop();
    process.send({ id: data.id, events: ["error"] });
  }
});
process.on("disconnect", () => {
  stop();
  process.exit();
});
