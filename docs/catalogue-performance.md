# Import et actualisation des grandes bibliothèques

## Réglages

- Le premier import identifie toujours les médias. La fréquence choisie dans chaque bibliothèque concerne les actualisations planifiées ultérieures. Le mode automatique distingue les séries en diffusion, les séries terminées, les films récents et les autres titres. Une fréquence fixe de 1, 7, 30 ou 90 jours remplace cette stratégie. Le mode sur demande conserve les actions manuelles et les reprises des tâches déjà lancées.
- À chaque analyse terminée, Ferelix retente l’association des films et séries encore sans correspondance qui ont un fichier disponible. Cette identification est indépendante du calendrier d’actualisation, y compris en mode sur demande. Les dissociations volontaires, les fiches verrouillées et les tâches déjà en cours sont préservées.
- Quatre traitements réseau peuvent avancer ensemble dans un seul processus API. Une actualisation manuelle passe en tête des tâches disponibles, consulte directement TMDB et renouvelle le cache JSON. Les épisodes et saisons partagent le créneau de leur série. Les écritures de fusion sont sérialisées. Les téléchargements différés d’illustrations conservent leur file séparée.
- Une saison numérotée bénéficie d’un cache de 30 jours lorsqu’une saison ultérieure a commencé depuis plus de 30 jours. Une modification du résumé de saison publié par TMDB, notamment du nombre d’épisodes, invalide ce cache. Une correction de traduction isolée peut donc attendre la prochaine expiration ou une actualisation manuelle.
- Ferelix demande à TMDB des images d’épisodes de 780 px de large et les enregistre en WebP de 480 × 270 pour les vignettes de la fiche série.

## Stockage

Le panneau des paramètres mesure les WebP dans les répertoires gérés par Ferelix. Les vidéos, les fichiers NFO, les anciens JPEG et la base SQLite sont exclus du total. La maintenance quotidienne conserve la dernière tâche de chaque élément et élimine les anciennes tâches terminées. Les réponses expirées de TMDB et les entrées d’illustrations expirées sont nettoyées.

L’inventaire enregistre les chemins référencés par le catalogue ou par le cache d’images. La première observation sans référence démarre un délai égal au délai de grâce configuré, avec un minimum de sept jours. Toute nouvelle référence annule la suppression. Le nettoyage ignore les liens symboliques, les bibliothèques de médias et les fichiers inconnus de l’inventaire. Les fichiers déjà orphelins avant le premier inventaire peuvent donc rester sur disque. Le retour arrière de la migration supprime les préférences et l’inventaire, sans supprimer les fichiers.

## Accueil et recommandations

Le serveur conserve en mémoire pendant 30 minutes le classement de 512 lignes au maximum. Seuls les identifiants des titres sont conservés. Une modification du catalogue par le serveur invalide le classement. Les lignes aléatoires, les filtres personnels et les tris dépendant de la version lue sont recalculés. La progression, les états de visionnage et la disponibilité des titres sont relus à chaque requête.

Le Web réutilise en mémoire les dernières recommandations non aléatoires de la session lors du retour à l’accueil. Android lit en parallèle son aperçu local, limité à la session et à la langue courantes. Les deux clients actualisent les données à chaque visite. Un aperçu peut donc brièvement montrer l’état de la visite précédente.

## Navigation dans les bibliothèques

Le même délai de 30 minutes s’applique aux classements de 256 pages et à 128 index alphabétiques, dans deux caches distincts. Les critères avancés, le filtre de visionnage et les lignes qui nécessitent une vérification d’accès sont exclus de ces caches. Le texte des recherches ne figure pas dans les clés.

Pour les séries, saisons et collections, le serveur conserve séparément jusqu’à 128 groupes d’identifiants de membres, avec une limite de 64 Kio par groupe. Les entrées absentes déjà diffusées comptent dans le total. La clé inclut la date UTC pour tenir compte des nouvelles diffusions. Le serveur recalcule la part visionnée à partir des données du compte à chaque appel.

Sur le Web, la page partage la liste des bibliothèques avec le menu et demande les recommandations en parallèle. Au retour d’une fiche, le chargement commence par le bloc de la grille qui contient le titre sélectionné. Sur Android, la session garde en mémoire un aperçu de la dernière bibliothèque consultée, limité à 300 cartes et 30 minutes. Une modification de la langue ou de la révision du catalogue empêche sa réutilisation, tout comme un changement de tirage pour une ligne aléatoire.

## SQLite et requêtes lentes

Au démarrage, avant les tâches de fond, Ferelix active le [mode WAL](https://sqlite.org/wal.html) sur la base SQLite locale. Un lecteur peut ainsi garder son instantané pendant qu’une écriture se termine. SQLite continue à sérialiser les écritures. Le mode persiste après redémarrage. L’image Docker embarque SQLite 3.55.0. Hors Docker, utiliser SQLite 3.51.3 ou ultérieur. Ferelix laisse le journal inchangé sur les versions antérieures, sauf les versions corrigées 3.44.6 et 3.50.7.

Conserver le répertoire de la base sur un disque local accessible en écriture. En Docker, monter tout le répertoire `/config`. SQLite gère les fichiers `-wal` et `-shm` à côté de la base. Pour une sauvegarde à chaud, utiliser la commande SQLite `.backup`. Pour une copie du répertoire, arrêter Ferelix au préalable.

La variable `FERELIX_SLOW_SQL_MS` fixe le seuil des avertissements `Slow SQL` (500 ms par défaut, 0 pour désactiver). Le journal indique la durée d’exécution au niveau du curseur, le type d’instruction, les tables reconnues, une empreinte et le résultat. Les deux recherches de filmographie sont identifiées par `person.credits` et `person.matches`. Ces avertissements excluent le texte SQL et les valeurs des paramètres. Les attentes de connexion et la validation finale de transaction sont hors de cette mesure.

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

## Préparation de la lecture

Après 1,5 seconde sur une fiche, les clients Web et Android proposent au serveur de préparer la cible du bouton Lecture. Ils font de même dans la minute précédant le générique ou la fin de l’épisode. Le réglage de lecture de l’administration permet de désactiver la préparation, de limiter la préparation à la prélecture du fichier ou de conserver le transcodage anticipé activé par défaut.

La prélecture lit 512 Kio en tête puis jusqu’à 4 Mio autour de la reprise estimée dans le cache du système. La position reste approximative à débit variable. Cette lecture peut réveiller un disque. Aucun octet vidéo n’est envoyé au client avant la lecture.

Avec le transcodage anticipé, le serveur peut préparer un seul flux HLS à la fois, sans créer de session de visionnage. En présence d’un encodeur occupé, seule la prélecture est tentée. FFmpeg vise dix secondes d’avance, avec une marge liée aux segments et à la fréquence des rapports de progression. La préparation expire après 90 secondes ou six secondes après avoir quitté la fiche, le temps de transmettre le travail au lecteur. Le rattachement exige le même compte, la même session d’appareil, le même fichier et les mêmes paramètres d’encodage. Une demande incompatible reprend le démarrage classique.
