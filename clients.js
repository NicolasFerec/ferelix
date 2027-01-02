const repository = "NicolasFerec/ferelix";
const api = `https://api.github.com/repos/${repository}/releases`;

function published(release) {
  return release?.draft === false && release.prerelease === false && release.published_at
    && typeof release.tag_name === "string" && Array.isArray(release.assets);
}

function assetFor(release, name) {
  const root = `https://github.com/${repository}/releases/download/`;
  return release.assets.find(asset => asset?.name === name && asset.state === "uploaded"
    && asset.size > 0 && [release.tag_name, encodeURIComponent(release.tag_name)].some(
      tag => asset.browser_download_url === root + tag + "/" + name,
    ));
}

async function releaseJSON(url, signal) {
  try {
    const response = await fetch(url, { cache: "no-store", signal });
    if (response.ok) return await response.json();
  } catch {
    // A failed lookup must not hide another product's verified downloads.
  }
}

// UI-only releases reuse the host recorded by the stable package repository.
// The DEB and RPM for a given architecture are always published as a pair.
async function previousHost(arch, signal) {
  try {
    const url = `https://raw.githubusercontent.com/${repository}/linux-repository/apt/desktop/stable/parts/${arch}/ferelix-desktop-host/Packages`;
    const response = await fetch(url, { cache: "no-store", signal });
    if (!response.ok) return;
    const match = (await response.text()).match(/^Filename: (?:\.\/)?ferelix-desktop-host-(\d+\.\d+\.\d+)-(x86_64|aarch64)\.deb$/m);
    if (!match || match[2] !== arch) return;
    const version = match[1];
    const tag = "desktop/v" + version;
    const release = await releaseJSON(api + "/tags/" + encodeURIComponent(tag), signal);
    if (published(release) && release.tag_name === tag) return { release, version };
  } catch {
    // Missing repository metadata leaves this architecture unavailable.
  }
}

async function desktopFiles(release, version, signal) {
  const windows = [], linux = [];
  for (const arch of ["x64", "arm64"]) {
    const file = assetFor(release, `Ferelix-Desktop-${version}-${arch}.exe`);
    if (file) windows.push({ arch, file });
  }
  for (const arch of ["x86_64", "aarch64"]) {
    let previous;
    for (const format of ["deb", "rpm"]) {
      const suffix = arch + "." + format;
      const ui = assetFor(release, `ferelix-desktop-${version}-${suffix}`);
      if (!ui) continue;
      const hostName = `ferelix-desktop-host-${version}-${suffix}`;
      let host = assetFor(release, hostName);
      if (!host && !release.assets.some(asset => asset?.name === hostName)) {
        previous ??= previousHost(arch, signal);
        const source = await previous;
        if (source) host = assetFor(source.release, `ferelix-desktop-host-${source.version}-${suffix}`);
      }
      if (host) linux.push({ arch: arch === "x86_64" ? "x64" : "arm64", format, ui, host });
    }
  }
  return { windows, linux, version };
}

async function stableClients(products) {
  const clients = {};
  const endpoint = api + "?per_page=100";
  const signal = AbortSignal.timeout(6000);
  for (let page = 1; ; page++) {
    const items = await releaseJSON(page === 1 ? endpoint : endpoint + "&page=" + page, signal);
    if (!Array.isArray(items)) break;
    for (const item of items) {
      if (!published(item)) continue;
      const match = /^(tizen|android|desktop)\/v(\d+\.\d+\.\d+)$/.exec(item.tag_name);
      if (!match) continue;
      const [, product, version] = match;
      if (!products.includes(product) || clients[product]) continue;
      if (product === "desktop") {
        clients.desktop = desktopFiles(item, version, signal);
        continue;
      }
      const ext = product === "tizen" ? "zip" : "apk";
      const file = assetFor(item, `ferelix-${product}-${version}.${ext}`);
      if (file) clients[product] = { file, version };
    }
    if (products.every(product => clients[product]) || items.length < 100) break;
  }
  return clients;
}
