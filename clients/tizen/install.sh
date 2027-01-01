#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
tv= profile=
while (($#)); do
    case "$1" in
      --tv) tv=${2:-};;
      --profile) profile=${2:-};;
      *) echo "Usage: ./install.sh --tv IP --profile PROFIL" >&2; exit 2;;
    esac
    shift 2
done
[[ "$tv" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ && -n "$profile" ]] || { echo "Indiquez --tv IP et --profile PROFIL" >&2; exit 2; }
sdk=${TIZEN_STUDIO:-$HOME/tizen-studio}
export PATH="$sdk/tools:$sdk/tools/ide/bin:$PATH"
for tool in tizen sdb; do
    command -v "$tool" >/dev/null || { echo "$tool introuvable. Vérifiez TIZEN_STUDIO." >&2; exit 1; }
done
[[ -f dist/config.xml ]] || { echo "Dossier dist absent. Lancez pnpm build:tizen depuis le monorepo." >&2; exit 1; }
target="$tv:26101"
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT
sdb connect "$target"
sdb devices | awk -v tv="$target" '$1==tv && $2=="device" {found=1} END{exit !found}' || {
    echo "TV absente. Vérifiez le réseau, le mode développeur et Host PC IP." >&2; exit 1;
}
cp -R dist "$out/widget"
tizen package -t wgt -s "$profile" -o "$out" -- "$out/widget"
files=("$out"/*.wgt)
[[ ${#files[@]} == 1 && -s "${files[0]}" ]] || { echo "Échec de signature. Vérifiez le profil." >&2; exit 1; }
tizen install -s "$target" --name "$(basename "${files[0]}")" -- "$out" || {
    echo "Vérifiez le DUID, le certificat et Permit to install applications." >&2; exit 1;
}
tizen run -s "$target" -p FerelixTV1.Ferelix
