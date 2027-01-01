const repository = "NicolasFerec/ferelix";
const patterns = {
  x64: /^Ferelix-Server-.+-win-x64\.exe$/,
  arm64: /^Ferelix-Server-.+-win-arm64\.exe$/,
  deb: /^ferelix-installer-stable\.deb$/,
  rpm: /^ferelix-installer-stable\.rpm$/,
  zip: /^ferelix-tizen-\d+\.\d+\.\d+\.zip$/,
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

// Latest belongs to the server. Resolve each client from its own published tags.
async function stableClients(products) {
  const clients = {};
  const endpoint = `https://api.github.com/repos/${repository}/releases?per_page=100`;
  const signal = AbortSignal.timeout(6000);
  for (let page = 1; ; page++) {
    const response = await fetch(page === 1 ? endpoint : endpoint + "&page=" + page, {
      cache: "no-store", signal,
    });
    if (!response.ok) break;
    const items = await response.json();
    if (!Array.isArray(items)) break;
    for (const item of items) {
      if (item.draft !== false || item.prerelease !== false || !item.published_at) continue;
      const match = /^(tizen|android)\/v(\d+\.\d+\.\d+)$/.exec(item.tag_name);
      if (!match) continue;
      const [, product, version] = match;
      if (!products.includes(product) || clients[product]) continue;
      const ext = product === "tizen" ? "zip" : "apk";
      const file = releaseFiles(item)[ext];
      if (file?.name === `ferelix-${product}-${version}.${ext}`) {
        clients[product] = { file, version };
      }
    }
    if (products.every(product => clients[product]) || items.length < 100) break;
  }
  return clients;
}
