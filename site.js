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
    if (!platform.contains(event.target) || (packages.contains(event.target) && platform.id !== "client-linux"))
      showPackages(false);
  });
  platform.onfocusout = (event) => {
    if (!platform.contains(event.relatedTarget)) showPackages(false);
  };
});

// The server owns GitHub Latest. Client releases are independent.
async function latestServer() {
  const release = await releaseJSON(api + "/latest", AbortSignal.timeout(4500));
  if (!published(release)) return;
  const match = /^(server\/)?v(\d+\.\d+\.\d+(?:-[\w.-]+)?)$/.exec(release.tag_name);
  if (!match) return;
  const version = match[2];
  if (match[1] && version.includes("-")) return;
  const files = {
    x64: assetFor(release, `Ferelix-Server-${version}-win-x64.exe`),
    arm64: assetFor(release, `Ferelix-Server-${version}-win-arm64.exe`),
    deb: assetFor(release, "ferelix-installer-stable.deb"),
    rpm: assetFor(release, "ferelix-installer-stable.rpm"),
  };
  const image = release.body?.match(/docker pull ghcr\.io\/nicolasferec\/ferelix-server:([\w.-]+)(?=`|\s|$)/)?.[1];
  // Legacy combined releases also carried the Android APK.
  const apk = !match[1] && assetFor(release, `ferelix-android-${version}.apk`);
  return { version, files, docker: image === version, apk };
}

function sizeOf(file) {
  const mb = (file.size / 1048576).toFixed(1);
  return text(mb.replace(".", ",") + " Mo", mb + " MB");
}

function packageLink(file, title, detail) {
  const link = document.createElement("a");
  link.href = file.browser_download_url;
  link.download = file.name;
  link.textContent = title;
  const small = document.createElement("small");
  small.textContent = detail;
  link.append(small);
  return link;
}

function renderDesktop({ windows, linux, version }) {
  const cpu = arch => arch === "x64" ? "x64" : "ARM64";
  $("#client-windows").hidden = !windows.length;
  $("#client-linux").hidden = !linux.length;
  $("#client-installers").replaceChildren(...windows.map(({ arch, file }) =>
    packageLink(file, "Windows " + cpu(arch), version + " · " + sizeOf(file))));
  const menu = $("#client-packages");
  const hint = document.createElement("small");
  hint.textContent = text("Téléchargez et installez les deux paquets de votre système.",
    "Download and install both packages for your system.");
  hint.textContent = version + " · " + hint.textContent;
  menu.replaceChildren(hint);
  for (const { arch, format, host, ui } of linux) {
    const row = document.createElement("div");
    row.className = "package-pair";
    const title = document.createElement("strong");
    title.textContent = (format === "deb" ? "DEB · Debian / Ubuntu" : "RPM · Fedora") + " · " + cpu(arch);
    row.append(title, packageLink(host, text("1. Lecteur", "1. Player"), sizeOf(host)),
      packageLink(ui, "2. Interface", sizeOf(ui)));
    menu.append(row);
  }
}

let latest, android, tizen, desktop;
function renderDownloads() {
  const { files = {}, version, docker, apk } = latest || {};
  const server = docker || Object.values(files).some(Boolean);
  const mobile = android || (apk && { file: apk, version });
  const windows = desktop?.windows.length;
  const linux = desktop?.linux.length;
  const available = server || mobile || tizen || windows || linux;
  all('#downloads, a[href="#downloads"]').forEach(el => { el.hidden = !available; });
  $("#server-downloads").hidden = !server;
  $("#server-version").textContent = version || "";
  $("#windows").hidden = !files.x64 && !files.arm64;
  $("#linux").hidden = !files.deb && !files.rpm;
  if (docker) {
    all(".image-version").forEach(el => { el.textContent = version; });
    $('[data-dialog="docker"]').hidden = false;
    $('[data-dialog="unraid"]').hidden = false;
  }
  for (const [id, file] of Object.entries(files)) {
    if (!file) continue;
    const link = $("#" + id);
    link.href = file.browser_download_url;
    link.hidden = false;
    link.querySelector("small").textContent = id === "deb" || id === "rpm"
      ? "x64 / ARM64 · " + text("Installation en ligne", "Online setup")
      : version + " · " + sizeOf(file);
  }

  $("#client-downloads").hidden = !available;
  $('[data-dialog="browser"]').hidden = !server;
  $("#client-description").textContent = [
    server && text("Le lecteur web est inclus avec le serveur.", "The web player is included with the server."),
    mobile && text("Installez l’application Android sur téléphone, tablette ou TV.", "Install the Android app on your phone, tablet or TV."),
    tizen && text("Compatible avec les TV Samsung sous Tizen 6.5 ou plus récent.", "Supports Samsung TVs running Tizen 6.5 or later."),
    (windows || linux) && text("Ferelix Desktop décode vos vidéos sur votre ordinateur.", "Ferelix Desktop decodes videos on your computer."),
  ].filter(Boolean).join(" ");
  $("#android-version").hidden = !mobile;
  $("#android-version").textContent = mobile?.version || "";
  if (mobile) {
    const link = $(".apk");
    link.href = mobile.file.browser_download_url;
    link.hidden = false;
    link.title = "Android · " + mobile.version + " · " + sizeOf(mobile.file);
    link.setAttribute("aria-label", text("Télécharger l’APK Android", "Download Android APK") + " " + mobile.version);
  }
  if (tizen) {
    const guide = document.createElement("a");
    guide.href = "samsung.html";
    guide.textContent = text("Guide d’installation Samsung", "Samsung installation guide");
    $("#client-description").append(" ", guide);
    const button = $(".tizen");
    button.hidden = false;
    button.href = tizen.file.browser_download_url;
    button.download = tizen.file.name;
    button.title = text("Télécharger le ZIP et ouvrir le guide", "Download ZIP and open the guide");
    button.setAttribute("aria-label", "Samsung · " + button.title + " " + tizen.version);
    button.onclick = event => {
      if (!event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey)
        window.open("samsung.html", "_blank", "noopener");
    };
  }
  if (desktop) renderDesktop(desktop);
}

document.addEventListener("ferelix:language", renderDownloads);
latestServer().then(server => {
  latest = server;
  renderDownloads();
});
stableClients(["android", "tizen", "desktop"]).then(async clients => {
  ({ android, tizen } = clients);
  renderDownloads();
  desktop = await clients.desktop;
  if (desktop) renderDownloads();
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
