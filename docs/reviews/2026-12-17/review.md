# Ferelix · catalogue, lecture et navigation du 17 décembre 2026

## Catalogue de 100 000 fichiers

Au départ, sur `c6d9aaa`, l’appel à « À suivre » échouait avec `too many SQL variables`. Il envoyait 91 001 paramètres à SQLite pour retrouver les épisodes vus. Comme l’accueil attend cette requête avec les autres rangées dans `Promise.all`, cet échec pouvait rendre tout l’accueil indisponible.

Les états de visionnage sont maintenant joints aux épisodes. Le serveur lit les séries par lots, écarte les historiques expirés sans successeur récent possible et ne résout les fichiers qu’après classement. Il ne coupe le classement anticipativement que si les dates d’activité et de première disponibilité garantissent qu’aucun titre restant ne peut passer devant. Les égalités et les fichiers manquants conservent leur traitement complet. La reprise tient compte des fichiers partagés et des bornes de chaque épisode avant de retenir la page.

Le plan SQLite utilisait l’index sur `trailer_for` pour parcourir les fichiers ordinaires avant de rechercher chaque titre. La migration `playback_indexes` limite cet index aux bandes-annonces sous SQLite et indexe les clés de fichier dans les trois tables de pistes. Après correction du dépassement de paramètres, le parcours « À suivre » prenait encore 1 306 ms en médiane avant le changement d’index. Sans expiration, le traitement de tout l’historique prenait 1 850 ms avant l’arrêt anticipé.

| Parcours HTTP local | Médiane après corrections |
|---|---:|
| À suivre, 50 titres, rétention de 90 jours | 266 ms |
| À suivre, 50 titres, historique illimité | 276 ms |
| Reprise, 50 titres | 53 ms |
| Films, 50 titres triés par titre | 79 ms |
| Comptage alphabétique des films | 50 ms |
| Actualisation de la session de lecture | 4,4 ms |

Depuis le dossier `server`, les commandes suivantes créent une base temporaire indépendante par exécution.

```bash
uv run python -m scripts.benchmark_viewing --series 1000 --episodes 90 --movies 10000 --iterations 5 --output /tmp/viewing-90-days.json
uv run python -m scripts.benchmark_viewing --series 1000 --episodes 90 --movies 10000 --iterations 3 --retention 0 --output /tmp/viewing-unlimited.json
```

[Mesures sur 90 jours](viewing-90-days.json) et [historique illimité](viewing-unlimited.json). Un échauffement précède les mesures. Les appels ASGI incluent l’authentification et la sérialisation. Les données synthétiques ont des titres répétitifs et les films commencent tous par la même lettre. Le petit nombre de répétitions limite l’interprétation du p95. Un import récent massif peut empêcher l’arrêt anticipé. Les accès NAS, les scans simultanés et les lectures concurrentes restent à mesurer.

## Lecture

Le choix suit les critères de [compatibilité de Jellyfin](https://jellyfin.org/docs/general/clients/codec-support/). Une combinaison vidéo et audio doit appartenir au même profil. Le client Web transmet séparément les profils HLS. Les anciens clients peuvent omettre ce champ. Le serveur conserve alors les profils de lecture directe comme référence. Une liste HLS explicitement vide désactive le repli HLS.

- La sonde HEVC vérifie le tag hvc1 réellement produit et la fluidité annoncée par le décodeur. Une erreur de décodage peut déclencher une nouvelle négociation sans copie vidéo. Le serveur conserve les limites de sortie.
- La lecture directe libère la connexion SQL avant les accès au disque. Les boucles d’attente HLS la libèrent entre deux vérifications. Le client charge HLS.js pendant le démarrage du travail FFmpeg. Le module du lecteur passe de 622 à 43 ko minifiés, avec 579 ko séparés pour HLS.js.
- La sélection automatique cherche un périphérique capable d’encoder le codec demandé. Sur la Radeon 760M, le pilote Mesa de Fedora 45 expose uniquement AV1 parmi les trois codecs testés. La première mesure de décodage H.264 et HEVC était un faux positif. FFmpeg terminait avec succès en décodant sur CPU. La sonde exige maintenant une image matérielle via `hwdownload`.
- Six essais locaux avec FFmpeg sur des extraits synthétiques de trois secondes en MKV H.264 ou HEVC avec audio AAC ont produit des listes HLS fMP4 décodables. Le remux et la conversion audio préservent la vidéo de 640 pixels de large. Le transcodage à 320 pixels produit du H.264 avec le tag avc1 dans les deux cas.
- Les pochettes intégrées sont exclues lors de l’analyse. Les métadonnées déjà enregistrées ne sont corrigées qu’à la prochaine extraction.

Un second essai a conservé le même FFmpeg 9.0.3 et changé uniquement le pilote chargé via `LIBVA_DRIVERS_PATH`. Avec `mesa-va-drivers-freeworld-26.3.2-1.fc45.x86_64` extrait dans un dossier temporaire, Ferelix a retrouvé les trois encodeurs et décodeurs. Les deux encodages VA-API H.264 et HEVC ont produit 60 images en 1080p chacun. Les commandes HLS de Ferelix ont également converti la source HEVC en 720p dans les deux codecs. Aucun paquet système n’a été modifié.

La sonde donne une estimation de capacité. Les essais locaux ne couvrent pas les débits soutenus en 4K HDR, les écrans Dolby Vision, Safari sur matériel Apple, NVENC ni QSV. Aucun comparatif de débit à matériel identique avec Jellyfin n’a été réalisé.

## Navigation Web

La bibliothèque conserve les affiches pendant les changements rapides vers les collections. Les anciennes cartes restent inactives pendant la requête. À partir de 120 ms, un squelette reprend les dimensions des affiches. Ce seuil est un choix de conception local. Les premiers chargements sans données affichent immédiatement un squelette. Les consultations sans filtre lancent le comptage et la première page en parallèle. Les filtres conservent le comptage préalable pour éviter une requête sur un résultat vide.

La vérification Chromium sur le build de production utilise des réponses simulées retardées de 850 ms, à 390 et 1 250 pixels de large. La grille affiche successivement les anciennes cartes, le squelette et les nouvelles collections. Les tests Vue couvrent aussi les réponses obsolètes, le retour depuis une fiche et le changement de taille de la grille. Les recommandations de [Carbon sur le chargement](https://www.carbondesignsystem.com/building-blocks/core/patterns/loading) et de [web.dev sur la stabilité visuelle](https://web.dev/articles/optimize-cls) ont guidé le choix des emplacements réservés. Aucun score CLS global n’a été mesuré.
