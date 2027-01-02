"""Localize API messages at the HTTP boundary, keeping internal errors stable."""

import locale
import re
from http import HTTPStatus

from starlette.requests import Request

FRENCH = {
    "A shared multi-episode file cannot be reassigned as a single episode": "Un fichier partagé entre plusieurs épisodes ne peut pas être réaffecté à un seul épisode",
    "Active library not found": "Bibliothèque active introuvable",
    "Admin privileges required": "Droits d'administration requis",
    "Already reported": "Problème déjà signalé",
    "Artwork exceeds 12 MB": "L'image dépasse 12 Mo",
    "Artwork file is unavailable": "Fichier image indisponible",
    "Artwork not found": "Image introuvable",
    "At least one active admin is required": "Au moins un compte administrateur actif est nécessaire",
    "Authorization cancelled": "Autorisation annulée",
    "Cannot deactivate your own account": "Impossible de désactiver votre propre compte",
    "Cannot delete special recommendation rows": "Impossible de supprimer les lignes de recommandations spéciales",
    "Cannot delete your own account": "Impossible de supprimer votre propre compte",
    "Cannot modify filter criteria for special recommendation rows": "Impossible de modifier les filtres des lignes de recommandations spéciales",
    "Cannot remove your own admin role": "Impossible de retirer vos propres droits d'administration",
    "Choose a different password": "Choisissez un autre mot de passe",
    "Cleanup grace period must be at least 1 day": "Le délai avant nettoyage doit être d'au moins un jour",
    "Cleanup schedule hour must be between 0 and 23": "L'heure du nettoyage doit être comprise entre 0 et 23",
    "Cleanup schedule minute must be between 0 and 59": "Les minutes du nettoyage doivent être comprises entre 0 et 59",
    "Completed job has no readable playlist": "La tâche terminée ne contient aucune liste de lecture lisible",
    "Configure the metadata language on the library": "Réglez la langue des métadonnées dans la bibliothèque",
    "Could not stop the previous playback timeline": "Impossible d'arrêter la lecture précédente",
    "Could not validate credentials": "Impossible de vérifier les identifiants",
    "Credentials changed; sign in again before retrying": "Les identifiants ont changé. Reconnectez-vous avant de réessayer",
    "Current password is incorrect": "Mot de passe actuel incorrect",
    "Current password is required": "Mot de passe actuel requis",
    "Different device": "Appareil différent",
    "Different track": "Piste différente",
    "Duplicate title": "Titre en double",
    "Episode not found": "Épisode introuvable",
    "Expected HTTPS origin": "Une origine HTTPS est requise",
    "Expected an editable series": "Sélectionnez une série modifiable",
    "Failed to extract subtitle": "Impossible d'extraire les sous-titres",
    "File does not belong to this playable item": "Ce fichier n'appartient pas au média sélectionné",
    "Hardware transcoding device cannot be empty": "Le périphérique de transcodage matériel est obligatoire",
    "Heartbeat belongs to a superseded playback intent": "Le signal d'activité concerne une demande de lecture remplacée",
    "Heartbeat belongs to a superseded playback timeline": "Le signal d'activité concerne une position de lecture remplacée",
    "Inactive user": "Utilisateur inactif",
    "Inactive user account": "Compte utilisateur inactif",
    "Incomplete authorization": "Autorisation incomplète",
    "Incorrect username or password": "Identifiant ou mot de passe incorrect",
    "Invalid manager address, roots or key": "Adresse, dossiers racines ou clé du gestionnaire invalides",
    "Invalid metadata patch": "Modifications des métadonnées invalides",
    "Invalid or overlapping library folders": "Dossiers de bibliothèque invalides ou imbriqués",
    "Invalid playback media credential": "Autorisation de lecture du média invalide",
    "Invalid profile image": "Image de profil invalide",
    "Invalid range": "Plage invalide",
    "Invalid reason": "Motif invalide",
    "Invalid refresh token": "Jeton de renouvellement invalide",
    "Invalid token payload": "Contenu du jeton invalide",
    "Job output path not set": "Chemin de sortie de la tâche non défini",
    "Library ID in body must match path parameter": "L'identifiant de bibliothèque doit correspondre à celui de l'adresse",
    "Library is disabled": "Bibliothèque désactivée",
    "Library not found": "Bibliothèque introuvable",
    "Library path already exists": "Ce chemin de bibliothèque existe déjà",
    "Library scan interval must be at least 1 minute": "L'intervalle entre deux analyses doit être d'au moins une minute",
    "Media does not belong to this playback session": "Ce média n'appartient pas à cette session de lecture",
    "Media file changed during analysis. Retry playback.": "Le fichier a changé pendant l'analyse. Relancez la lecture.",
    "Media file not found": "Fichier multimédia introuvable",
    "Media file not found in an enabled library": "Fichier multimédia introuvable dans les bibliothèques actives",
    "Media file not found on disk": "Fichier multimédia introuvable sur le disque",
    "Media item not found": "Média introuvable",
    "Media view not found": "Vue du média introuvable",
    "Metadata changed; reload before saving": "Les métadonnées ont changé. Rechargez la page avant d'enregistrer",
    "Metadata changed; reload both episodes": "Les métadonnées ont changé. Rechargez les deux épisodes",
    "Metadata item not found": "Élément de métadonnées introuvable",
    "Native installation required": "Installation native requise",
    "Service startup policy unavailable": "Réglage du démarrage du service indisponible",
    "Native Windows installation required": "Installation native sous Windows requise",
    "No compatible playback method is enabled": "Aucune méthode de lecture compatible n'est activée",
    "No eligible files or detection disabled": "Aucun fichier admissible ou détection désactivée",
    "Not found": "Ressource introuvable",
    "Only unidentified episode placeholders can be associated": "Seuls les épisodes non identifiés peuvent être associés",
    "Password change required": "Changement de mot de passe requis",
    "Password required": "Mot de passe requis",
    "Person unavailable": "Personne indisponible",
    "Playback credentials have been revoked": "Les autorisations de lecture ont été révoquées",
    "Playback ended but its encoder could not be stopped yet": "Lecture terminée, mais l'encodeur n'a pas encore pu être arrêté",
    "Playback intent changed during heartbeat": "La demande de lecture a changé pendant le signal d'activité",
    "Playback intent was superseded or session ended": "La demande de lecture a été remplacée ou la session est terminée",
    "Playback session ended during startup": "La session de lecture s'est terminée au démarrage",
    "Playback session has ended": "Session de lecture terminée",
    "Playback session has ended or expired": "Session de lecture terminée ou expirée",
    "Playback session not found": "Session de lecture introuvable",
    "Preparation expired": "La préparation de la lecture a expiré",
    "Preparation changed": "La préparation de la lecture a changé",
    "Prepared stream unavailable": "Le flux préparé est indisponible",
    "Invalid prepared source": "Source de lecture préparée non valide",
    "Playback was stopped by an administrator": "Lecture arrêtée par un administrateur",
    "PlaybackSessionId is required": "Identifiant de session de lecture requis",
    "Playlist not ready yet": "Liste de lecture en préparation",
    "Playlist path not set": "Chemin de la liste de lecture non défini",
    "Portrait not found": "Portrait introuvable",
    "Portrait unavailable": "Portrait indisponible",
    "Preferences changed": "Les préférences ont changé",
    "Preview revision_token is required": "Jeton de révision de l'aperçu requis",
    "Profile image is too large": "Image de profil trop volumineuse",
    "Profile image not found": "Image de profil introuvable",
    "Recommendation row does not belong to this library": "Cette ligne de recommandations n'appartient pas à cette bibliothèque",
    "Recommendation row not found": "Ligne de recommandations introuvable",
    "Refresh token already used": "Jeton de renouvellement déjà utilisé",
    "Refresh token not found or expired": "Jeton de renouvellement introuvable ou expiré",
    "Relevance sorting uses skip pagination": "Le tri par pertinence utilise la pagination par décalage",
    "Reload the library before reordering rows": "Rechargez la bibliothèque avant de réorganiser les lignes",
    "Reload the library list before reordering": "Rechargez la liste des bibliothèques avant de les réorganiser",
    "Request no longer available": "Demande indisponible",
    "Reserved device identifier": "Identifiant d'appareil réservé",
    "Row not found": "Ligne introuvable",
    "Row order requires a row": "Au moins une ligne est nécessaire pour définir l'ordre",
    "Save the association before selecting artwork": "Enregistrez l'association avant de choisir une image",
    "Scheduler not available": "Planificateur indisponible",
    "Search query must not be blank": "La recherche ne peut pas être vide",
    "Season not found": "Saison introuvable",
    "Select a movie or episode and edition": "Sélectionnez un film ou un épisode, puis une édition",
    "Select a season in the same library": "Sélectionnez une saison de la même bibliothèque",
    "Select an identified episode in the same library": "Sélectionnez un épisode identifié dans la même bibliothèque",
    "Select another catalogue episode": "Sélectionnez un autre épisode du catalogue",
    "Session belongs to another media file": "Cette session concerne un autre fichier multimédia",
    "Session revoked": "Session révoquée",
    "Session revoked but encoder cleanup pending": "Session révoquée, arrêt de l'encodeur en attente",
    "Server setup incomplete": "La configuration du serveur est incomplète. Réessayez plus tard.",
    "Setup already complete. Use the admin dashboard to create additional users.": "Configuration déjà terminée. Ajoutez les autres utilisateurs depuis le tableau de bord d'administration.",
    "Sign in again": "Reconnectez-vous",
    "Subtitle track not found": "Piste de sous-titres introuvable",
    "TMDB unavailable": "TMDB indisponible",
    "TV credentials are restricted to playback": "Les identifiants TV permettent uniquement la lecture",
    "The episode catalogue changed": "Le catalogue des épisodes a changé",
    "The next item or its availability changed": "L'élément suivant ou sa disponibilité a changé",
    "The unidentified episode has no file to associate": "Aucun fichier à associer pour cet épisode non identifié",
    "This sort requires collections": "Ce tri nécessite des collections",
    "Thumbnail not available": "Miniature indisponible",
    "Too many pending requests": "Trop de demandes en attente",
    "Too many requests": "Trop de requêtes",
    "Trailer unavailable": "Bande-annonce indisponible",
    "Trailers cannot resume a catalogue item": "Une bande-annonce ne permet pas de reprendre un média du catalogue",
    "Transcoding job could not be stopped": "Impossible d'arrêter le transcodage",
    "Transcoding job has stopped": "Transcodage arrêté",
    "Transcoding job is stopping": "Arrêt du transcodage en cours",
    "Transcoding job not found": "Tâche de transcodage introuvable",
    "Transcoding job was cancelled": "Transcodage annulé",
    "Transcoding job was cancelled before startup": "Transcodage annulé avant le démarrage",
    "Transcoding job was cancelled during startup": "Transcodage annulé au démarrage",
    "Unable to connect to the requested share": "Impossible de se connecter au partage demandé",
    "Unknown analysis target": "Cible d'analyse inconnue",
    "Unknown or expired authorization": "Autorisation inconnue ou expirée",
    "Unknown or repeated season": "Saison inconnue ou en double",
    "Unknown person": "Personne inconnue",
    "Unknown playback": "Lecture inconnue",
    "Unknown title": "Titre inconnu",
    "Unknown track": "Piste inconnue",
    "Unlock the placeholder's edited metadata before associating it": "Déverrouillez les métadonnées modifiées de l'épisode avant de l'associer",
    "Unraid authorization unavailable": "Autorisation Unraid indisponible",
    "Unraid notification test or storage failed": "Échec du test ou de l'enregistrement des notifications Unraid",
    "Unsupported profile image type": "Format d'image de profil non pris en charge",
    "Use association to change provider identifiers": "Modifiez les identifiants des fournisseurs via l'association",
    "Use bulk preview to change a container's watch state": "Utilisez l'aperçu groupé pour modifier le statut de visionnage d'un groupe",
    "Use either skip or after_id": "Utilisez soit skip, soit after_id",
    "Use the server's local interface": "Utilisez l'interface locale du serveur",
    "User not found": "Utilisateur introuvable",
    "User not found or inactive": "Utilisateur introuvable ou inactif",
    "Username already in use": "Nom d'utilisateur déjà utilisé",
    "Watch state changed": "Le statut de visionnage a changé",
    "Watch state changed; preview again": "Le statut de visionnage a changé. Relancez l'aperçu",
    "Watch-state preview changed; preview again": "L'aperçu du statut de visionnage a changé. Relancez l'aperçu",
    "Bad Request": "Requête incorrecte",
    "Unauthorized": "Authentification requise",
    "Not authenticated": "Authentification requise",
    "Forbidden": "Accès refusé",
    "Not Found": "Ressource introuvable",
    "Method Not Allowed": "Méthode non autorisée",
    "Conflict": "Conflit avec l'état actuel de la ressource",
    "Too Many Requests": "Trop de requêtes",
    "Service Unavailable": "Service indisponible",
    "Internal Server Error": "Erreur interne du serveur",
    "Invalid release date": "Date de sortie invalide",
    "Title cannot be null": "Titre obligatoire",
    "Invalid artwork selection": "Sélection d'image invalide",
    "Invalid image path": "Chemin d'image invalide",
    "Invalid artwork": "Image invalide",
    "Unsupported artwork": "Image non prise en charge",
    "Artwork is too large": "Image trop volumineuse",
    "Artwork is outside metadata storage": "Image située hors du dossier des métadonnées",
    "Artwork role must be poster or backdrop": "Sélectionnez une affiche ou une image de fond",
    "Unsupported metadata provider": "Fournisseur de métadonnées non pris en charge",
    "Provider request failed": "Échec de la requête auprès du fournisseur",
    "Provider returned invalid JSON": "Réponse JSON du fournisseur invalide",
    "Provider response exceeds the supported size": "Réponse du fournisseur trop volumineuse",
    "Configure FERELIX_TMDB_TOKEN to retrieve TMDB metadata": "Configurez FERELIX_TMDB_TOKEN pour récupérer les métadonnées TMDB",
    "Metadata changed; reload before detaching": "Les métadonnées ont changé. Rechargez la page avant de dissocier le média",
    "Metadata language is configured on the library": "La langue des métadonnées se règle dans la bibliothèque",
    "Metadata item does not exist": "Élément de métadonnées introuvable",
    "Episode and season numbers must be nonnegative integers": "Les numéros de saison et d'épisode doivent être des entiers positifs ou nuls",
    "Provider identifiers must map names to strings": "Associez chaque nom de fournisseur à un identifiant textuel",
    "Associate the unidentified file with a catalogue episode before editing its numbering": "Associez le fichier non identifié à un épisode du catalogue avant de modifier sa numérotation",
    "Unknown metadata lock": "Verrou de métadonnées inconnu",
    "Unsupported identification provider": "Fournisseur d'identification non pris en charge",
    "Identify the containing series rather than an individual season or episode": "Identifiez la série à laquelle appartient cette saison ou cet épisode",
    "Only movies, series and collections can be detached": "Seuls les films, séries et collections peuvent être dissociés",
    "This item has no association": "Cet élément n'a aucune association",
    "Choose a new association before refreshing": "Choisissez une nouvelle association avant d'actualiser",
    "Refresh mode must be missing or unlocked": "Actualisez les champs manquants ou déverrouillés",
    "Associate the episode or season before refreshing its metadata": "Associez l'épisode ou la saison avant d'actualiser ses métadonnées",
    "Invalid item or restoration fields": "Élément ou champs à restaurer invalides",
    "Refresh the provider metadata before restoring these fields": "Actualisez les métadonnées du fournisseur avant de restaurer ces champs",
    "Search requires a movie, series or collection title of at most 200 characters": "Saisissez un titre de film, de série ou de collection de 200 caractères maximum",
    "Use association to lock provider identifiers": "Verrouillez les identifiants des fournisseurs via l'association",
    "Item changed while metadata was downloading": "Le média a changé pendant le téléchargement des métadonnées",
    "Containing series changed while metadata was downloading": "La série a changé pendant le téléchargement des métadonnées",
    "Item changed during metadata refresh": "Le média a changé pendant l'actualisation des métadonnées",
    "TMDB returned an invalid response": "Réponse TMDB invalide",
    "TMDB returned a different identity": "TMDB a renvoyé un autre identifiant",
    "TMDB returned a different series identity": "TMDB a renvoyé une autre série",
    "TMDB returned a different collection identity": "TMDB a renvoyé une autre collection",
    "TMDB did not return a complete collection": "Collection TMDB incomplète",
    "TMDB did not return a complete episode catalogue": "Catalogue d'épisodes TMDB incomplet",
    "TMDB returned ambiguous episode numbers": "Numérotation des épisodes TMDB ambiguë",
    "TMDB did not return a supported season catalogue": "Catalogue des saisons TMDB non pris en charge",
    "Unexpected TMDB identity": "Identifiant TMDB inattendu",
}

