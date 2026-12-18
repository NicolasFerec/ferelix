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
  $("#android").hidden = false;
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
$("#install-more").onclick = $("#install").onclick = () =>
  $("#docker").showModal();
all("dialog").forEach((d) => {
  d.querySelector(".close").onclick = () => d.close();
  d.onclick = (e) => {
    if (e.target === d) d.close();
  };
});
$("#copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText($("#cmd").textContent);
    $("#copy span").textContent = "Commande copiée";
  } catch {
    getSelection().selectAllChildren($("#cmd"));
    $("#copy span").textContent = "Sélection prête à copier";
  }
  setTimeout(() => ($("#copy span").textContent = "Copier la commande"), 2200);
};
