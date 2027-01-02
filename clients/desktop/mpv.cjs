// Keep the C boundary small. Only trusted code constructs commands and options.
const ffi = require("koffi");
const lib =
  process.platform === "win32"
    ? require("./windows-decoder.cjs").windowsDecoder(
        ffi,
        process.env.FERELIX_RESOURCES,
      )
    : ffi.load("libmpv.so.2");
const create = lib.func("void *mpv_create()");
const init = lib.func("int mpv_initialize(void *)");
const destroy = lib.func("void mpv_terminate_destroy(void *)");
const option = lib.func("int mpv_set_option_string(void *, str, str)");
const prop = lib.func("void *mpv_get_property_string(void *, str)");
const free = lib.func("void mpv_free(void *)");
const command = lib.func("int mpv_command(void *, const char **)");
const eventType = ffi.struct({
  id: "int",
  error: "int",
  userdata: "uint64_t",
  data: "void *",
});
const clientMessage = ffi.struct({ count: "int", args: "void *" });
const wait = lib.func("void *mpv_wait_event(void *, double)");

function player(options = {}) {
  const ctx = create();
  if (!ctx) throw Error("mpv_create");
  for (const [key, value] of Object.entries({
    config: "no",
    "load-scripts": "no",
    ytdl: "no",
    "sub-auto": "no",
    "audio-file-auto": "no",
    idle: "yes",
    "input-default-bindings": "no",
    "input-vo-keyboard": "no",
    ...options,
  })) {
    if (option(ctx, key, String(value)) < 0) {
      // Older gpu-next builds accept a boolean rather than "auto".
      if (key === "target-colorspace-hint") continue;
      destroy(ctx);
      throw Error(key);
    }
  }
  if (init(ctx) < 0) {
    destroy(ctx);
    throw Error("mpv_initialize");
  }
  function get(name) {
    const value = prop(ctx, name);
    if (!value) return null;
    try {
      return ffi.decode(value, "char", -1);
    } finally {
      free(value);
    }
  }
  function send(...args) {
    return command(ctx, [...args.map(String), null]) >= 0;
  }
  function track(type, index) {
    const key = type === "audio" ? "aid" : type === "video" ? "vid" : "sid";
    if (index === -1) return send("set", key, "no");
    for (let i = 0; i < Number(get("track-list/count")); i++) {
      const prefix = "track-list/" + i + "/";
      if (
        get(prefix + "type") === type &&
        get(prefix + "ff-index") === String(index)
      )
        return send("set", key, get(prefix + "id"));
    }
    return false;
  }
  function poll(onMessage) {
    const events = [];
    for (;;) {
      const event = ffi.decode(wait(ctx, 0), eventType);
      if (!event.id) break;
      // MPV_EVENT_CLIENT_MESSAGE. Copy the first argument before the next poll.
      if (event.id === 16 && onMessage) {
        const { count, args } = ffi.decode(event.data, clientMessage);
        if (count > 0) onMessage(ffi.decode(args, "str"));
      }
      if (event.id === 8) events.push("loaded");
      if (event.id === 7) {
        const reason = ffi.decode(event.data, "int");
        if (reason === 0) events.push("ended");
        if (reason === 4) {
          // mpv_event_end_file starts with reason and mpv_error.
          const code = ffi.decode(event.data, 4, "int");
          events.push(code === -13 ? "network" : "error");
        }
      }
    }
    return events;
  }
  return { get, send, poll, track, close: () => destroy(ctx) };
}
module.exports = { player };
