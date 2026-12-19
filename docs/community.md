# Media reports and announcements

Apply the Alembic revision `recovery_community` before using the new server. Older clients can continue playing media. Install the updated Web and Android TV clients to report problems or read announcements.

## Reporting and follow-up

Use the flag on the detail page, episode menu, or player. Select a film or episode, edition, category and reason. A track and playback position are optional. A matching report offers confirmation or a separate report. Confirmation is limited to once per account per edition in 24 hours. An administrator can mark a report private or hide individual comments.

Anyone with access to the item and edition can read public comments and the administrator's public reply. Names, device information, file paths, internal notes and diagnostics are reserved for administrators. Names or other identifying information typed into a public comment remain visible. Review your own reports in the profile.

The Web dashboard shows active issues and a personal unread count. Open an issue to see its history, assign an administrator, investigate playback, reply, or resolve it. A resolved or closed issue leaves the public warnings. Its history stays available in the dashboard.

## Replacement and closure

The server checks for catalogue changes every ten seconds and reconciles active reports on startup and at least hourly. It uses the scanner's file identity, size and modification time. A recognized rename keeps the report. An additional edition does not replace the original. When the original disappears, only a single new candidate linked to the same catalogue item qualifies as a replacement. Ambiguous cases require an administrator to check the file. Metadata reports remain open.

A replacement starts a seven-day verification window. Confirming persistence reopens the issue on the new version and resets its participant count. Confirming a fix records feedback without ending the window early. Unconfirmed obsolete reports close automatically. A file changed without any observable change to its identity, size or modification time cannot be detected by this mechanism.

## Announcements

In the Web dashboard, choose all accounts or specific recipients, select publication and optional expiry times in local time, and configure acknowledgement and player reminders. Material changes to the title, message, severity, maintenance time or acknowledgement requirement reset read receipts. Maintenance reminders use the closest upcoming threshold of 30, 10 or 2 minutes. They never pause playback. The Web client uses the activity channel with an HTTP fallback. Android TV refreshes announcements on entry, on resume and periodically while active.
