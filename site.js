const { text } = language;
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
function download(url, description) {
  $("#apk-status").textContent = description;
  all(".apk").forEach((a) => {
    a.href = url;
    a.setAttribute("download", "");
    a.hidden = false;
    a.title = description;
    a.setAttribute("aria-label", text("Télécharger l’APK Android TV", "Download the Android TV APK"));
  });
  $("#apk-status").hidden = false;
}
const linux = $("#linux");
const trigger = $("#linux button");
const packages = $("#packages");
function showPackages(open) {
  packages.hidden = !open;
  if (open) {
    const bounds = trigger.getBoundingClientRect();
    const left = trigger.closest(".choices").getBoundingClientRect().left;
    const minLeft = Math.min(left, window.innerWidth - packages.offsetWidth - 12);
    packages.style.right = Math.min(0, bounds.right - packages.offsetWidth - minLeft) + "px";
    packages.classList.toggle("below", bounds.top < packages.offsetHeight + 12);
  }
  trigger.setAttribute("aria-expanded", String(open));
}
window.addEventListener("resize", () => {
  if (!packages.hidden) showPackages(true);
});
trigger.onclick = () => showPackages(packages.hidden);
linux.onkeydown = (event) => {
  if (event.key === "Escape" && !packages.hidden) {
    showPackages(false);
    trigger.focus();
  }
};
document.addEventListener("click", (event) => {
  if (!linux.contains(event.target) || packages.contains(event.target))
    showPackages(false);
});
linux.onfocusout = (event) => {
  if (!linux.contains(event.relatedTarget)) showPackages(false);
};

const offers = new Map();
function offer(release, version, format, name) {
  const asset = release.assets.find(
    (a) => a.name === name && a.state === "uploaded" && a.size > 0,
  );
  if (!asset) return;
  const url = asset.browser_download_url;
  const base = "https://github.com/NicolasFerec/ferelix/releases/download/";
  if (![release.tag_name, encodeURIComponent(release.tag_name)].some(
    (tag) => url === base + tag + "/" + name,
  )) return;

  offers.set(format, { url, version, bytes: asset.size });
  showOffer(format);
}

function showOffer(format) {
  const { url, version, bytes } = offers.get(format);
  const size = (bytes / 1048576).toFixed(1);
  const info = version + " · " + text(size.replace(".", ",") + " Mo", size + " MB");
  if (format === "apk") {
    download(url, "Android TV · " + info);
  } else {
    const link = $("#" + format);
    link.href = url;
    link.hidden = false;
    if (format === "windows") {
      $("#windows-status").textContent = "Windows x64 · " + info;
      $("#windows-status").hidden = false;
    } else {
      link.querySelector("small").textContent = "x86_64 · " + info;
      linux.hidden = false;
    }
  }
}

function describeClient() {
  $("#client-description").textContent = text(
    "Accédez à votre bibliothèque dans un navigateur. Le client web est inclus avec le serveur.",
    "Access your library in a browser. The web player is included with the server.",
  );
}

document.addEventListener("ferelix:language", () => {
  if (!$("#server-downloads").hidden) describeClient();
  for (const format of offers.keys()) showOffer(format);
});

async function releases() {
  try {
    let next =
      "https://api.github.com/repos/NicolasFerec/ferelix/releases?per_page=100";
    while (next && offers.size < 4) {
      const response = await fetch(next, { signal: AbortSignal.timeout(4500) });
      if (!response.ok) return;
      const list = await response.json();
      for (const release of list.sort(
        (a, b) => Date.parse(b.published_at) - Date.parse(a.published_at),
      )) {
        if (release.draft || release.prerelease || !release.published_at) continue;
        const match = /^(server|android-tv)\/v(\d+\.\d+\.\d+)$/.exec(release.tag_name);
        if (!match) continue;
        const [, product, version] = match;
        if (product === "server") {
          $("#server-downloads").hidden = false;
          $('[data-dialog="browser"]').hidden = false;
          describeClient();
        }
        const files = product === "android-tv"
          ? { apk: `ferelix-android-tv-${version}.apk` }
          : {
              windows: `Ferelix-Server-${version}-win-x64.exe`,
              deb: `ferelix-server-${version}-x86_64.deb`,
              rpm: `ferelix-server-${version}-x86_64.rpm`,
            };
        for (const [format, name] of Object.entries(files)) {
          if (!offers.has(format)) offer(release, version, format, name);
        }
      }
      next = response.headers.get("link")?.match(/<([^>]+)>; rel="next"/)?.[1];
    }
  } catch {
    // Leave unavailable downloads hidden.
  } finally {
    if (!$("#server-downloads").hidden || offers.has("apk")) {
      all('#downloads, a[href="#downloads"]').forEach((el) => { el.hidden = false; });
    }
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
      label.textContent = text("Commande copiée", "Command copied");
    } catch {
      getSelection().selectAllChildren(command);
      label.textContent = text("Sélection prête à copier", "Command selected for copying");
    }
    setTimeout(() => (label.textContent = text("Copier la commande", "Copy command")), 2200);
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
