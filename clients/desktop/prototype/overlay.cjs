// Dev harness only. An anonymous tmpfs file is inherited by the worker as fd 3.
const { changedBands } = require("./bands.cjs");
const fs = require("node:fs");
const dir = fs.mkdtempSync("/dev/shm/ferelix-");
const fd = fs.openSync(dir + "/osd", "wx+", 0o600);
fs.unlinkSync(dir + "/osd");
fs.rmdirSync(dir);
exports.stdio = { stdio: ["ignore", "inherit", "pipe", fd, "ipc"] };
const report = (globalThis.waylandReport = {
  frames: 0,
  bytes: 0,
  fullBytes: 0,
  dropped: 0,
});
exports.attach = (win, worker, active) => {
  // Only collect color protocol requests, never persist the full client trace.
  const protocol = (report.protocol = []);
  require("node:readline")
    .createInterface({ input: worker.stderr })
    .on("line", (line) => {
      const request = line.match(
        /-> (wp_(?:image_description_creator_params|color_management_surface)_v1[#@]\d+\.(?:set_primaries_named|set_tf_named|create|set_image_description)\(.*\))/,
      );
      if (request && protocol.length < 64) protocol.push(request[1]);
    });
  const view = win.webContents;
  // The catalogue reserves a scrollbar gutter. The OSD must span the whole frame.
  view.on(
    "dom-ready",
    () =>
      void view.insertCSS(
        "html.native-video { scrollbar-gutter: auto !important; }",
      ),
  );
  view.setFrameRate(15);
  let previous = Buffer.alloc(0),
    pending;
  let busy = false,
    repaint = false;
  win.once("closed", () => fs.closeSync(fd));
  view.on("paint", (_e, _dirty, image) => {
    const id = active();
    if (!id || !worker.connected) return;
    if (busy) {
      repaint = true;
      report.dropped++;
      return;
    }
    const { width, height } = image.getSize();
    const bitmap = image.toBitmap();
    report.fullBytes += bitmap.length;
    const bands = changedBands(bitmap, previous, width, height);
    if (!bands.length) return;
    for (const { offset, length } of bands) {
      if (fs.writeSync(fd, bitmap, offset, length, offset) !== length)
        throw Error("Incomplete frame");
      report.bytes += length;
    }
    pending = bitmap;
    busy = true;
    worker.send({ probe: "paint", id, width, height, bands });
  });
  exports.receive = (msg) => {
    if (msg.probe === "ack") {
      busy = false;
      if (msg.ok) {
        report.frames++;
        previous = pending;
      }
      if (repaint) {
        repaint = false;
        view.invalidate();
      }
    }
    if (msg.id !== active()) return;
    if (msg.probe === "output") Object.assign(report, msg.output);
    if (msg.probe === "click") {
      const { width, height } = win.getContentBounds();
      const x = Math.floor(width * msg.x),
        y = Math.floor(height * msg.y);
      report.click = [x, y];
      for (const type of ["mouseMove", "mouseDown", "mouseUp"])
        view.sendInputEvent({ type, x, y, button: "left", clickCount: 1 });
    }
    if (msg.probe === "input") {
      report.input = msg.key;
      for (const type of ["keyDown", "keyUp"])
        view.sendInputEvent({ type, keyCode: msg.key });
    }
  };
};
