const { contextBridge, ipcRenderer } = require("electron");
contextBridge.exposeInMainWorld("ferelixDesktop", {
  info: () => ipcRenderer.invoke("info"),
  connect: (base) => ipcRenderer.invoke("connect", base),
  discover: (broadcast, dns) => ipcRenderer.invoke("discover", broadcast, dns),
  play: (source) => ipcRenderer.invoke("play", source),
  control: (id, key, value) => ipcRenderer.invoke("control", id, key, value),
  listen: (listener) => {
    const receive = (_, state) => listener(state);
    ipcRenderer.on("state", receive);
    return () => ipcRenderer.removeListener("state", receive);
  },
});
