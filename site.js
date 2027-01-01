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

function showRecommendation(recommendation, version) {
  const link = $("#recommended");
  const label = $("#download-label");
  if (!recommendation) {
    label.textContent = text("Télécharger", "Download");
    return;
  }
  const { file, docker } = recommendation;
  const suffix = { x64: "x64", arm64: "ARM64", deb: "DEB", rpm: "RPM", apk: "APK" };
  const android = file === "apk";
  const target = docker ? "Linux · Docker" : recommendation.label + (file ? " " + suffix[file] : "");
  label.textContent = docker
    ? text("Installer le serveur", "Install the server")
    : android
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

// GitHub owns the Latest designation. Never infer it from a version or release date.
const repository = "NicolasFerec/ferelix";
const patterns = {
  x64: /^Ferelix-Server-.+-win-x64\.exe$/,
  arm64: /^Ferelix-Server-.+-win-arm64\.exe$/,
  deb: /^ferelix-installer-stable\.deb$/,
  rpm: /^ferelix-installer-stable\.rpm$/,
  apk: /^ferelix-android-.+\.apk$/,
};

function releaseFiles(release) {
  const files = {};
  const root = `https://github.com/${repository}/releases/download/`;
  for (const asset of release.assets) {
    if (asset.state !== "uploaded" || !(asset.size > 0) || !/^[\w.+-]+$/.test(asset.name)) continue;
    if (![release.tag_name, encodeURIComponent(release.tag_name)].some(
      (tag) => asset.browser_download_url === root + tag + "/" + asset.name,
    )) continue;
    for (const [id, pattern] of Object.entries(patterns)) {
      if (pattern.test(asset.name)) files[id] = asset;
    }
  }
  return files;
}

function prepareRecommendation(result, files) {
  if (!result || (result.file === "apk" && !files.apk)) return null;
  if (result.platform === "linux" && $("#linux").hidden && !$('[data-dialog="docker"]').hidden) {
    const button = $('[data-dialog="docker"]');
    $("#recommended").onclick = (event) => {
      event.preventDefault();
      button.click();
    };
    return { docker: true };
  }
  if (result.platform && $("#" + result.platform).hidden) return null;
  if (result.file && !files[result.file]) result.file = null;
  if (result.platform) {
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
  return result;
}

// Only the server gets GitHub’s Latest badge after the split into product releases.
async function stableAndroid() {
  const response = await fetch(`https://api.github.com/repos/${repository}/releases?per_page=100`, {
    cache: "no-store", signal: AbortSignal.timeout(4500),
  });
  if (!response.ok) return;
  return (await response.json()).find((item) =>
    item.draft === false && item.prerelease === false && item.published_at &&
    /^android\/v\d+\.\d+\.\d+$/.test(item.tag_name)
  );
}

async function releases() {
  const response = await fetch(`https://api.github.com/repos/${repository}/releases/latest`, {
    cache: "no-store", signal: AbortSignal.timeout(4500),
  });
  if (!response.ok) return;
  const release = await response.json();
  if (release.draft !== false || release.prerelease !== false || !release.published_at) return;
  const version = release.tag_name.replace(/^(?:(?:server|android)\/)?v(?=\d)/, "");
  const files = releaseFiles(release);
  const image = release.body?.match(/docker pull ghcr\.io\/nicolasferec\/ferelix-server:([\w.-]+)(?=`|\s|$)/)?.[1];
  const docker = image && !["latest", "dev", "preview", "rolling"].includes(image);
  const server = Boolean(docker || files.x64 || files.arm64 || files.deb || files.rpm);
  if (!server && !files.apk) return;

  $("#windows").hidden = !files.x64 && !files.arm64;
  $("#linux").hidden = !files.deb && !files.rpm;
  if (docker) {
    all(".image-version").forEach((el) => { el.textContent = image; });
    $('[data-dialog="docker"]').hidden = false;
    $('[data-dialog="unraid"]').hidden = false;
  }
  const platform = await detectPlatform();
  let recommendation = prepareRecommendation(platform, files);
  let androidVersion = files.apk ? version : "";
  function render() {
    for (const [id, asset] of Object.entries(files)) {
      const mb = (asset.size / 1048576).toFixed(1);
      const size = text(mb.replace(".", ",") + " Mo", mb + " MB");
      if (id === "apk") {
        all(".apk").forEach((link) => {
          link.href = asset.browser_download_url;
          link.hidden = false;
          link.title = "Android · " + androidVersion + " · " + size;
          link.setAttribute("aria-label", text("Télécharger l’APK Android", "Download Android APK") + " " + androidVersion);
        });
      } else {
        const link = $("#" + id);
        link.href = asset.browser_download_url;
        link.hidden = false;
        link.querySelector("small").textContent = id === "deb" || id === "rpm"
          ? "x64 / ARM64 · " + text("Installation en ligne", "Online setup")
          : version + " · " + size;
      }
    }
    $("#client-description").textContent = [
      server && text("Le lecteur web est inclus avec le serveur.", "The web player is included with the server."),
      files.apk && text("Installez l’application Android sur téléphone, tablette ou TV.", "Install the Android app on your phone, tablet or TV."),
      text("Sur TV Samsung, suivez le guide pour Tizen 6.5 ou version ultérieure.", "On Samsung TVs, follow the guide for Tizen 6.5 or later."),
    ].filter(Boolean).join(" ");
    $("#android-version").hidden = !androidVersion;
    $("#android-version").textContent = androidVersion;
    showRecommendation(recommendation, recommendation?.file === "apk" ? androidVersion : version);
  }
  render();
  document.addEventListener("ferelix:language", render);
  $("#server-downloads").hidden = !server;
  $("#client-downloads").hidden = false;
  $('[data-dialog="browser"]').hidden = !server;
  $("#server-version").textContent = version;
  all('#downloads, header a[href="#downloads"], #recommended').forEach((el) => { el.hidden = false; });

  if (!files.apk && release.tag_name.startsWith("server/")) {
    const android = await stableAndroid();
    const apk = android && releaseFiles(android).apk;
    if (!apk) return;
    files.apk = apk;
    androidVersion = android.tag_name.slice("android/v".length);
    if (platform?.file === "apk") recommendation = prepareRecommendation(platform, files);
    render();
  }
}
releases().catch(() => {
  // Keep only downloads already verified against published releases.
});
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