_DYNAMIC = {
    r"Job '(.+)' not found": r"Tâche « \1 » introuvable",
    r"Job '(.+)' is already running": r"La tâche « \1 » est déjà en cours",
    r"Job '(.+)' is not running .*": r"La tâche « \1 » n'est pas en cours",
    r"Failed to request cancellation for job '(.+)'": r"Impossible de demander l'annulation de la tâche « \1 »",
    r"Failed to trigger job: .*": "Impossible de lancer la tâche",
    r"Invalid filter criteria: .*": "Critères de filtrage invalides",
    r"Path does not exist: (.+)": r"Chemin introuvable : \1",
    r"Path is not a directory: (.+)": r"Ce chemin ne désigne pas un dossier : \1",
    r"Permission denied: (.+)": r"Accès refusé : \1",
    r"Error browsing directory: .*": "Impossible de parcourir le dossier",
    r"Segment (\d+) not ready": r"Segment \1 en préparation",
    r"HLS asset (.+) not ready": r"Ressource HLS \1 en préparation",
    r"Failed to start .*": "Impossible de démarrer la lecture",
    r"Failed to read playlist: .*": "Impossible de lire la liste de lecture",
    r"Failed to read subtitle: .*": "Impossible de lire les sous-titres",
    r"Subtitle codec '(.+)' cannot be extracted .*": r"Conversion de \1 en WebVTT impossible. Les sous-titres au format image doivent être incrustés dans la vidéo.",
    r"Audio stream index (\d+) does not exist": r"Piste audio \1 introuvable",
    r"Subtitle stream index (\d+) does not exist": r"Piste de sous-titres \1 introuvable",
    r"Video stream index (\d+) does not exist": r"Piste vidéo \1 introuvable",
    r"Requested (\w+) must be an integer between 2 and 8192": r"Le paramètre \1 doit être un entier compris entre 2 et 8192",
    r"Provider HTTP (\d+)": r"Erreur HTTP \1 du fournisseur",
}


