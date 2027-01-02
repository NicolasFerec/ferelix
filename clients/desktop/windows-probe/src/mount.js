// Display the real Vue connection screen offline, without LAN discovery.
window.ferelixDesktop = {
  info: async () => ({ server: "", platform: "win32", capabilities: [] }),
  discover: async () => [],
};
window.addEventListener("DOMContentLoaded", () => {
  const wait = setInterval(() => {
    if (!document.querySelector("#app form input")) return;
    clearInterval(wait);
    window.__TAURI_INTERNALS__.invoke("mounted");
  }, 100);
});
