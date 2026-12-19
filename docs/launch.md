# Lancement public de Ferelix

Feuille de route de distribution · Vérification du 19 décembre 2026

Utiliser cette page pour préparer les canaux de distribution. Pour publier une version, suivre ensuite le [mode opératoire de release](releases.md). Le serveur et le client Android TV ont chacun leur calendrier et leurs versions.

Une case cochée indique une vérification terminée. Ajouter à côté la date, la version et un lien vers la preuve publique ou le compte rendu du test. Garder les clés, codes de récupération et accès de démonstration hors du dépôt.

## Première alpha · 0.1.0-alpha.1

Au 19 décembre 2026, aucun tag ni aucune [release GitHub](https://github.com/NicolasFerec/ferelix-server/releases) n’a été publié. Le commit vérifié est [`8615bae`](https://github.com/NicolasFerec/ferelix-server/commit/8615bae). Le dépôt est public. Une **préversion est publique** dès sa publication, même si le site ne la propose pas. Pour un essai privé, rester sur les builds de test.

- [x] 19 décembre 2026 · `8615bae` · [CI serveur et web](https://github.com/NicolasFerec/ferelix-server/actions/runs/50394433143) et [CI Android TV](https://github.com/NicolasFerec/ferelix-server/actions/runs/50394433124) réussies sur la PR #60 avant fusion.
- [x] 19 décembre 2026 · `8615bae` · Les 9 tests locaux de versionnement et de publication simulée passent avec `python3 -B -m unittest discover -s .github/scripts`. Ils vérifient notamment qu’une préversion ne déplace pas `latest`. Le workflow complet reste à éprouver.
- [ ] Avant publication, valider les sauvegardes des clés, tester les [paquets Linux](https://github.com/NicolasFerec/ferelix-server/actions/workflows/linux-packages.yml) sans publication si on les inclut et vérifier le commit de `main` choisi pour la sortie.
- [ ] Dans [Publish release](https://github.com/NicolasFerec/ferelix-server/actions/workflows/release.yml), choisir **Run workflow**, branche `main`, produit `server`, version `0.1.0-alpha.1` sans `v`. Docker et le web sont inclus. Cocher `windows` et `linux` pour joindre les installateurs. Le workflow crée lui-même le tag `server/v0.1.0-alpha.1` et marque la release comme préversion.
- [ ] Vérifier la préversion, les fichiers et leurs sommes de contrôle. Tester `docker pull ghcr.io/nicolasferec/ferelix-server:0.1.0-alpha.1` et contrôler les architectures amd64 et arm64. La publication ne modifie ni `dev` ni `latest`.
- [ ] Après validation du serveur, relancer le même workflow avec `android-tv` et `0.1.0-alpha.1`, options Windows et Linux décochées. Vérifier le tag `android-tv/v0.1.0-alpha.1`, l’APK signé, son empreinte et l’appairage.
- [ ] Pour `0.1.0-alpha.2`, tester les mises à niveau manuelles avec conservation des données. Le [client de mise à jour Windows](../windows/Host/ServerRelease.cs) ignore les préversions. Tester séparément la mise à jour automatique avec une version stable en environnement isolé.

## Ordre conseillé

| Quand | Résultat attendu | Ce qui peut attendre |
| --- | --- | --- |
| Dès maintenant | Choisir l’identité de l’éditeur, ouvrir Play Console, réserver les noms de domaine et organiser les clés | Publication publique |
| Essai privé avant publication | Installer le serveur sur une machine vierge, lire un média, mettre à jour et restaurer une sauvegarde | Référencement Unraid, dépôts Linux et certificat Windows public |
| Bêta | Un proche installe le client TV sans ADB, rejoint un serveur et reçoit une mise à jour. Les canaux de test sont clairement identifiés | Promotion vers `latest` |
| Stable, par plateforme | Installation documentée, mise à niveau testée depuis la bêta, assistance et procédure de récupération disponibles | Les plateformes qui ne sont pas prêtes peuvent sortir plus tard |

## 1. Décisions et accès à préparer en premier

- [ ] Choisir qui publie Ferelix (personne ou entreprise). Vérifier le nom et les coordonnées qui seront publics sur Google Play et dans le certificat Windows. Préparer une adresse de support durable.
- [ ] Réserver les adresses du site, de la documentation et des dépôts. Prévoir des URL HTTPS stables pour les clés publiques et les instructions d’installation.
- [ ] Activer l’authentification multifacteur, vérifier les moyens de récupération des comptes GitHub, Google et de l’hébergeur. Protéger les workflows de publication et limiter l’accès aux secrets.
- [ ] Tenir un inventaire privé des clés Android, Windows et Linux avec leur usage, empreinte publique, responsable, échéance et procédure de rotation. Tester la restauration depuis une sauvegarde chiffrée indépendante.
- [ ] Définir les versions serveur compatibles avec chaque client. Tester au moins le client précédent avec le nouveau serveur et documenter le comportement d’un client récent sur un serveur plus ancien.

## 2. Android TV et Google Play

**Existant.** Le [workflow de release](../.github/workflows/release.yml) produit un APK signé pour GitHub. L’identifiant actuel est `app.ferelix`. Le parcours Google Play reste à mettre en place.

- [ ] Créer le [compte développeur Play Console](https://support.google.com/googleplay/android-developer/answer/13628312?hl=fr), régler les frais et valider l’identité. Pour une organisation, anticiper la demande de numéro D‑U‑N‑S si nécessaire.
- [ ] **Avant le premier APK public**, confirmer la stratégie de signature. Pour autoriser les mises à jour entre GitHub et Google Play, conserver la même identité de signature. Préparer sa propre clé de signature d’application, en fournir une copie à [Play App Signing](https://developer.android.com/studio/publish/app-signing) et utiliser une clé d’import distincte pour les AAB. Tester le passage d’un canal à l’autre sans désinstallation.
- [x] 19 décembre 2026 · Préparation de `0.1.0-alpha.1` · Présence des [quatre secrets Android](releases.md#android-signing) vérifiée dans les [paramètres Actions](https://github.com/NicolasFerec/ferelix-server/settings/secrets/actions). La signature réelle reste à vérifier.
- [ ] Produire aussi un Android App Bundle avec `bundleRelease`. Vérifier que les versions GitHub et Play utilisent une même séquence croissante de `versionCode`, y compris entre préversion et stable.
- [ ] Préparer la fiche FR/EN, la bannière, l’icône, les captures TV, la classification et les pays de diffusion. Contrôler les [critères TV](https://developer.android.com/develop/adaptive-apps/quality-guidelines/tv-app-quality) et le niveau d’API exigé au moment du dépôt.
- [ ] Publier la politique de confidentialité et compléter la [fiche Sécurité des données](https://support.google.com/googleplay/android-developer/answer/10787469?hl=fr) après inventaire des échanges réels, y compris les bibliothèques tierces.
- [ ] Préparer un serveur de démonstration isolé avec des médias autorisés, un compte lecteur et des [instructions d’accès pour Google](https://support.google.com/googleplay/android-developer/answer/15748846?hl=fr). Vérifier la connexion depuis l’extérieur sans accès au réseau personnel.
- [ ] Tester sur le canal interne, puis organiser une bêta fermée. Pour un compte personnel créé après le 13 novembre 2023, prévoir au moins 12 testeurs inscrits pendant 14 jours consécutifs avant la demande d’accès à la production. [Vérifier les conditions applicables](https://support.google.com/googleplay/android-developer/answer/14151465?hl=fr).
- [ ] Valider sur Mi Box Android 9 et sur une TV récente l’installation depuis le Store, l’appairage, la navigation télécommande, les pistes, la reprise et la mise à jour. Activer la [distribution Android TV](https://developer.android.com/training/tv/publishing/distribute) puis déployer progressivement.

## 3. Docker et Unraid Community Apps

**Existant.** Le [template Unraid](../docker/unraid-template.xml) pointe sur `dev`. Les préversions utilisent leur numéro exact. Seule une release stable alimente `latest`.

- [ ] Tester le téléchargement anonyme depuis GHCR, contrôler le digest et les architectures publiées. Installer sur un Unraid vierge, puis mettre à niveau avec les mêmes volumes.
- [ ] Préparer un dépôt public de templates à partir du [guide Community Apps](https://ca.unraid.net/submit/help/builders). Un dépôt dédié est conseillé pour isoler son cycle de publication. Ajouter une licence acceptée à la racine, le fichier `ca_profile.xml` avec un profil renseigné, le README, l’icône et le XML. [Critères de soumission](https://ca.unraid.net/submit/help).
- [ ] Utiliser `latest` pour la fiche stable une fois le tag disponible. Pour suivre les builds de développement, remplacer `rolling` par `dev` sur les installations existantes.
- [ ] Vérifier les URL du template, de l’icône et du support, les catégories et l’ouverture de la WebUI après changement du port hôte. Tester `8659 → 8000`, `/config` persistant, `/media` en lecture seule, PUID/PGID, découverte réseau, iGPU et GPU dédié sans mode privilégié.
- [ ] Avant la sortie stable du serveur, proposer un modèle de configuration **SWAG** pour Ferelix dans le [guide d’accès distant](remote-access.md). Documenter les valeurs à adapter et tester le mode **Reverse proxy externe** en HTTPS avec l’interface Web, les WebSockets et la lecture vidéo.
- [ ] Lancer **Validate** puis **Scan** dans le [portail officiel de soumission](https://ca.unraid.net/submit). Corriger les erreurs et soumettre pour revue.
- [ ] Après acceptation, rechercher Ferelix depuis l’onglet Apps, installer depuis la fiche publique et vérifier la mise à jour ainsi que la conservation des données après réinstallation.

## 4. Windows

**Existant.** Le [packaging Windows](../windows/README.md) distingue la signature obligatoire du manifeste et la signature Authenticode facultative des exécutables. Le certificat public est un objectif pour la diffusion stable.

- [x] 19 décembre 2026 · Préparation de `0.1.0-alpha.1` · [Environnement GitHub](https://github.com/NicolasFerec/ferelix-server/settings/environments) `windows-release` limité à la branche `main` et secret `WINDOWS_UPDATE_KEY` présent.
- [x] 19 décembre 2026 · Build de test `236a200` · [CI Windows](https://github.com/NicolasFerec/ferelix-server/actions/runs/50386999586) réussie avec les tests d’installation, de signature et de mise à jour sur runner Windows.
- [ ] Vérifier la taille de la clé RSA de production (3 072 bits minimum) et restaurer sa sauvegarde chiffrée. Tester le rejet d’un manifeste altéré. Ne jamais distribuer les builds à clé jetable de la CI.
- [ ] Choisir un fournisseur de signature reconnu. Vérifier l’éligibilité à [Microsoft Artifact Signing Public Trust](https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart) sous l’identité retenue. Pour Azure, adapter [le script](../windows/sign.ps1) et configurer [OIDC](https://github.com/Azure/artifact-signing-action/blob/main/docs/OIDC.md). Le chemin PFX actuel utilise ensemble `WINDOWS_PFX` et `WINDOWS_PFX_PASSWORD`.
- [ ] Signer et horodater le programme, l’assistant de préparation, l’installateur et le désinstallateur. Contrôler la chaîne et l’éditeur affiché sur Windows 11 vierge. Prévoir le renouvellement avant expiration. Une installation signée exige Authenticode pour les mises à jour suivantes.
- [ ] Tester une vraie mise à jour depuis GitHub, avec et sans cache, pendant puis après une lecture. Vérifier la restauration après échec, la conservation de la base, le démarrage sans session ouverte, l’icône de notification, le NAS et l’accélération matérielle.
- [ ] Vérifier que la mise à jour Windows ignore les préversions et conserve le réglage d’installation automatique.

## 5. Linux et dépôts de mises à jour

**Disponible sur `main`.** Les [paquets x86‑64](../linux/README.md) permettent l’installation locale par APT et DNF. Les releases GitHub seules ne fournissent pas de dépôt de mises à jour.

- [ ] Choisir l’hébergement HTTPS, les distributions maintenues et la durée de conservation des paquets. Séparer stable et préversions. Réserver les URL avant de diffuser la configuration des dépôts.
- [ ] Générer les clés OpenPGP, protéger la clé de signature et publier les empreintes. Prévoir la rotation avec chevauchement des clés et tester la révocation.
- [ ] **APT** — Générer les index `Packages` et `Release`, signer `InRelease` et fournir un fichier `.sources` avec `Signed-By` limité au dépôt Ferelix. [Guide Debian](https://wiki.debian.org/DebianRepository/UseThirdParty).
- [ ] **DNF** — Signer les RPM, générer les métadonnées avec `createrepo_c`, signer `repomd.xml` et publier un fichier `.repo` avec vérification des paquets et des métadonnées. [Référence DNF](https://dnf5.readthedocs.io/en/latest/dnf5.conf.5.html).
- [ ] Automatiser la publication après validation des paquets. Déposer les nouvelles versions avant de basculer les index. Garder les anciennes versions nécessaires aux installations en cours.
- [ ] Sur Debian, Ubuntu et Fedora vierges, vérifier la découverte d’une nouvelle version, le refus d’un paquet altéré, le maintien d’une lecture active et la nouvelle tentative après lecture. Tester aussi les mises à jour sans intervention et documenter la procédure si une transaction est reportée.

## 6. Site, conformité et assistance

- [x] 19 décembre 2026 · Avant `0.1.0-alpha.1` · [Site publié](https://nicolasferec.github.io/ferelix-server/). Le [script de téléchargement](https://nicolasferec.github.io/ferelix-server/site.js) exclut les brouillons et les préversions.
- [ ] Après l’alpha, vérifier que les boutons APK, EXE, DEB et RPM restent masqués en l’absence de stable. À la première stable, vérifier la version, l’architecture et la taille. Tester aussi une panne de l’API GitHub.
- [ ] Vérifier tous les liens d’installation depuis une session anonyme. Corriger les exemples Docker et Unraid qui utilisent encore `latest` alors que ce tag n’existe pas au 19 décembre 2026. Masquer ces instructions jusqu’à la première stable. Ajouter les liens Play Store et Community Apps après acceptation.
- [ ] Vérifier les mentions AGPL/GPL, l’accès aux sources correspondant aux binaires, les licences des dépendances et de FFmpeg, les droits sur les visuels de démonstration, la [politique de marque](../TRADEMARKS.md) et les [attributions TMDB](https://developer.themoviedb.org/docs/faq). Réévaluer les conditions avant toute exploitation commerciale.
- [ ] Publier un canal privé de signalement des vulnérabilités, un modèle de rapport de bug et une procédure de collecte de journaux qui masque jetons, identifiants et chemins personnels.
- [ ] Documenter sauvegarde, restauration, désinstallation et [accès distant HTTPS](remote-access.md). Faire tester le parcours complet par une personne extérieure au projet.

## 7. Le jour de la publication

- [ ] Consigner le produit, le tag, le commit, les plateformes, les résultats des tests et la personne chargée du suivi. Préparer les notes de version, les incompatibilités et les instructions de récupération.
- [ ] Publier d’abord le serveur compatible, puis les clients concernés via [Publish release](releases.md#publishing). Contrôler les fichiers, signatures, sommes et tags depuis un autre poste.
- [ ] Installer depuis les liens publics et mettre à niveau une installation précédente. Vérifier connexion, scan, lecture locale et à distance, sous-titres et reprise.
- [ ] Surveiller les signalements après diffusion. En cas de régression critique, interrompre le déploiement, retirer le lien défectueux et publier une version corrective supérieure. Vérifier la compatibilité de la base avant toute restauration.
