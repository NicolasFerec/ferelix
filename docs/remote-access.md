# Accès à distance

Choisissez un mode dans **Paramètres généraux → Accès à distance** ou dans la dernière étape de l’assistant. Le serveur HTTP local et le pare-feu restent inchangés. Aucun mode ne supprime les règles manuelles du routeur. Le passage à un autre mode arrête l’éventuel serveur HTTPS natif et tente de supprimer le bail créé par Ferelix.

| Mode | Comportement |
| --- | --- |
| Réseau local (par défaut) | Aucun port supplémentaire. Une publication externe déjà configurée reste accessible. |
| Reverse proxy externe | Conservez votre routage actuel vers Ferelix en HTTP privé. Aucun test du proxy, aucune écoute supplémentaire, aucun certificat ou bail demandé par Ferelix. |
| HTTPS sur IPv4 publique | Ferelix lit l’IPv4 publique sur le routeur en configuration automatique ou utilise celle saisie en mode manuel. Il demande et renouvelle un certificat pour cette IP. |
| HTTPS sur domaine personnalisé | Ferelix gère le certificat pour un seul domaine. L’administrateur gère son DNS. |
| Redirection vers un proxy dédié (avancé) | Ancien mode conservé pour les installations existantes. Vérifie le proxy HTTPS sur le même hôte et peut gérer sa redirection. |

## Si un proxy sert déjà Ferelix

Avec SWAG, Caddy ou un autre proxy qui gère déjà le port 443 et les certificats, choisissez **Reverse proxy externe**. Sans découverte locale, aucun port supplémentaire ni nom de domaine ne sont requis. Le proxy continue à traiter les requêtes vers le site, les WebSockets et les API. Conservez votre destination HTTP interne. Si Ferelix gérait auparavant la redirection vers ce proxy, préparez une règle indépendante avant de changer de mode.

## Découverte sur le réseau local

Dans l’assistant ou dans **Paramètres généraux → Accès à distance**, cochez **Activer la découverte sur le réseau local** sur un réseau de confiance. La modification s’applique sans redémarrage du serveur.

- Avec un **reverse proxy externe**, indiquez son adresse publique, par exemple `https://media.example.org/ferelix`. HTTPS est implicite. Vérifiez que cette adresse fonctionne aussi depuis le Wi-Fi. Le port HTTP interne peut rester sur `127.0.0.1`.
- En HTTPS géré par Ferelix, l’adresse découle du domaine ou de l’IPv4 publique. Pour un proxy dédié, le port HTTPS public est pris en compte.
- En mode local, indiquez le port HTTP joignable depuis les appareils. Ferelix utilise aussi mDNS dans ce mode. Les clients UDP utilisent l’adresse source de la réponse, ce qui évite de leur transmettre une IP interne à Docker.

### Docker Desktop et Docker en mode bridge

Avec `docker run`, ajoutez `-p 45821:45821/udp` avant le nom de l’image. Avec Docker Compose ou Dockhand, ajoutez cette ligne à la liste `ports` du service Ferelix. Conservez les autres ports et volumes, puis recréez le conteneur. Cette opération peut interrompre les lectures en cours.

```yaml
- "45821:45821/udp"
```

Limitez le port UDP au réseau privé dans le pare-feu. Ne le redirigez pas depuis Internet. L’adresse annoncée est visible par les appareils du réseau. La découverte ne certifie pas l’identité du serveur. Vérifiez son adresse avant de vous connecter. En cas d’isolation Wi-Fi ou de sous-réseaux distincts, saisissez l’adresse manuellement.

### Unraid

Le [modèle Ferelix](../docker/unraid-template.xml) inclut la règle **Local discovery** pour les nouvelles installations. Pour un conteneur existant, vérifiez la règle dans **Docker → Ferelix → Edit**. Si elle manque, ajoutez un port de type **UDP** avec **Host Port** et **Container Port** à `45821`, puis appliquez la modification. Une mise à jour de l’image seule ne modifie pas les ports publiés.

