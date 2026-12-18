const $ = (q) => document.querySelector(q),
  all = (q) => document.querySelectorAll(q);
$(".menu").onclick = () =>
  $(".menu").setAttribute("aria-expanded", $("nav").classList.toggle("open"));
$("nav").onclick = () => {
  $("nav").classList.remove("open");
  $(".menu").setAttribute("aria-expanded", false);
};
all(".screen").forEach(
  (button) =>
    (button.onclick = () => {
      const img = button.querySelector("img");
      $("#light img").src = img.src;
      $("#light img").alt = img.alt;
      $("#light").showModal();
      $("#light").scrollTop = 0;
    }),
);
function download(url, label, description) {
  $("#apk-status").textContent = description;
  all(".apk").forEach((a) => {
    a.href = url;
    a.setAttribute("download", "");
    a.hidden = false;
    a.title = description;
    a.setAttribute("aria-label", "Télécharger l’APK Android TV " + label);
    const badge = document.createElement("small");
    badge.textContent = label;
    a.append(badge);
  });
  $("#apk-status").hidden = false;
}
async function releases() {
  try {
    let next =
      "https://api.github.com/repos/NicolasFerec/ferelix-server/releases?per_page=100";
    const list = [];
    while (next) {
      const response = await fetch(next, { signal: AbortSignal.timeout(4500) });
      if (!response.ok) throw Error();
      list.push(...(await response.json()).filter((r) => !r.draft));
      next = response.headers.get("link")?.match(/<([^>]+)>; rel="next"/)?.[1];
    }

    for (const release of list.sort(
      (a, b) => Date.parse(b.published_at) - Date.parse(a.published_at),
    )) {
      if (!release.published_at || !release.tag_name.startsWith("android-tv/v"))
        continue;
      const version = release.tag_name.split("/v")[1];
      const asset = release.assets.find(
        (a) =>
          a.name === "ferelix-android-tv-" + version + ".apk" &&
          a.state === "uploaded",
      );
      if (
        asset?.size > 0 &&
        asset.browser_download_url?.startsWith(
          "https://github.com/NicolasFerec/ferelix-server/releases/download/",
        )
      ) {
        download(
          asset.browser_download_url,
          release.prerelease ? "Test" : "Stable",
          "Android TV · " +
            version +
            " · " +
            (asset.size / 1048576).toFixed(1).replace(".", ",") +
            " Mo" +
            (release.prerelease ? " · Préversion" : ""),
        );
        return;
      }
    }
  } catch {
    // Keep both downloads hidden if the public release list is unavailable.
  }
}
releases();
all("[data-dialog]").forEach((button) => {
  const modal = document.getElementById(button.dataset.dialog);
  button.setAttribute("aria-haspopup", "dialog");
  button.onclick = () => {
    modal.showModal();
    modal.scrollTop = 0;
  };
});
all("dialog").forEach((d) => {
  d.querySelector(".close").onclick = () => d.close();
  d.onclick = (e) => {
    if (e.target === d) d.close();
  };
});
all("[data-copy]").forEach((button) => {
  const command = document.getElementById(button.dataset.copy);
  const label = button.querySelector("span");
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(command.textContent);
      label.textContent = "Commande copiée";
    } catch {
      getSelection().selectAllChildren(command);
      label.textContent = "Sélection prête à copier";
    }
    setTimeout(() => (label.textContent = "Copier la commande"), 2200);
  };
});

const hero = $(".hero");
const catalogue = $(".catalogue");
// Extend the decorative grid equally on both sides to keep its initial framing.
const posters = Array.from(catalogue.children);
catalogue.prepend(...posters.map((poster) => poster.cloneNode(true)));
catalogue.append(...posters.map((poster) => poster.cloneNode(true)));

const motion = matchMedia("(prefers-reduced-motion: reduce)");
let pending = false;
function updateParallax() {
  pending = false;
  const distance = Math.min(Math.max(window.scrollY, 0), hero.offsetHeight);
  catalogue.style.setProperty("--travel", motion.matches ? "0px" : `${-distance * 1.15}px`);
}
function scheduleParallax() {
  if (!pending) {
    pending = true;
    requestAnimationFrame(updateParallax);
  }
}
function syncMotion() {
  window.removeEventListener("scroll", scheduleParallax);
  if (!motion.matches)
    window.addEventListener("scroll", scheduleParallax, { passive: true });
  updateParallax();
}
motion.addEventListener("change", syncMotion);
window.addEventListener("resize", scheduleParallax);
syncMotion();
