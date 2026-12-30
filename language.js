const language = (() => {
  const key = "ferelix.language";
  const supported = (value) => value === "fr" || value === "en";
  const root = document.documentElement;
  let preference;
  function readPreference() {
    try {
      preference = localStorage.getItem(key);
    } catch {
      // The browser may block storage.
    }
  }
  readPreference();
  const browserLanguage = () =>
    (navigator.languages?.length ? navigator.languages : [navigator.language])
      .map((locale) => locale.toLowerCase().split("-")[0])
      .find(supported) || "en";

  function resolve() {
    root.lang = supported(preference) ? preference : browserLanguage();
  }
  resolve();
  root.classList.add("localized");

  const text = (fr, en) => (root.lang === "fr" ? fr : en);
  function render() {
    resolve();
    for (const attr of ["text", "aria-label", "alt", "content"]) {
      for (const el of document.querySelectorAll(`[data-en-${attr}]`)) {
        const original = `data-fr-${attr}`;
        if (!el.hasAttribute(original))
          el.setAttribute(original, attr === "text" ? el.textContent : el.getAttribute(attr));
        const value = el.getAttribute(`data-${root.lang}-${attr}`);
        if (attr === "text") el.textContent = value;
        else el.setAttribute(attr, value);
      }
    }
    const picker = document.querySelector(".language");
    picker.setAttribute("aria-label", text("Langue", "Language"));
    for (const button of picker.children)
      button.setAttribute("aria-pressed", String(button.lang === root.lang));
    document.dispatchEvent(new Event("ferelix:language"));
  }

  document.addEventListener("DOMContentLoaded", () => {
    const picker = document.querySelector(".language");
    picker.onclick = (event) => {
      if (!supported(event.target.lang)) return;
      preference = event.target.lang;
      try {
        localStorage.setItem(key, preference);
      } catch {
        // Keep the manual choice for this page even in restricted browsers.
      }
      render();
    };
    render();
    window.addEventListener("languagechange", render);
    function syncPreference() {
      readPreference();
      render();
    }
    window.addEventListener("storage", (event) => {
      if (event.key === key || event.key === null) syncPreference();
    });
    window.addEventListener("pageshow", (event) => {
      if (event.persisted) syncPreference();
    });
  });
  return { text };
})();
