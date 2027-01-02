const path = require("node:path");
const { width, height } = require("./size.cjs");
const force = process.env.FERELIX_TEST_PQ === "1";
exports.options = {
  "gpu-context": "waylandvk",
  "gpu-api": "vulkan",
  geometry: width + "x" + height,
  "input-vo-keyboard": "yes",
  ao: "null",
  osc: "no",
  ...(force
    ? {
        "target-colorspace-hint": "yes",
        "target-trc": "pq",
        "target-prim": "bt.2020",
        "target-peak": 1000,
      }
    : {}),
};
exports.command = (playing, data) => {
  if (data.probe !== "paint") return;
  const { id, width, height } = data;
  const m = playing?.mpv;
  const w = Number(m?.get("osd-width")),
    h = Number(m?.get("osd-height"));
  const ok =
    playing?.id === id &&
    w > 0 &&
    h > 0 &&
    data.bands.every((b) => {
      const y = Math.round((b.top * h) / height),
        end = Math.round((b.bottom * h) / height);
      return m.send(
        "overlay-add",
        b.id,
        0,
        y,
        "@3",
        b.offset,
        "bgra",
        width,
        b.bottom - b.top,
        width * 4,
        w,
        end - y,
      );
    });
  if (process.connected) process.send({ id, probe: "ack", ok }, () => {});
};
exports.setup = (m, id) => {
  let sent = false,
    clicked = false;
  m.send(
    "define-section",
    "ferelix",
    "SPACE script-message ferelix-space\nMBTN_LEFT script-message ferelix-click",
    "force",
  );
  m.send("enable-section", "ferelix");
  return {
    input(command) {
      if (command === "ferelix-click") {
        const mouse = JSON.parse(m.get("mouse-pos") ?? "{}");
        const x = mouse.x / Number(m.get("osd-width")),
          y = mouse.y / Number(m.get("osd-height"));
        if (x >= 0 && x < 1 && y >= 0 && y < 1)
          process.send({ id, probe: "click", x, y });
      }
      if (command === "ferelix-space")
        process.send({ id, probe: "input", key: "Space" });
    },
    tick(time) {
      if (sent && !clicked && time >= 5.9 && m.get("pause") === "yes") {
        clicked = true;
        const x = Math.floor(Number(m.get("osd-width")) / 2);
        const y = Math.floor(Number(m.get("osd-height")) / 2);
        m.send("mouse", x, y);
        m.send("mouse", x, y, 0, "single");
      }
      if (sent || time < 1.65) return;
      sent = true;
      const file = path.resolve(
        "../../.visual/wayland/wayland-" + (force ? "pq" : "auto") + ".png",
      );
      const capture = m.send("screenshot-to-file", file, "window");
      const output = { capture, force };
      for (const k of [
        "mpv-version",
        "gpu-context",
        "current-vo",
        "hwdec-current",
        "frame-drop-count",
        "decoder-frame-drop-count",
        "video-params/w",
        "video-params/h",
        "video-params/gamma",
        "video-target-params/gamma",
        "video-target-params/primaries",
        "video-target-params/pixelformat",
        "osd-width",
        "osd-height",
      ])
        output[k] = m.get(k);
      process.send({ id, probe: "output", output });
      m.send("keypress", "SPACE");
    },
  };
};
