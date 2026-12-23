# Sentinel • Discord moderation

## Set up

1. Create a bot at https://discord.com/developers/applications and enable Server Members Intent and Message Content Intent under Bot.
2. Install it to a test server with bot and applications.commands scopes. Grant View Channels, Read Message History, Send Messages, Manage Messages, View Audit Log, Moderate Members, Kick Members and Ban Members. Place the bot role above members it should moderate.
3. Deploy the repository root to Railway as a single worker. Attach a volume at /data for SQLite settings. Without a volume settings can reset on redeploy. Set DISCORD_TOKEN privately in service variables. Never commit the token. No web domain is required.
4. For local use, install Python 3.12 and run `python -m pip install -r requirements.txt`, then `python -m unittest -v`. Set DISCORD_TOKEN in your environment and run `python bot.py`. Use only one running instance.

## Configure in Discord

- Administrators run /logs separately for security, moderation and members. Choose staff-only channels and check role overrides. Unconfigured logs go to the process console.
- /status shows the configuration. The server owner uses /protect to toggle each filter.
- Anti-link removes common URLs and domains, including edits the bot can fetch. Domain-like filenames may match. Obfuscated links may pass.
- Anti-spam deletes the sixth message within five seconds across the server and attempts a two-minute timeout. Bots and members with server-wide Manage Messages bypass both message filters.
- Anti-nuke logs channel deletions, role deletions, kicks and bans. Three combined events from one actor in 15 seconds trigger an alert. The owner and Sentinel are exempt. Optional /protect feature:antinuke mode:kick attempts to kick the actor. Legitimate staff actions can trigger this too. Audit events arrive after actions and cannot restore damage. Counters reset on restart.
- /moderate supports timeout, untimeout, kick and ban with a reason. Staff need the matching Discord permission. A timeout defaults to ten minutes.

Test with a regular member in a private test server. Check /status and verify one blocked link, one member join and a short timeout in the appropriate log channels before rollout.

## More commands

Run `/help` for the full menu. All 33 top-level commands are server-only.

- **Welcome** — Administrators use `/welcome channel:#general` to greet new human members. Omit the channel to disable. The bot needs View Channel and Send Messages there.
- **Warnings** — Staff with Moderate Members can use `/warn` and `/warnings`. The bot attempts a DM and keeps the warning even if delivery fails. Manage Server is required for `/clearwarning number:12`. Keep staff logs private. Clearing a warning leaves any earlier log and DM intact.
- **Channel tools** — `/purge count:20` checks the last 20 posts and skips pins. Deleted messages cannot be restored. Both moderator and bot need Manage Messages and Read Message History. Both need Manage Channels for `/slowmode seconds:5`. Use zero to disable it.
- **Polls** — Staff with Manage Messages can use `/poll question:Which day? options:Saturday | Sunday hours:24`. Grant Send Polls and Send Messages to the bot and moderator. Use a regular text channel.
- **Quick tools** — Try `/choose options:Pizza | Pasta`, `/coinflip`, or `/roll sides:20`. Results appear in the channel. Anti-link also checks /choose options. Help and information commands are public. Staff confirmations, settings and warning history stay private.
- **Information** — Use `/userinfo`, `/avatar`, `/serverinfo`, `/channelinfo` and `/ping`.

Settings and warnings share the SQLite database. Use a persistent Railway volume to keep them across deployments. Restart the worker after updating to sync commands.

## Anti-nuke dashboard

Type `antinuke settings` in chat or run `/antinuke settings`. Both show a public snapshot with a 15-second cooldown per channel per command type. Grant Send Messages and Embed Links. Reopen to refresh.

The owner controls the whole group with `/protect feature:antinuke mode:on`, `off` or `kick`. The dashboard counts 23 audit event categories plus everyone/here mentions in new human messages visible to the bot. Channel Permissions groups permission overwrite creation, editing and deletion. Audit monitoring requires View Audit Log. Other bots' audit actions are included. The owner and Sentinel are exempt. Monitoring records events and does not undo them. Only bans, kicks, channel deletions and role deletions count toward the configurable threshold. Configure a private security destination with /logs.

## Additional tools

New settings are per server. Keep one worker and a persistent volume. Enable permissions only where needed. Existing settings remain in place.

### Security and moderation

- The owner can run `/guard threshold:3 seconds:15 block_bots:False` and `/trust member:@staff trusted:True`. Trust exempts the actor from anti-nuke enforcement. Set trusted to False to revoke it. Bot blocking removes bots added by untrusted actors while anti-nuke is on, even in alert mode. It requires Kick Members. Check role order first.
- Owner only — `/snapshot action:save channel:#general`, then list and restore using the original ID after deletion. Only one saved version per text channel. Restoration recreates settings, topic and overwrites under a new ID. A missing category falls back to server root. Missing permission targets stop restoration. Messages, integrations and panel bindings are excluded. Reconfigure references. Successful restoration consumes the snapshot.
- Administrators use `/nightmode channel:#general enabled:True` to restrict everyone posting and thread creation. Use False to restore the four previous overwrite fields. Explicit grants can override lockdown. This is manual and channel-specific.
- Administrators use `/automod` for one filter at a time. Supply comma-separated words or phishing domains without URL schemes. Lists replace previous entries. Phishing matching is a local blocklist. Other filters cover at least 80% capitals across 12 letters, everyone/here or five distinct user/role references, and eight combining marks. Normal Manage Messages and bot exemptions apply.
- Staff can use `/moderate action:tempban` with minutes, or softban to ban and immediately unban. Softban deletes up to the previous day of messages permanently. Use only when intended. Temporary bans are checked every 30 seconds and released only if the recorded reason still matches.
- Add private /logs destinations for messages, channels and roles. Message logs record edit/delete metadata without copying message bodies. Uncached deletions may have unknown authors. Audit events include actor, target and audit ID where available.

### Private support

An administrator runs `/ticketpanel` in a public text channel. Choose a staff-only role, category, panel title and 1–4 questions separated by |. Use a different panel for each route. Assign a dedicated staff role. Server administrators retain access. The bot needs Manage Channels, Manage Roles, Embed Links, Read Message History, Attach Files, View Channel and Send Messages. Keep these permissions in the destination category.

One open ticket per user per server. Staff claim and close via buttons. Closing hides the channel from the requester and posts an escaped HTML transcript there. Staff retain the archived channel until manually deleted. The transcript includes available text, form responses and file names, without attachment contents. Oversized exports require staff review. Test with a regular member before inviting sensitive reports.

### VoiceMaster

An administrator sets `/voicehub lobby:Join to Create`. Use a permanent voice lobby and grant the bot View Channel, Connect, Move Members, Manage Channels and Manage Roles. Joining creates a temporary room inheriting lobby overwrites. Its creator runs `/voice` to adjust name, limit, bitrate, lock, visibility or member access while connected. Apply individual grants after locking. Changes affect future joins. Administrators bypass channel locks. Empty managed rooms are cleaned automatically. Omit lobby to disable new rooms.

### Community

- `/autorole` sets a human join role. Omit it to disable. `/rolepanel` posts a toggle button or a ✅ reaction. Choose cosmetic roles below the bot with zero server permissions and no positive channel overrides. Keep them cosmetic. Grant Manage Roles and Add Reactions as needed.
- `/giveaway` posts a free-entry draw with one entry per member. At expiry a random remaining entrant is displayed on the original message. No payment or automated prize delivery.
- `/sticky` posts a notice, refreshed on human messages at most once per 20 seconds. Omit text to remove it.
- All setup commands in this section require Administrator. Use /help for the public menu.
