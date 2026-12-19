# Accounts and recovery

Ferelix uses a username and password. No SMTP configuration is needed. Older email values remain in the database for rollback, but Ferelix no longer reads, collects or returns them.

When adding or editing a user, generate a password and copy it before saving. By default the web form makes a new password temporary for 24 hours. Uncheck the option to set a permanent password. The sign-in details button copies the **current browser origin**, username and password. If you are connected through localhost or a private address, replace that address before sharing. Send details privately after saving. Clipboard access may require HTTPS or localhost.

A signed-in user can change their password in Settings with their current password. If locked out, select **Forgot password?** on the web or Android TV and enter the username. Contact the administrator independently. A request changes no credentials. The public response does not disclose account status. Ferelix processes up to ten requests per five minutes per client address, including clients behind the same proxy. Repeated requests for one account are grouped for 24 hours. Dismissal retains a 15-minute cooldown from submission.

Sign in with a full administrator account and open the bell in the web header. Check the person's identity through a known channel before resetting. The generated password is displayed only in the open dialog. It expires in 24 hours. Replace it on the web before using TV or pairing. A password change invalidates previous sessions. The requests are shared between administrators and expire after 24 hours. Dismiss an unexpected request to leave the account untouched.

## Server desktop

The Windows tray and the Linux installer companion on KDE or GNOME show a generic alert when running. Anyone with a running tray on that machine may see it. Click to open Ferelix and sign in as an administrator. The tray checks for a new timestamp every five seconds. The web inbox remains available even when the desktop is offline.

## Unraid

Docker Manager normally supplies `HOST_OS=Unraid`. Compose users can set it explicitly. Detection alone makes no outbound requests. The [Unraid API](https://docs.unraid.net/API/) is bundled with Unraid 7.2 and newer. To enable direct notifications:

1. Create a dedicated API key with only [CREATE_ANY on NOTIFICATIONS](https://github.com/unraid/api/blob/main/api/src/unraid-api/graph/resolvers/notifications/notifications.resolver.ts). Do not use an administrator key.
2. Store the key as a file readable by the container's runtime UID. Bind-mount just that file read-only at `/run/secrets/unraid_api_key`, outside the media and configuration folders. Override the container path with `FERELIX_UNRAID_KEY_FILE` if needed.
3. In the template's advanced settings, set **Unraid notification API** (`FERELIX_UNRAID_URL`) to the full trusted HTTPS endpoint, for example `https://nas.example.org/graphql`. The container must be able to reach it and validate its certificate. Apply the container configuration.
4. Request a reset for a test account. Check the Ferelix bell and the Unraid notification list. The NAS receives a generic message, without username, password or reset link. If delivery fails, check the Ferelix logs. Delivery is best effort, with no retries. Clear the URL to turn it off.

No Docker socket, privileged container or host script is required.

## Locked out of the only administrator account

Use a trusted local terminal with access to the server database. The command prompts for an existing active administrator and the new permanent password twice. It does not create accounts or grant roles.

Docker (adapt the container name):

```sh
docker exec -it --user ferelix Ferelix /app/.venv/bin/python -m app.reset_admin
```

Native Linux:

```sh
sudo -u ferelix /opt/ferelix/python/bin/python3 -IB /opt/ferelix/server/launch.py reset-admin
```

Native Windows, in an elevated PowerShell session:

```powershell
$active = (Get-ItemProperty 'HKLM:\SOFTWARE\Ferelix').Active
$bundle = Split-Path (Split-Path $active)
& "$bundle\python\python.exe" -I -B "$bundle\server\launch.py" "$env:ProgramData\Ferelix" 8659 local reset-admin
```
