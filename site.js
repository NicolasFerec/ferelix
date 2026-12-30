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
// Use only browser-provided hints. A generic Linux UA cannot identify a distro.
async function detectPlatform() {
  const hints = navigator.userAgentData;
  const ua = navigator.userAgent;
  const os = hints?.platform || navigator.platform;
  if (os === "Android" || /Android/i.test(ua))
    return { file: "apk", label: "Android" };
  if (/CrOS/i.test(ua) || os === "Chrome OS") return null;
  if (/^Win/i.test(os) || /Windows NT/i.test(ua)) {
    let file;
    if (hints?.getHighEntropyValues) {
      try {
        const { architecture, bitness, wow64 } =
          await hints.getHighEntropyValues(["architecture", "bitness", "wow64"]);
        if (architecture === "arm" && bitness === "64") file = "arm64";
        if (architecture === "x86" && (bitness === "64" || wow64)) file = "x64";
      } catch {
        // The user may block architecture hints.
      }
    } else if (/ARM64|aarch64/i.test(ua)) {
      file = "arm64";
    } else if (/Win64|WOW64|x86_64/i.test(ua) && !/Chrome\//.test(ua)) {
      file = "x64";
    }
    return { platform: "windows", file, label: "Windows" };
  }
  if (/Linux/i.test(os) || /Linux/i.test(ua)) {
    let file;
    if (!/\b(i[3-6]86|armv7l)\b/i.test(ua)) {
      if (/\b(Ubuntu|Debian|Linux Mint)\b/i.test(ua)) file = "deb";
      if (/\bFedora\b/i.test(ua)) file = "rpm";
    }
    return { platform: "linux", file, label: "Linux" };
  }
  return null;
}

let recommendation;
function showRecommendation() {
  const link = $("#recommended");
  const label = $("#download-label");
  if (!recommendation) {
    label.textContent = text("Télécharger", "Download");
    return;
  }
  const { file } = recommendation;
  const suffix = { x64: "x64", arm64: "ARM64", deb: "DEB", rpm: "RPM", apk: "APK" };
  const android = file === "apk";
  const version = downloads.get(android ? "android" : "server").version;
  const target = recommendation.label + (file ? " " + suffix[file] : "");
  label.textContent = android
    ? text("Télécharger l’application Android", "Download the Android app")
    : text("Télécharger le serveur", "Download the server");
  const detail = $("#download-target");
  detail.hidden = false;
  detail.textContent = (android ? "APK" : target) + " · " + version;
  link.setAttribute("aria-label", android
    ? label.textContent + " · " + detail.textContent
    : label.textContent + text(" pour ", " for ") + detail.textContent);
  $(".actions .apk").hidden = true;
  $("#all-downloads").hidden = false;
  if (file) {
    link.href = $(file === "apk" ? ".products .apk" : "#" + file).href;
    link.setAttribute("download", "");
    link.title = link.getAttribute("aria-label");
  }
}

all(".platform").forEach((platform) => {
  const trigger = platform.querySelector("button");
  const packages = platform.querySelector(".packages");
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
  platform.onkeydown = (event) => {
    if (event.key === "Escape" && !packages.hidden) {
      showPackages(false);
      trigger.focus();
    }
  };
  document.addEventListener("click", (event) => {
    if (!platform.contains(event.target) || packages.contains(event.target))
      showPackages(false);
  });
  platform.onfocusout = (event) => {
    if (!platform.contains(event.relatedTarget)) showPackages(false);
  };
});

// Keep the selected alpha available even when GitHub's API is rate-limited.
// Only stable releases may replace it automatically, one product at a time.
const featured = "0.1.0-alpha.15";
const base = "https://github.com/NicolasFerec/ferelix/releases/download/";
const downloads = new Map();

function files(product, version) {
  if (product === "android") return { apk: `ferelix-android-${version}.apk` };
  const channel = version.includes("-") ? "preview" : "stable";
  return {
    x64: `Ferelix-Server-${version}-win-x64.exe`,
    arm64: `Ferelix-Server-${version}-win-arm64.exe`,
    deb: `ferelix-installer-${channel}.deb`,
    rpm: `ferelix-installer-${channel}.rpm`,
  };
}

function showDownloads() {
  for (const [product, { version, sizes }] of downloads) {
    $("#" + product + "-version").textContent = version;
    if (product === "server")
      all(".image-version").forEach((el) => { el.textContent = version; });
    for (const [id, file] of Object.entries(files(product, version))) {
      const url = `${base}${product}/v${version}/${file}`;
      const mb = sizes[id] && (sizes[id] / 1048576).toFixed(1);
      const size = mb ? " · " + text(mb.replace(".", ",") + " Mo", mb + " MB") : "";
      if (id === "apk") {
        all(".apk").forEach((link) => {
          link.href = url;
          link.hidden = false;
          link.title = "Android · " + version + size;
          link.setAttribute("aria-label", text("Télécharger l’APK Android", "Download Android APK") + " " + version);
        });
      } else {
        const link = $("#" + id);
        link.href = url;
        const linux = id === "deb" || id === "rpm";
        link.querySelector("small").textContent = linux
          ? "x64 / ARM64 · " + text("Installation en ligne", "Online setup") +
            (version.includes("-") ? text(" · Canal de préversion", " · Preview channel") : "")
          : version + size;
      }
    }
  }
  showRecommendation();
}

detectPlatform().then((result) => {
  recommendation = result;
  if (result?.platform) {
    const platform = $("#" + result.platform);
    platform.parentElement.prepend(platform);
    if (result.file) {
      platform.querySelector(".packages").prepend($("#" + result.file));
    } else {
      // Open the existing picker directly when only the OS is known.
      $("#recommended").onclick = (event) => {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        event.stopPropagation();
        const trigger = platform.querySelector("button");
        trigger.scrollIntoView({ behavior: "instant", block: "center" });
        trigger.focus({ preventScroll: true });
        if (trigger.getAttribute("aria-expanded") !== "true") trigger.click();
      };
    }
  }
  showRecommendation();
});

for (const product of ["server", "android"])
  downloads.set(product, { version: featured, sizes: {} });
showDownloads();
document.addEventListener("ferelix:language", showDownloads);

async function releases() {
  try {
    let next = "https://api.github.com/repos/NicolasFerec/ferelix/releases?per_page=100";
    const stable = new Set();
    while (next && stable.size < 2) {
      const response = await fetch(next, { signal: AbortSignal.timeout(4500) });
      if (!response.ok) return;
      const list = await response.json();
      for (const release of list.sort(
        (a, b) => Date.parse(b.published_at) - Date.parse(a.published_at),
      )) {
        if (release.draft || !release.published_at) continue;
        const match = /^(server|android)\/v(\d+\.\d+\.\d+(?:-alpha\.\d+)?)$/.exec(release.tag_name);
        if (!match) continue;
        const [, product, version] = match;
        if (stable.has(product)) continue;
        if (version !== featured && (release.prerelease || version.includes("-"))) continue;
        const sizes = {};
        const expected = Object.entries(files(product, version));
        for (const [id, name] of expected) {
          const asset = release.assets.find((a) => a.name === name && a.state === "uploaded" && a.size > 0);
          if (asset) sizes[id] = asset.size;
        }
        if (Object.keys(sizes).length !== expected.length) continue;
        downloads.set(product, { version, sizes });
        if (version !== featured) stable.add(product);
      }
      showDownloads();
      next = response.headers.get("link")?.match(/<([^>]+)>; rel="next"/)?.[1];
    }
  } catch {
    // Keep the pinned links if the release API is unavailable.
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
