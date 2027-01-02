if (window.top === window) {
  const invoke = (name, args) => window.__TAURI_INTERNALS__.invoke(name, args);
  const listeners = new Set();
  Object.defineProperty(window, "ferelixDesktop", {
    value: Object.freeze({
      info: () => invoke("info"),
      connect: (base) => invoke("connect", { base }),
      discover: (broadcast, dns) =>
        invoke("discover", { broadcast: [...broadcast], dns: [...dns] }).then(
          (rows) =>
            rows.map(({ bytes, address }) => ({
              bytes: new Uint8Array(bytes),
              address,
            })),
        ),
      play: (source) => invoke("play", { source }),
      control: (id, key, value) => invoke("control", { id, key, value }),
      listen: (fn) => {
        listeners.add(fn);
        return () => listeners.delete(fn);
      },
    }),
  });
  window.__ferelixState = (state) => listeners.forEach((fn) => fn(state));
}
