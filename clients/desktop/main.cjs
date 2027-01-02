const {
  app,
  BrowserWindow,
  protocol,
  ipcMain,
  net,
  session,
  shell,
} = require("electron");
const path = require("node:path");
const fs = require("node:fs");
const { pathToFileURL } = require("node:url");
const dgram = require("node:dgram");
const { fork } = require("node:child_process");
let worker;
const root = "ferelix://app";
protocol.registerSchemesAsPrivileged([
  {
    scheme: "ferelix",
    privileges: {
      standard: true,
      secure: true,
      supportFetchAPI: true,
      stream: true,
      corsEnabled: true,
    },
  },
]);
// libmpv's wid uses X11 window IDs on Linux (XWayland on Wayland).
const waylandProbe =
  !app.isPackaged &&
  process.platform === "linux" &&
  process.argv.includes("--wayland-probe")
    ? require("./prototype/overlay.cjs")
    : null;
if (process.platform === "linux" && !waylandProbe)
  app.commandLine.appendSwitch("ozone-platform", "x11");
let win,
  screen,
  server = "",
  file,
  playing,
  capabilities;
const ui = path.join(__dirname, "ui");
function target(url) {
  const u = new URL(url, root);
  if (
    !server ||
    u.protocol !== "ferelix:" ||
    u.host !== "app" ||
    !u.pathname.startsWith("/api/")
  )
    throw Error("Invalid destination");
  return server + u.pathname + u.search;
}
async function request(req) {
  const url = new URL(req.url);
  if (url.host !== "app") return new Response(null, { status: 403 });
  if (url.pathname.startsWith("/api/")) {
    const headers = new Headers(req.headers);
    for (const name of [
      "host",
      "origin",
      "referer",
      "cookie",
      "content-length",
    ])
      headers.delete(name);
    const response = await net.fetch(target(req.url), {
      method: req.method,
      headers,
      body: req.body ? await req.arrayBuffer() : undefined,
      redirect: "error",
      credentials: "omit",
      signal: req.signal,
    });
    const out = new Headers(response.headers);
    for (const name of ["set-cookie", "content-encoding", "content-length"])
      out.delete(name);
    out.set("Content-Security-Policy", "default-src 'none'; sandbox");
    return new Response(response.body, {
      headers: out,
      status: response.status,
    });
  }
  const asset = path.resolve(ui, "." + url.pathname);
  const local =
    asset.startsWith(ui + path.sep) &&
    fs.existsSync(asset) &&
    fs.statSync(asset).isFile()
      ? asset
      : path.join(ui, "index.html");
  return net.fetch(pathToFileURL(local).href);
}
function handle(name, callback) {
  ipcMain.handle(name, (event, ...args) => {
    if (
      event.senderFrame !== win.webContents.mainFrame ||
      !event.senderFrame.url.startsWith(root + "/")
    )
      throw Error("Invalid frame");
    return callback(...args);
  });
}
function discover(broadcast, dns) {
  return new Promise((resolve) => {
    const socket = dgram.createSocket("udp4"),
      replies = [];
    socket.on("error", () => {});
    socket.on("message", (bytes, info) => {
      if (replies.length < 128 && bytes.length <= 8192)
        replies.push({ bytes, address: info.address });
    });
    socket.bind(0, () => {
      socket.setBroadcast(true);
      socket.send(Buffer.from(broadcast), 45821, "255.255.255.255");
      socket.send(Buffer.from(dns), 5353, "224.0.0.251");
    });
    setTimeout(() => {
      socket.close();
      resolve(replies);
    }, 1800);
  });
}
function stop() {
  if (!playing) return;
  if (worker.connected) worker.send({ key: "stop" });
  playing = null;
  if (!win.isDestroyed()) win.setParentWindow(null);
  screen?.destroy();
  screen = null;
}
function sync() {
  if (screen && !screen.isDestroyed()) screen.setBounds(win.getContentBounds());
}
function start({
  url,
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
  if (!worker.connected) throw Error("Decoder unavailable");
  const source = target(url);
  if (!/^\/api\/v1\/stream\/\d+$/.test(new URL(url, root).pathname))
    throw Error("Invalid stream");
  stop();
  const wid = waylandProbe ? undefined : videoWindow();
  playing = { id };
  worker.send({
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
  });
}

function videoWindow() {
  screen = new BrowserWindow({
    ...win.getContentBounds(),
    show: false,
    frame: false,
    focusable: true,
    skipTaskbar: true,
    backgroundColor: "#000",
  });
  screen.setIgnoreMouseEvents(true);
  const handle = screen.getNativeWindowHandle();
  const wid =
    handle.length === 4 ? handle.readUInt32LE() : handle.readBigUInt64LE();
  win.setParentWindow(screen);
  screen.showInactive();
  win.moveTop();
  win.focus();
  return String(wid);
}
function control(id, key, value) {
  if (id !== playing?.id || !playing) return;
  if (key === "stop") return stop();
  if (
    worker.connected &&
    ["seek", "gamma", "volume", "pause", "mute", "audio", "sub"].includes(key)
  )
    worker.send({ id, key, value });
}
app.whenReady().then(() => {
  file = path.join(app.getPath("userData"), "server.txt");
  if (fs.existsSync(file)) server = fs.readFileSync(file, "utf8");
  worker = fork(
    path.join(__dirname, "worker.cjs"),
    waylandProbe ? ["--wayland-probe"] : [],
    {
      ...waylandProbe?.stdio,
      execPath:
        process.platform === "linux"
          ? app.isPackaged
            ? "/usr/bin/node"
            : "node"
          : process.execPath,
      execArgv: [],
      env: {
        ...process.env,
        ...(waylandProbe ? { WAYLAND_DEBUG: "client" } : {}),
        ELECTRON_RUN_AS_NODE: "1",
        FERELIX_RESOURCES: app.isPackaged ? process.resourcesPath : __dirname,
      },
    },
  );
  capabilities = new Promise((resolve) => {
    worker.on("message", (state) => {
      if (state.capabilities) resolve(state.capabilities);
      else if (state.probe && waylandProbe) waylandProbe.receive(state);
      else if (playing?.id === state.id) win.webContents.send("state", state);
    });
    worker.on("error", () => resolve([]));
    worker.on("exit", () => {
      resolve([]);
      if (playing)
        win.webContents.send("state", { id: playing.id, events: ["error"] });
    });
  });
  protocol.handle("ferelix", request);
  session.defaultSession.setPermissionRequestHandler((_w, _p, done) =>
    done(false),
  );
  handle("info", async () => ({
    server,
    capabilities: await capabilities,
    platform: process.platform,
  }));
  handle("discover", discover);
  handle("connect", async (base) => {
    if (base) {
      if (server && base !== server) throw Error("Disconnect first");
      const u = new URL(base);
      if (
        !["https:", "http:"].includes(u.protocol) ||
        u.username ||
        u.password ||
        u.search ||
        u.hash
      )
        throw Error("Invalid server");
      const response = await net.fetch(base + "/api/v1/setup/status", {
        redirect: "error",
        credentials: "omit",
        signal: AbortSignal.timeout(6000),
      });
      if (!response.ok || !(await response.json()).setup_complete)
        throw Error("Unavailable");
    } else {
      stop();
      await session.defaultSession.clearStorageData();
    }
    fs.writeFileSync(file, base);
    server = base;
  });
  handle("play", start);
  handle("control", control);
  win = new BrowserWindow({
    show: !waylandProbe,
    width: 1180,
    height: 760,
    transparent: true,
    autoHideMenuBar: true,
    webPreferences: {
      offscreen: !!waylandProbe,
      preload: path.join(__dirname, "preload.cjs"),
      sandbox: true,
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  waylandProbe?.attach(win, worker, () => playing?.id);
  win.webContents.setWindowOpenHandler(({ url }) => {
    const link = require("./links.cjs").externalLink(url);
    if (link)
      void shell
        .openExternal(link)
        .catch(() => console.warn("Cannot open link"));
    return { action: "deny" };
  });
  win.webContents.on("will-navigate", (e, url) => {
    if (!url.startsWith(root + "/") || url.startsWith(root + "/api/"))
      e.preventDefault();
  });
  win.on("minimize", () => screen?.hide());
  win.on("restore", () => {
    screen?.showInactive();
    sync();
  });
  win.on("move", sync).on("resize", sync).on("close", stop);
  win.webContents.on("did-start-navigation", (_e, _url, inPlace, main) => {
    if (main && !inPlace) stop();
  });
  if (process.platform === "win32" && app.isPackaged)
    require("./updates.cjs")
      .check(app)
      .catch(() => console.warn("Desktop update unavailable"));
  win.loadURL(root + "/");
});
app.on("window-all-closed", () => app.quit());
