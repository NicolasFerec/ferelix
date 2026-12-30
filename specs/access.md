# Accounts, access and community

- Start with a selected account or a picker. Bind each session to its own server, user, caches and credentials. Refreshing a token must preserve account order. Switching accounts clears transient content and selection. Avoid displaying a previous user's shelf while loading.
- Web can initialize a server, authorize a TV code, and administer metadata, users, devices, libraries and jobs. Android can discover or enter a server, initiate pairing and sign in. Device revocation must distinguish the current device from other sessions and honor verification prompts. Test an expired code and a revoked session.
- Settings saved to the account affect future playback on other clients. Subtitle rendering, decoder choices and other device options stay local. Keep a path to the Web account settings on Android.
- History, favourites, ratings and notices belong to the active user. Refresh after a change. Removing a rating sends explicit null. Issue reports retain the correct file, item, track and playback position when available. Do not equate absence of a local file with lack of access.
- Check empty history, offline retries, permission denied and narrow screens. Reader access must work without admin APIs. Administration stays Web-scoped unless a product decision expands it. Enforce permissions on the server.

See [account recovery](../docs/account-recovery.md), [community](../docs/community.md) and [remote access](../docs/remote-access.md).
