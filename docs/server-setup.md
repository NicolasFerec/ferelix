# Première configuration

La création du premier compte administrateur ouvre un assistant facultatif. Pour le retrouver, ouvrez **Paramètres généraux → Stockage du serveur → Relancer l’assistant**. Les trois étapes restent accessibles sans réinitialiser la configuration.

1. Consultez les GPU et les codecs détectés par Ferelix. L’assistant ne change pas la stratégie de transcodage. Le diagnostic du stockage démarre en parallèle.
2. Choisissez Films ou Séries TV, puis sélectionnez les dossiers accessibles au serveur. Dans Docker, indiquez les chemins internes des volumes montés. Chaque enregistrement démarre l’analyse de la bibliothèque. Vous pouvez ajouter plusieurs bibliothèques ou continuer sans en créer.
3. Pour un usage local, laissez **Non, uniquement chez moi** sélectionné. Choisissez **Oui, aussi à distance** pour afficher les modes de connexion. Si un proxy sert déjà Ferelix, choisissez Reverse proxy externe. Consultez le [guide de l’accès distant](remote-access.md) pour le HTTPS automatique sur IPv4 publique ou domaine personnalisé. Le bouton **Terminer** enregistre vos modifications. L’écran de confirmation permet de copier l’adresse du serveur avant de rejoindre l’accueil. En mode IPv4 automatique, l’assistant demande d’abord l’adresse au routeur via UPnP ou NAT-PMP, sans ouvrir de port ni contacter de service externe. Vous pouvez copier cette adresse provisoire avant de terminer. Ferelix la redétecte après enregistrement. Si la lecture seule échoue, notamment avec un routeur exclusivement PCP, l’adresse peut apparaître seulement à ce moment-là. Vérifiez séparément la connexion depuis un autre réseau. En cas d’erreur, vous restez sur cette étape avec vos choix.

Quitter l’assistant conserve les bibliothèques et les réglages déjà enregistrés.

## Installation Windows

Créez le premier administrateur sur le PC serveur via **Ouvrir** dans la zone de notification. Le service utilise le compte `NT SERVICE\Ferelix`. Donnez-lui accès aux dossiers locaux. Pour un NAS, saisissez un chemin UNC comme `\\nas\video\Films` dans le sélecteur de dossiers depuis ce PC. Testez et enregistrez les identifiants si nécessaire. Les lecteurs réseau de votre session Windows ne sont pas ceux du service.

Le diagnostic distingue le dossier du programme et les données de travail sous `%ProgramData%\Ferelix`. Dans les paramètres généraux, vous pouvez aussi choisir le canal de mise à jour du service et désactiver les mises à jour automatiques.

## Interpréter le diagnostic

Le serveur regroupe les chemins d’installation, de la base SQLite locale, des métadonnées, des vignettes et du transcodage par volume vu par le processus. Un dossier encore absent utilise le répertoire parent existant le plus proche. La barre représente l’espace occupé, le texte indique l’espace libre. Dans Docker, le volume d’installation peut correspondre à la couche du conteneur. Vérifiez aussi les emplacements des montages sur l’hôte. Ne cumulez pas les espaces libres de volumes susceptibles de partager le même pool.

Linux utilise l’indicateur de rotation du périphérique bloc. Windows interroge la [pénalité de recherche du périphérique](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ntddstor/ns-ntddstor-_device_seek_penalty_descriptor). Un support non rotatif suggère un SSD. Les machines virtuelles, les volumes réseau et certains contrôleurs peuvent masquer le support physique.

L’assistant et les paramètres généraux actualisent les capacités à chaque ouverture et réutilisent les mesures récentes pendant 15 minutes. Sur chaque volume accessible avec au moins 64 Mio libres, Ferelix crée un fichier temporaire, réalise au plus 32 écritures synchronisées de 4 Kio à des positions dispersées puis supprime le fichier. Le test cesse de lancer de nouvelles opérations après 0,5 seconde. Une écriture déjà en cours peut durer davantage.

Un disque signalé comme mécanique ou une mesure inférieure à 100 IOPS déclenche un conseil. Ce seuil est indicatif et dépend de la charge, du système de fichiers et des caches. Vérifiez à nouveau au repos avant d’envisager un déplacement. Un SSD est surtout utile pour la base, les métadonnées et les caches. Les vidéos peuvent rester sur un disque dur. Ferelix ne déplace aucun fichier.