def host_text(en: str, fr: str) -> str:
    """Operator tools have no HTTP request or signed-in user."""
    return fr if (locale.getlocale()[0] or "").lower().startswith("fr") else en


def language(request: Request) -> str:
    """Prefer the explicit client locale, respecting browser quality weights."""
    best, quality = "en", 0.0
    for part in request.headers.get("accept-language", "").lower().split(","):
        tag, _, weight = part.strip().partition(";")
        code = tag.strip().split("-")[0]
        if code not in ("fr", "en"):
            continue
        try:
            q = float(weight.strip().removeprefix("q=")) if weight else 1.0
        except ValueError:
            continue
        if quality < q <= 1:
            best, quality = code, q
    return best


def french_error(detail: str, status: int) -> str:
    if detail in FRENCH:
        return FRENCH[detail]
    for pattern, translation in _DYNAMIC.items():
        if match := re.fullmatch(pattern, detail):
            return match.expand(translation)
    # Third-party errors may contain technical data. Keep them out of the UI.
    if status in HTTPStatus:
        return FRENCH.get(HTTPStatus(status).phrase, "Échec de la requête")
    return "Échec de la requête"


def validation_message(item: dict) -> str:
    ctx = item.get("ctx") or {}
    match item["type"]:
        case "missing":
            return "Champ obligatoire"
        case "extra_forbidden":
            return "Champ non autorisé"
        case "finite_number":
            return "Nombre fini requis"
        case "int_parsing" | "int_type":
            return "Nombre entier requis"
        case "float_parsing" | "float_type":
            return "Nombre requis"
        case "string_type":
            return "Texte requis"
        case "bool_type" | "bool_parsing":
            return "Valeur booléenne requise"
        case "json_invalid":
            return "Données JSON invalides"
        case "string_too_short":
            return f"Longueur minimale du texte : {ctx['min_length']}"
        case "string_too_long":
            return f"Longueur maximale du texte : {ctx['max_length']}"
        case "greater_than_equal":
            return f"Valeur minimale : {ctx['ge']}"
        case "greater_than":
            return f"La valeur doit être supérieure à {ctx['gt']}"
        case "less_than_equal":
            return f"Valeur maximale : {ctx['le']}"
        case "less_than":
            return f"La valeur doit être inférieure à {ctx['lt']}"
        case _:
            return "Valeur invalide"
