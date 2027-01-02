const $ = selector => document.querySelector(selector);
stableClients(["tizen"]).then(({ tizen }) => {
  if (!tizen) {
    $("#unavailable").hidden = false;
    return;
  }
  $("#zip").href = tizen.file.browser_download_url;
  $("#zip small").textContent = tizen.version;
  $("#zip").hidden = false;
}).catch(() => { $("#unavailable").hidden = false; });

function prepareCommand() {
  const linux = $("#os").value === "Linux";
  $("#windows").hidden = linux;
  $("#linux").hidden = !linux;
  const ip = $("#ip").value.trim();
  const parts = ip.split(".");
  const valid = parts.length === 4 && parts.every(n => /^(0|[1-9]\d{0,2})$/.test(n) && Number(n) <= 255);
  $("#hint").hidden = valid;
  const profile = $("#profile").value.trim();
  const validProfile = /^[A-Za-z][A-Za-z0-9_-]*$/.test(profile);
  $("#profile-hint").hidden = validProfile;
  $("#ready").hidden = !valid || !validProfile;
  $('[role="status"]').textContent = "";
  $("#command").textContent = !valid || !validProfile ? "" : linux
    ? `bash install.sh --tv ${ip} --profile ${profile}`
    : `.\\install.ps1 -Tv ${ip} -Profile ${profile}`;
}
$("#os").onchange = $("#ip").oninput = $("#profile").oninput = prepareCommand;
document.addEventListener("ferelix:language", prepareCommand);
$("#copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText($("#command").textContent);
    $('[role="status"]').textContent = language.text("Commande copiée", "Copied");
  } catch {
    $('[role="status"]').textContent = language.text("Sélectionnez le texte et copiez-le.", "Select and copy the text.");
  }
};
