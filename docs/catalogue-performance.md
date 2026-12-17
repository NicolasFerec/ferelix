# Import et actualisation des grandes bibliothèques

## Réglages

- Le premier import identifie toujours les médias. La fréquence choisie dans chaque bibliothèque concerne les actualisations planifiées ultérieures. Le mode automatique distingue les séries en diffusion, les séries terminées, les films récents et les autres titres. Une fréquence fixe de 1, 7, 30 ou 90 jours remplace cette stratégie. Le mode sur demande conserve les actions manuelles et les reprises des tâches déjà lancées.
- À chaque analyse terminée, Ferelix retente l’association des films et séries encore sans correspondance qui ont un fichier disponible. Cette identification est indépendante du calendrier d’actualisation, y compris en mode sur demande. Les dissociations volontaires, les fiches verrouillées et les tâches déjà en cours sont préservées.
- Quatre traitements réseau peuvent avancer ensemble dans un seul processus API. Une actualisation manuelle passe en tête des tâches disponibles, consulte directement TMDB et renouvelle le cache JSON. Les épisodes et saisons partagent le créneau de leur série. Les écritures de fusion sont sérialisées. Les téléchargements différés d’illustrations conservent leur file séparée.
- Une saison numérotée bénéficie d’un cache de 30 jours lorsqu’une saison ultérieure a commencé depuis plus de 30 jours. Une modification du résumé de saison publié par TMDB, notamment du nombre d’épisodes, invalide ce cache. Une correction de traduction isolée peut donc attendre la prochaine expiration ou une actualisation manuelle.
- Ferelix demande à TMDB des images d’épisodes de 780 px de large et les enregistre en WebP de 480 × 270 pour les vignettes de la fiche série.

## Stockage

Le panneau des paramètres mesure les WebP dans les répertoires gérés par Ferelix. Les vidéos, les fichiers NFO, les anciens JPEG et la base SQLite sont exclus du total. La maintenance quotidienne conserve la dernière tâche de chaque élément et élimine les anciennes tâches terminées. Les réponses expirées de TMDB, les entrées d’illustrations et les correspondances AniBridge sont nettoyées. Les données de repli AniDB sont conservées.

L’inventaire enregistre les chemins référencés par le catalogue ou par le cache d’images. La première observation sans référence démarre un délai égal au délai de grâce configuré, avec un minimum de sept jours. Toute nouvelle référence annule la suppression. Le nettoyage ignore les liens symboliques, les bibliothèques de médias et les fichiers inconnus de l’inventaire. Les fichiers déjà orphelins avant le premier inventaire peuvent donc rester sur disque. Le retour arrière de la migration supprime les préférences et l’inventaire, sans supprimer les fichiers.

## Mesures SQLite du 16 décembre 2026

Comparaison avec le commit `7707f17`. Les compteurs SQLAlchemy mesurent les instructions exécutées sur une base temporaire. Ils ne mesurent ni le débit des disques d’un NAS ni les temps de réponse des fournisseurs.

| Scénario | Avant | Après |
|---|---:|---:|
| Découverte de 1 000 épisodes, lectures SQL | 5 030 | 160 |
| Même découverte, mises à jour | 1 010 | 10 |
| Actualisation identique de 100 épisodes, lectures SQL | 220 | 20 |
| Même actualisation, mises à jour | 108 | 3 |
| Même actualisation, tâches d’illustration | 100 | 0 |

La découverte part de 1 000 fichiers déjà analysés, répartis en dix séries de dix saisons de dix épisodes, par lots de 100. L’autre scénario applique deux fois la même proposition de cinq saisons de vingt épisodes après avoir vidé la file d’images. Les appels distants et les images sont simulés. Les tests de non-régression figurent dans `server/tests/unit/test_catalogue_efficiency.py`.

## Évaluation du flux de changements TMDB

Un relevé des premières pages de [movie/changes](https://developer.themoviedb.org/reference/changes-movie-list) et [tv/changes](https://developer.themoviedb.org/reference/changes-tv-list) sur la fenêtre par défaut a annoncé 10 043 films et 3 665 séries, soit 101 et 37 pages. Ce volume varie chaque jour. Une lecture complète aurait donc demandé 138 appels avant les actualisations individuelles. À titre de comparaison, 2 700 films anciens répartis uniformément sur 90 jours représentent 30 fiches par jour hors recherches et collections.

Le [suivi des changements](https://developer.themoviedb.org/docs/tracking-content-changes) couvre au plus 14 jours par requête. Seules certaines modifications d’épisodes remontent [au niveau de la série](https://developer.themoviedb.org/reference/tv-series-changes). Une synchronisation fondée uniquement sur ces listes manquerait des corrections. Ferelix conserve le calendrier local et le cache par saison. Réévaluer un mode hybride si les appels évités dépassent durablement le coût des pages mondiales, en prévoyant un rattrapage après interruption.
