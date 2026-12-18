# Accès à distance par reverse proxy HTTPS

L’installation reste locale par défaut. Ferelix ne demande aucun compte tiers et ne fournit ni domaine, ni certificat, ni relais. L’administrateur gère son DNS et son certificat. Les règles existantes du proxy et du pare-feu restent sous son contrôle, y compris après désactivation.

## Préparer le serveur

1. Créez un administrateur actif avec un mot de passe solide, puis appliquez les migrations avant de lancer un seul processus API.
2. Sur le même hôte, réservez au proxy un port **exclusivement HTTPS et dédié à Ferelix**. Refusez les autres noms d’hôte et le trafic en clair. Ne partagez pas ce port avec une console Unraid ou d’autres sites. La redirection NAT concerne tout le port et ne filtre pas le nom de domaine.
3. Configurez un certificat valide pour votre domaine avec la chaîne complète et une autorité de confiance pour le serveur et les clients. Acheminez le site entier, les WebSockets et les chemins API vers Ferelix. Ne mettez pas en cache les réponses de `/api/v1/remote/probe/`. Conservez le port HTTP du serveur sur le réseau privé.
4. Faites pointer l’enregistrement A du domaine vers votre IPv4 publique. Contrôlez séparément les éventuels enregistrements AAAA et le pare-feu IPv6. Ce mécanisme gère uniquement la NAT IPv4.
5. Dans **Paramètres généraux → Accès à distance**, activez l’accès, renseignez le domaine seul, le port HTTPS sur l’hôte et le port TCP public. Cochez la configuration du routeur pour autoriser les demandes de bail, puis enregistrez. Une configuration enregistrée est réessayée automatiquement, même après un premier échec ou un redémarrage. Désactivez-la avant de déplacer le serveur ou de réaffecter le port.
6. Autorisez le port HTTPS dans le pare-feu hôte si nécessaire. Ferelix ne modifie pas ce pare-feu. mDNS annonce le service local et ne crée aucune règle Internet.

### Installation Windows

L’option réseau privé de l’installateur autorise les clients du sous-réseau local sur un profil privé après la création du premier administrateur. Elle laisse la redirection Internet désactivée. Si vous activez ensuite l’accès distant, installez le proxy HTTPS sur ce PC et dirigez-le vers `http://127.0.0.1:8659` en adaptant le port à celui choisi à l’installation. Conservez le nom d’hôte public et transmettez l’adresse du client dans `X-Forwarded-For`. Seul le port HTTPS du proxy doit être ouvert à Internet. La saisie des identifiants NAS se fait directement sur le PC serveur.

### Exemple Docker / Unraid

Supposons un proxy publié sur `8443:443` et un serveur Ferelix écoutant en HTTP sur son réseau privé. Avec un hôte `192.168.1.20` et un port public 443, la règle attendue est **TCP 443 → 192.168.1.20:8443**. Entrez 8443 comme port HTTPS hôte. Le port 443 interne du conteneur proxy et le port HTTP de Ferelix ne sont pas les cibles du routeur.

- Windows natif et Linux utilisent la route IPv4 par défaut et l’adresse locale associée. La passerelle doit être directement joignable sur le même sous-réseau privé. Vérifiez la route en présence d’un VPN ou de plusieurs interfaces.
- Dans l’image Docker, la configuration automatique est bloquée par défaut. Uniquement avec Ferelix en réseau hôte Linux (`--network host`, mode Host sur Unraid), définissez `FERELIX_HOST_NETWORK=1` pour confirmer cette topologie. Vérifiez d’abord les autres ports exposés par ce mode. Le proxy peut rester en bridge si son port HTTPS est publié sur l’adresse LAN de l’hôte.
- En bridge ou avec un proxy sur une autre machine, gardez la configuration automatique désactivée. Réservez l’IP LAN du proxy via DHCP et créez vous-même la règle TCP vers son port HTTPS publié. Le test intégré ne peut pas valider une autre machine. Un proxy déjà accessible ne nécessite aucune nouvelle règle.

## Ce que contrôle Ferelix

Avant chaque ouverture et renouvellement, le serveur vérifie la présence d’un administrateur actif avec mot de passe. Il contacte directement le port de l’IP LAN avec le nom TLS et l’en-tête Host publics. Le certificat doit être accepté et le proxy doit restituer la réponse de cette instance à un défi aléatoire. Une deuxième requête en clair sans identifiants doit être refusée sur ce port. Le test ne suit aucune redirection. Il ne valide ni le DNS public, ni le pare-feu, ni l’absence d’autres sites sur le même port.

- UPnP IGD est prioritaire. Ferelix limite SSDP à l’interface locale, accepte uniquement la passerelle et vérifie l’adresse du service SOAP. Il relit le port TCP, l’IP, le port interne et un marqueur aléatoire avant renouvellement ou suppression. Une règle inconnue, même vers la même destination, bloque l’opération. Un routeur qui impose un bail permanent est refusé. UPnP ne permet pas de rendre atomiques lecture et écriture. Évitez les configurations concurrentes sur le même port.
- Si aucun IGD n’est découvert, [PCP MAP](https://www.rfc-editor.org/rfc/rfc6887.html#section-11) utilise un nonce et exige le port demandé. Un conflit ne déclenche pas d’essai sur un autre protocole. [NAT-PMP](https://www.rfc-editor.org/rfc/rfc6886.html#section-3.3) est limité à la lecture de l’adresse WAN. Il peut retourner une règle existante sans en prouver la propriété.
- Ferelix demande 600 secondes et réévalue le réseau au plus toutes les 60 secondes ou à mi-bail pour les baux courts. Il recrée une règle perdue après redémarrage du routeur. Si le réseau change, si le proxy échoue, à la désactivation ou à l’arrêt normal, il tente de retirer son bail. Après crash, changement d’adresse ou perte du routeur, vérifiez l’expiration sur le routeur. Les identifiants de bail restent en mémoire, une ancienne règle peut donc bloquer la reprise jusqu’à expiration. Un changement de service sur le port pendant un bail peut exposer le nouveau service. Désactivez et contrôlez la suppression avant toute modification.
- Une adresse WAN privée ou partagée, notamment 100.64.0.0/10, suggère un double NAT ou un CGNAT. Vérifiez le modem amont et comparez son adresse WAN à l’IP publique du domaine. En double NAT, configurez aussi le modem amont ou utilisez le mode pont. En CGNAT, demandez une IPv4 publique à l’opérateur. Un routeur incompatible demande une configuration manuelle.

## Validation volontaire

Sur un réseau de test autorisé, vérifiez d’abord le certificat et la connexion depuis le LAN. Utilisez le bouton de test pour rejouer la vérification locale et, si activée, la demande de bail. Vérifiez sur le routeur la destination et la durée. Depuis un téléphone en données mobiles avec le Wi-Fi coupé, ouvrez l’URL affichée, contrôlez le certificat, connectez-vous et lancez la lecture. Un test depuis le LAN peut dépendre du NAT loopback. Désactivez ensuite l’option et vérifiez que seule la règle Ferelix disparaît. Retirez séparément toute règle manuelle.

Pour les tests hors réseau, exécutez `uv run pytest tests/unit/test_remote_access.py` dans `server` et `pnpm test RemoteAccess` dans `clients/web` après `nvm use`.
