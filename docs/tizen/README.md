# Compiler et installer Ferelix sur une TV Samsung

Ce guide vous permet d’installer Ferelix sur une **TV Samsung sous Tizen 6.5 ou plus récent** depuis Windows ou Linux, sans passer par le Smart TV Store. En cas de doute, cherchez votre modèle dans le [tableau de compatibilité Samsung](https://developer.samsung.com/smarttv/develop/specifications/tv-model-groups.html).

| Votre situation | Commencez ici |
| --- | --- |
| Vous partez du code source ou aucune version Tizen n’est publiée | [Compiler depuis les sources](#compilation) |
| Vous avez téléchargé `ferelix-tizen-VERSION.zip` depuis Releases | [Vérifier et extraire l’archive](#archive) |
| Vous lisez `INSTALLATION.md` dans le dossier déjà extrait | [Préparer Tizen Studio](#sdk) |
| Ferelix est déjà installé sur cette TV | [Mettre à jour](#mise-à-jour) |

Les deux parcours donnent un dossier `dist` et deux scripts d’installation. Ensuite, [préparez Tizen Studio](#sdk), [connectez la TV](#connexion-tv), [créez votre profil de signature](#signature) et [installez Ferelix](#installation). Vous pouvez préparer les fichiers et le SDK avec la TV éteinte.

Prévoyez un compte développeur Samsung pour signer l’application et un compte Ferelix pour regarder vos vidéos. Vous aurez besoin d’un serveur Ferelix accessible depuis la TV, avec la prise en charge des appareils `tizen`. Vérifiez que vous pouvez vous connecter à son interface Web depuis un autre appareil. En cas de blocage, consultez le [dépannage](#dépannage).

## Compilation

### Récupérer le projet

Sur [GitHub](https://github.com/NicolasFerec/ferelix), ouvrez la branche ou le tag qui contient ce guide et choisissez **Code → Download ZIP**. Décompressez l’ensemble et ouvrez un terminal à la racine, là où se trouvent `package.json`, `.nvmrc` et le dossier `clients`.

Si vous préférez [Git](https://git-scm.com/downloads), utilisez ces commandes dans un dossier de travail vide lorsque la branche principale contient le client.

```sh
git clone https://github.com/NicolasFerec/ferelix.git
cd ferelix
```

Pour une autre branche ou un tag, utilisez `git clone --branch NOM https://github.com/NicolasFerec/ferelix.git` en remplaçant `NOM` par la référence choisie, puis `cd ferelix`.

**Vérifiez la présence de `clients/tizen/package.json` avant de continuer.** Si le fichier manque, choisissez une révision qui inclut le client Samsung. Conservez le dépôt complet. La commande de compilation inclut le mode TV de `clients/web` dans le paquet Samsung. Vous n’avez pas à compiler séparément le site Web.

### Préparer Node.js et pnpm

Installez [Node.js](https://nodejs.org/en/download) dans la version indiquée par `.nvmrc` (26.15.0 pour cette révision). Sous Linux avec nvm, exécutez `nvm install` puis `nvm use` à la racine. Refaites `nvm use` si vous ouvrez un autre terminal.

Installez [pnpm](https://pnpm.io/installation) si nécessaire. La version attendue figure dans le champ `packageManager` du fichier `package.json` à la racine.

```sh
npm install --global pnpm@12.29.0
node --version
pnpm --version
```

Les deux dernières commandes doivent afficher `v26.15.0` et `12.29.0`. Sous Windows, si PowerShell bloque `npm.ps1` ou `pnpm.ps1`, utilisez `npm.cmd` ou `pnpm.cmd` pour ces commandes et les suivantes.

### Construire le client

Depuis la racine du dépôt, sous Linux ou Windows PowerShell, exécutez les commandes une par une. En cas d’erreur, corrigez-la avant de continuer.

```sh
pnpm --dir clients/web install --frozen-lockfile
pnpm --dir clients/tizen install --frozen-lockfile
pnpm build:tizen --no-zip
cd clients/tizen
```

**Résultat attendu** — Le terminal affiche `dist/ ready for signing`. Le dossier courant contient `install.sh`, `install.ps1` et `dist/`, avec `config.xml`, `icon.png`, `index.html` et `assets/`. Gardez ce terminal ouvert et [passez au SDK](#sdk).

Pour produire aussi une archive à transférer sur un autre ordinateur, installez Info-ZIP et lancez `pnpm build:tizen` à la racine. Le ZIP et sa somme SHA-256 se trouvent dans `clients/tizen/build/`.

## Archive

Si vous avez déjà compilé le client, [passez au SDK](#sdk). Cette option permet d’installer une version précompilée sans Git, Node.js ni pnpm.

1. Ouvrez les [versions de Ferelix](https://github.com/NicolasFerec/ferelix/releases) et cherchez **Ferelix Tizen**, y compris dans les préversions. Si aucune n’est proposée, utilisez les [sources](#compilation).
2. Sous **Assets**, téléchargez `ferelix-tizen-VERSION.zip` et le fichier de même nom terminé par `.sha256` dans un dossier vide. Le ZIP automatique **Source code** correspond au parcours de compilation.
3. Ouvrez un terminal dans le dossier du téléchargement. Utilisez le bloc adapté à votre système. Si la vérification échoue, arrêtez-vous et téléchargez à nouveau les deux fichiers de la même version.

**Linux** — Avec `sha256sum` et `unzip`, vérifiez que le contrôle indique `OK` avant l’extraction.

```bash
sha256sum --check ferelix-tizen-*.zip.sha256 && unzip ferelix-tizen-*.zip -d ferelix-tv
cd ferelix-tv
```

**Windows PowerShell** — Le contrôle interrompt l’extraction si la somme diffère.

```powershell
$zip = Get-Item .\ferelix-tizen-*.zip
$expected = (Get-Content -LiteralPath ($zip.FullName + '.sha256') -Raw).Split(' ')[0]
if ((Get-FileHash -LiteralPath $zip.FullName -Algorithm SHA256).Hash -ne $expected) {
    throw 'Archive incorrecte. Téléchargez de nouveau les deux fichiers.'
}
Expand-Archive -LiteralPath $zip.FullName -DestinationPath .\ferelix-tv
Set-Location .\ferelix-tv
```

Vous devez voir `dist/`, `install.sh`, `install.ps1` et `INSTALLATION.md` côte à côte. Gardez ce terminal ouvert.

## SDK

### Installer les outils Samsung sur le PC

1. Suivez le [guide illustré du SDK TV](https://developer.samsung.com/smarttv/develop/getting-started/setting-up-sdk/installing-tv-sdk.html). Choisissez **Tizen Studio avec IDE** pour accéder aux menus décrits ici. Notez le dossier d’installation du SDK.
2. Ouvrez **Package Manager**. Dans **Main SDK**, vérifiez que les outils Web CLI, SDB, Device Manager et Certificate Manager sont installés.
3. Dans **Extension SDK**, installez **TV Extensions** et **Samsung Certificate Extension** à jour (version 2.0.73 ou ultérieure pour les certificats). Attendez la fin de l’installation avant de lancer Tizen Studio.

Dans le terminal gardé ouvert, adaptez la première ligne si votre SDK est installé ailleurs. Ces réglages s’appliquent à ce terminal.

**Linux**

```bash
export TIZEN_STUDIO="$HOME/tizen-studio"
export PATH="$TIZEN_STUDIO/tools:$TIZEN_STUDIO/tools/ide/bin:$PATH"
tizen version
sdb version
```

**Windows PowerShell**

```powershell
$env:TIZEN_STUDIO = 'C:\tizen-studio'
$env:Path = "$env:TIZEN_STUDIO\tools;$env:TIZEN_STUDIO\tools\ide\bin;$env:Path"
tizen version
sdb version
```

Les deux commandes doivent afficher une version. Si un outil manque, vérifiez le dossier du SDK et les paquets installés.

## Connexion TV

### Relever les adresses

Le PC et la TV doivent pouvoir communiquer sur le même réseau local. Voici trois adresses d’exemple à remplacer par les vôtres.

| Adresse | Où la trouver | Où la saisir |
| --- | --- | --- |
| TV · `192.168.1.50` | Paramètres réseau de la TV → État du réseau → Paramètres IP | Device Manager et script d’installation |
| PC · `192.168.1.10` | Windows · `ipconfig` sur la carte active. Linux · valeur `src` dans `ip route get 192.168.1.50` | Champ **Host PC IP** sur la TV |
| Serveur · `https://media.example.org` | Adresse qui ouvre Ferelix dans le navigateur | Écran de connexion de Ferelix sur la TV |

Le PC peut aussi héberger le serveur. Dans ce cas, utilisez son adresse réseau avec le port du serveur, par exemple `http://192.168.1.10:8005` sur un réseau de confiance.

### Activer le mode développeur

1. Ouvrez **Accueil → Apps → Paramètres des applications** sur la TV. Selon le modèle, restez sur l’écran **Apps**.
2. Saisissez **12345** avec la télécommande. Sur une Smart Remote, appuyez sur **123** pour afficher le pavé numérique.
3. Activez **Developer Mode**, saisissez l’adresse **du PC** dans **Host PC IP** et validez avec **OK**.
4. Redémarrez complètement la TV. Sur les modèles compatibles, maintenez Marche/Arrêt jusqu’à la réapparition du logo Samsung. Rouvrez **Apps** et vérifiez la mention **Develop Mode**. Si elle était déjà présente, vérifiez simplement l’adresse du PC autorisé.

### Relier la TV à Tizen Studio

Dans **Tools → Device Manager → Remote Device Manager**, cliquez sur **+**. Donnez un nom à la TV, saisissez son adresse IP et le port **26101**, puis cliquez sur **Add**. Activez **Connection**. [Voir les écrans Samsung](https://developer.samsung.com/smarttv/develop/getting-started/using-sdk/tv-device.html).

Pour établir ou vérifier la connexion depuis le terminal, utilisez l’adresse de la TV.

```sh
sdb connect 192.168.1.50:26101
sdb devices
```

Repérez la ligne `192.168.1.50:26101` avec l’état `device`. Si vous voyez seulement `emulator-26101`, vous êtes connecté à l’émulateur. Gardez le port 26101 sur le réseau local.

## Signature

### Créer un profil Samsung pour cette TV

Cette étape nécessite un compte développeur Samsung. Le certificat auteur identifie le signataire des mises à jour. Le certificat distributeur énumère les appareils autorisés par leur identifiant unique, le **DUID**.

1. Dans **Tools → Certificate Manager**, cliquez sur **+**, sélectionnez **Samsung → TV**, puis nommez le profil **Ferelix**. Si **Samsung** manque, vérifiez l’extension de certificats dans Package Manager.
2. Choisissez **Create a new author certificate**. Renseignez un nom et un mot de passe de signature. Connectez-vous à Samsung dans le navigateur ouvert par l’assistant et revenez à Tizen Studio. Si vous avez déjà signé Ferelix, choisissez **Select an existing author certificate** et importez votre `author.p12`.
3. Choisissez **Create a new distributor certificate**, niveau **Public**. Cliquez sur **+** près de la TV connectée et vérifiez son DUID. Pour plusieurs TV, ajoutez chaque DUID. Terminez avec **Finish**.
4. Sélectionnez **Ferelix** comme profil actif. Vérifiez avec `tizen security-profiles list` que le profil apparaît.
5. Dans **Device Manager**, faites un clic droit sur la TV connectée et choisissez **Permit to install applications**. Sélectionnez **Ferelix** si demandé. Avec le profil actif, l’équivalent en ligne de commande est `tizen install-permit -s 192.168.1.50:26101` en utilisant votre adresse de TV.

**Conservez une sauvegarde privée de `author.p12` et de son mot de passe.** Gardez les certificats et les mots de passe hors du dépôt et des archives distribuées. [Voir l’assistant de création des certificats Samsung](https://developer.samsung.com/smarttv/develop/getting-started/setting-up-sdk/creating-certificates.html).

## Installation

Dans le dossier contenant `dist` et les scripts, remplacez `192.168.1.50` par l’adresse de votre TV. Si le profil porte un autre nom, remplacez aussi `Ferelix`.

**Linux**

```bash
bash install.sh --tv 192.168.1.50 --profile Ferelix
```

**Windows PowerShell**

```powershell
.\install.ps1 -Tv 192.168.1.50 -Profile Ferelix
```

Le script signe une copie de `dist` sur votre ordinateur, transfère le paquet `Ferelix.wgt` à la TV, installe l’application et la lance. Il supprime ensuite la copie temporaire. Après le message `Tizen application is successfully installed`, attendez l’écran de connexion.

### Signer et installer manuellement

Cette variante est utile pour conserver le fichier `.wgt` ou identifier l’étape qui échoue. Utilisez un dossier de travail vide à chaque tentative. Les commandes ci-dessous partent du même dossier que les scripts, avec la TV connectée et autorisée.

**Linux**

```bash
work=$(mktemp -d)
cp -R dist "$work/widget"
tizen package -t wgt -s Ferelix -o "$work" -- "$work/widget"
tizen install -s 192.168.1.50:26101 --name Ferelix.wgt -- "$work"
tizen run -s 192.168.1.50:26101 -p FerelixTV1.Ferelix
```

**Windows PowerShell**

```powershell
$work = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $work
Copy-Item -Recurse .\dist (Join-Path $work 'widget')
tizen package -t wgt -s Ferelix -o $work -- (Join-Path $work 'widget')
tizen install -s 192.168.1.50:26101 --name Ferelix.wgt -- $work
tizen run -s 192.168.1.50:26101 -p FerelixTV1.Ferelix
```

Le fichier signé se trouve dans le dossier indiqué par `$work`. À la commande `package`, `-s` désigne le profil de signature. Pour `install` et `run`, il désigne le premier champ de `sdb devices`. [Référence de la CLI Samsung](https://developer.samsung.com/smarttv/develop/getting-started/using-sdk/command-line-interface.html).

### Essayer sur l’émulateur sans TV

Créez et lancez une TV Samsung dans **Emulator Manager**. Ajoutez son DUID au profil **Samsung → TV** avant de signer. Utilisez les commandes manuelles en remplaçant les deux occurrences de `192.168.1.50:26101` par le numéro de série indiqué par `sdb devices`, par exemple `emulator-26101`. Pour joindre un serveur qui tourne sur le PC hôte, essayez `http://10.0.2.2:8005` si le serveur écoute sur ce port.

L’[émulateur TV Samsung requiert une signature Samsung](https://developer.samsung.com/smarttv/develop/getting-started/using-sdk/tv-emulator/application-install-policy.html). Pour passer ensuite à la TV, conservez l’auteur et ajoutez le DUID du téléviseur au certificat distributeur, puis signez à nouveau.

## Première connexion

![Adresse du serveur et choix entre QR code et mot de passe sur l’émulateur Samsung](connexion.png)

1. Sélectionnez votre serveur sous **Serveurs sur le réseau local** si la TV le détecte. Vérifiez l’adresse proposée avant de continuer. Vous pouvez aussi saisir l’adresse du serveur, avec son port et son chemin de base si nécessaire. Sans protocole, Ferelix utilise HTTPS. Pour un serveur local en HTTP, indiquez explicitement `http://`. Ferelix vérifie le serveur avant de lancer l’association ou d’afficher le formulaire de connexion. `localhost` désigne la TV elle-même.
2. Choisissez **Associer par QR code**. Scannez le QR avec un téléphone connecté à Ferelix ou ouvrez `/tv` sur l’interface Web et entrez le code. Vérifiez le compte et validez dans les cinq minutes. Vous pouvez aussi choisir **Utiliser un mot de passe**.
3. Ouvrez une fiche et lancez une vidéo. Les flèches déplacent la sélection, **OK** valide, **Retour** masque les commandes puis quitte la vidéo. Le bandeau permet de choisir les pistes et la qualité. La mise en arrière-plan ferme la lecture. Reprenez depuis la fiche.

### Activer la découverte locale (facultatif)

À l’ouverture de l’écran de connexion, Ferelix recherche les serveurs pendant environ trois secondes. Choisissez **Relancer la recherche** pour réessayer. La découverte est expérimentale sur Samsung. Si la TV ne fournit pas les sockets UDP nécessaires, la liste et le bouton restent masqués. La saisie manuelle reste disponible.

1. Dans l’assistant de configuration ou dans **Paramètres généraux → Accès à distance**, cochez **Activer la découverte sur le réseau local**. Le serveur applique ce réglage sans redémarrage.
2. En HTTP local, renseignez le port accessible depuis la TV, par exemple `8659`. Avec un proxy externe, renseignez l’URL HTTPS publique complète, chemin compris. Cette adresse doit être accessible depuis la TV.
3. Sous Docker, publiez `45821:45821/udp` sur le réseau privé. Sur une installation Unraid existante, vérifiez dans **Docker → Ferelix → Edit** que le port **UDP 45821** est présent côté hôte et conteneur. Consultez le [guide Docker et Unraid](../remote-access.md#docker-desktop-et-docker-en-mode-bridge) avant de recréer le conteneur. Aucun conteneur d’annonce supplémentaire n’est requis pour la diffusion UDP. Ne redirigez jamais ce port depuis Internet.
4. Sur la TV, vérifiez l’adresse proposée avant de la sélectionner. La découverte seule n’authentifie pas le serveur. La sélection remplit le champ, puis vous choisissez comment vous connecter.

Si rien n’apparaît, vérifiez que les appareils sont sur le même réseau et que le Wi-Fi ne les isole pas. En HTTP local, Ferelix essaie aussi mDNS (UDP 5353), utile si la TV ne permet pas la diffusion sur le port 45821. Si les deux méthodes échouent, saisissez l’adresse complète.

![Lecture d’une mire de test dans le simulateur Web Samsung](lecture.png)

Depuis la première affiche, appuyez sur **Gauche** pour ouvrir le menu latéral. **Droite** ou **Retour** redonne le focus à l’affiche. Dans une bibliothèque, choisissez **Films** ou **Séries** pour accéder au tri, aux filtres avancés et à l’index alphabétique. Maintenez **OK** sur une affiche locale pour sélectionner plusieurs titres. Ferelix vous indique combien de titres seront modifiés avant confirmation.

Dans **Mon profil**, vous pouvez consulter l’activité et les appareils connectés, modifier les favoris et choisir le comportement des intros et génériques. La taille, le décalage et l’incrustation des sous-titres se règlent pour cette TV. Les préférences de langue et la lecture automatique suivent le compte.

Sur une TV partagée, utilisez le sélecteur de comptes. Chaque compte mémorisé conserve son jeton de renouvellement sur la TV. Pour retirer l’accès, déconnectez le compte en bas de l’accueil ou révoquez **Samsung TV** dans les appareils connectés du client Web.

## Mise à jour

1. Extrayez la nouvelle archive dans un autre dossier ou récupérez les sources à jour et répétez la [compilation](#compilation). Pour reproduire la version d’un tag, retirez le préfixe `tizen/v` et conservez le suffixe de préversion. Par exemple, pour `tizen/v0.1.0-alpha.2`, exécutez `export TIZEN_VERSION=0.1.0-alpha.2` sous Linux ou `$env:TIZEN_VERSION = '0.1.0-alpha.2'` sous PowerShell avant la compilation. Sans cette variable, la version de développement est `0.1.0-alpha.1`.
2. Reconnectez la TV. Si son adresse IP a changé, utilisez la nouvelle adresse. Si vous changez de PC, mettez aussi à jour **Host PC IP**.
3. Relancez le [script d’installation](#installation) avec **le même certificat auteur**. Si le distributeur expire ou que vous ajoutez une TV, recréez-le avec tous les DUID souhaités et répétez **Permit to install applications**.
4. Ouvrez Ferelix et vérifiez le compte. Une nouvelle association peut être nécessaire. La progression synchronisée reste sur le serveur.

Pour désinstaller, révoquez les accès dans Ferelix, puis ouvrez **Apps → Paramètres → Ferelix → Supprimer** sur la TV. Si vous désactivez le mode développeur, réactivez-le avant la prochaine installation.

## Dépannage

| Symptôme | Que vérifier |
| --- | --- |
| Dossier `clients/tizen` absent | Vérifiez la branche ou le tag et la racine du dépôt. Un ZIP de version contient déjà `dist` et les scripts. |
| Module `../web/…` ou `../shared/…` introuvable | Récupérez le monorepo complet, puis relancez les commandes depuis sa racine. |
| `zip` introuvable pendant la compilation | Utilisez `pnpm build:tizen --no-zip` pour une installation locale. |
| `sdb` ou `tizen` introuvable | Vérifiez les chemins du [SDK](#sdk) dans le terminal utilisé pour installer. |
| PowerShell bloque `install.ps1` | Vérifiez la provenance et le contenu du script. Vous pouvez aussi suivre les commandes manuelles. |
| TV absente ou `offline` | Contrôlez les deux IP, le Wi-Fi invité, le VPN et le mode développeur. Relancez `sdb connect 192.168.1.50:26101` avec votre IP de TV, puis `sdb devices`. |
| `ERR_CONNECTION_REFUSED` sur `localhost` après la connexion Samsung | Relancez la demande dans l’outil de signature, gardez-le ouvert sur le même PC que le navigateur et utilisez le nouvel onglet. |
| Signature refusée, erreur 1010 ou 118, -12 | Vérifiez le profil **Samsung → TV**, le DUID, la validité des certificats et **Permit to install applications**. Signez à nouveau après toute modification. |
| Lancement 1013 | Ouvrez Ferelix depuis Apps, puis redémarrez la TV si nécessaire. |
| Erreur 422 ou association refusée | Vérifiez que le serveur accepte le type d’appareil `tizen`, puis générez un nouveau code. |
| Serveur inaccessible ou écran noir | Testez l’adresse depuis un autre appareil, le certificat HTTPS et le port. Essayez un MP4 H.264/AAC puis une qualité 720p. Vérifiez FFmpeg et les sessions dans le tableau de bord. |