Activez ensuite la découverte dans Ferelix. Gardez cette règle sur le réseau privé, sans redirection sur le routeur. Aucun conteneur supplémentaire n’est nécessaire pour les clients Android et les TV Samsung compatibles avec la diffusion UDP.

### Installation Windows

L’option réseau privé de l’installateur autorise les clients du sous-réseau local sur un profil privé après la création du premier administrateur. Elle laisse la redirection Internet désactivée. Si vous choisissez un proxy HTTPS sur ce PC, dirigez-le vers `http://127.0.0.1:8659` en adaptant le port à celui choisi à l’installation. Conservez le nom d’hôte public et transmettez l’adresse du client dans `X-Forwarded-For`. Avec ce mode, seul le port HTTPS du proxy doit être ouvert à Internet. La saisie des identifiants NAS se fait directement sur le PC serveur.

## HTTPS automatique sans proxy

1. Créez un administrateur actif avec un mot de passe solide. Gardez un accès local pour modifier les réglages. Un seul processus API doit tourner.
2. Choisissez l’IPv4 publique ou indiquez un nom DNS complet sans schéma ni chemin. Pour un domaine, faites pointer son enregistrement A sur votre IPv4 publique. Retirez les enregistrements AAAA qui ne conduisent pas à la même validation. L’écoute native est IPv4 uniquement. Aucun service DNS dynamique ou relais n’est inclus.
3. Réservez un port HTTPS interne à Ferelix, par défaut **8443**. Autorisez ce port dans le pare-feu si nécessaire. Ne partagez pas ce port avec une console ou un autre service. Le port HTTP historique ne doit jamais être redirigé.
4. Si le routeur le permet, conservez la redirection automatique UPnP IGD ou PCP. Sinon, décochez cette option, configurez **TCP 443 → IP locale du serveur:8443** et indiquez votre IPv4 publique si vous n’utilisez pas de domaine. Le port public 443 est obligatoire pour la validation [TLS-ALPN-01](https://letsencrypt.org/docs/challenge-types/#tls-alpn-01). Le port public 80 reste fermé. Si 443 est déjà pris par votre proxy, utilisez le mode externe.
5. Lisez et acceptez les conditions de Let’s Encrypt avant d’enregistrer. L’adresse certifiée apparaît dans les journaux publics de certificats. Ferelix crée automatiquement une clé de compte ACME locale. Aucun compte utilisateur Ferelix dans le cloud n’est nécessaire.
6. Ferelix réserve d’abord le socket TLS, puis demande le bail éventuel. Pendant la première validation, seul le défi TLS est servi. L’application devient accessible après vérification de la chaîne, de l’identité et de la clé. La date d’expiration apparaît dans les paramètres. Une émission réussie ne valide pas toute la chaîne de lecture à distance.

Les [certificats IPv4](https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability/) utilisent le profil court de 160 heures. Le renouvellement commence aux deux tiers de la durée effective de chaque certificat. En cas d’échec, Ferelix conserve le certificat encore valide et réessaie après 5 minutes, puis à intervalles croissants jusqu’à une heure. Pendant le défi d’un domaine, les nouvelles connexions à ce nom peuvent temporairement rencontrer le certificat de validation. Les sessions établies continuent. Si l’IPv4 détectée change, Ferelix change d’identité et d’URL en mode IP automatique. En mode IP manuel, actualisez l’adresse vous-même.

Les clés privées et certificats sont conservés dans `FERELIX_TLS_DIR`, par défaut `~/.local/share/ferelix/tls` ou `/config/tls` dans l’image Docker. Utilisez un répertoire persistant privé, hors des bibliothèques et du répertoire web, accessible uniquement au compte du serveur (0700 sous Linux, ACL du compte de service sous Windows). Désactiver le HTTPS arrête l’écoute sans effacer les clés. N’effacez pas le répertoire à chaque redémarrage, au risque de dépasser les quotas de l’autorité.

### Docker et Unraid

En bridge, publiez par exemple `9443:8443`, gardez **8443** dans le champ HTTPS de Ferelix, décochez la configuration automatique et redirigez TCP 443 vers le port **9443 de l’hôte**. En mode manuel, le serveur HTTPS écoute sur toutes les interfaces IPv4 du processus. Avec le proxy externe, aucune publication additionnelle n’est nécessaire.

En mode réseau hôte Linux uniquement, définissez `FERELIX_HOST_NETWORK=1` pour autoriser la détection du routeur dans l’image Docker. Comme sous Windows natif et Linux, le mode automatique utilise l’adresse LAN associée à la route IPv4 par défaut. Vérifiez la route en présence d’un VPN ou de plusieurs interfaces.

## Redirection vers un proxy dédié

Ce mode avancé reste sélectionné pour les anciennes configurations actives. Utilisez un port HTTPS exclusivement dédié à Ferelix sur le même hôte. Configurez la chaîne complète et renseignez le domaine et les ports du proxy. Le proxy doit acheminer `/api/v1/remote/probe/` sans mise en cache. Ferelix vérifie le certificat et une réponse propre à l’instance puis vérifie que le port refuse une requête en clair. Ferelix ne demande aucun certificat dans ce mode.

## Baux et limites

- UPnP IGD est prioritaire. Ferelix limite SSDP à l’interface locale, accepte uniquement la passerelle et vérifie l’adresse du service SOAP. Il relit le port TCP, l’IP, le port interne et un marqueur aléatoire avant renouvellement ou suppression. Une règle inconnue, même vers la même destination, bloque l’opération. Un routeur qui impose un bail permanent est refusé. UPnP ne permet pas de rendre atomiques lecture et écriture. Évitez les configurations concurrentes sur le même port.
- Si aucun IGD n’est découvert, [PCP MAP](https://www.rfc-editor.org/rfc/rfc6887.html#section-11) utilise un nonce et exige le port demandé. Un conflit ne déclenche pas d’essai sur un autre protocole. [NAT-PMP](https://www.rfc-editor.org/rfc/rfc6886.html#section-3.3) est limité à la lecture de l’adresse WAN. Il peut retourner une règle existante sans en prouver la propriété.
- Ferelix demande 600 secondes et réévalue le réseau au plus toutes les 60 secondes ou à mi-bail pour les baux courts. Il recrée une règle perdue après redémarrage du routeur. Si le réseau change, si le proxy échoue, à la désactivation ou à l’arrêt normal, il tente de retirer son bail. Après crash, changement d’adresse ou perte du routeur, vérifiez l’expiration sur le routeur. Les identifiants de bail restent en mémoire, une ancienne règle peut donc bloquer la reprise jusqu’à expiration. Un changement de service sur le port pendant un bail peut exposer le nouveau service. Désactivez et contrôlez la suppression avant toute modification.
- Une adresse WAN privée ou partagée, notamment 100.64.0.0/10, suggère un double NAT ou un CGNAT. Vérifiez le modem amont et comparez son adresse WAN à l’IP publique du domaine. En double NAT, configurez aussi le modem amont ou utilisez le mode pont. En CGNAT, demandez une IPv4 publique à l’opérateur. Un routeur incompatible demande une configuration manuelle.

## Validation volontaire

Sur un réseau de test autorisé, vérifiez l’URL depuis un téléphone en données mobiles, Wi-Fi coupé. Contrôlez le certificat, connectez-vous et lancez la lecture. Vérifiez la redirection dans le routeur, redémarrez le serveur et contrôlez la réutilisation du certificat. Repassez en mode local et vérifiez le retrait de la seule règle gérée par Ferelix. Retirez séparément toute règle manuelle.

Les tests hors ligne utilisent une autorité simulée et des connexions en boucle locale. Exécutez `uv run pytest tests/unit/test_native_https.py tests/unit/test_remote_access.py` dans `server` et `pnpm test RemoteAccess Onboarding` dans `clients/web` après `nvm use`.
