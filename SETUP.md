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

Run `/help` for the full menu. All 21 top-level commands are server-only.

- **Welcome** — Administrators use `/welcome channel:#general` to greet new human members. Omit the channel to disable. The bot needs View Channel and Send Messages there.
- **Warnings** — Staff with Moderate Members can use `/warn` and `/warnings`. The bot attempts a DM and keeps the warning even if delivery fails. Manage Server is required for `/clearwarning number:12`. Keep staff logs private. Clearing a warning leaves any earlier log and DM intact.
- **Channel tools** — `/purge count:20` checks the last 20 posts and skips pins. Deleted messages cannot be restored. Both moderator and bot need Manage Messages and Read Message History. Both need Manage Channels for `/slowmode seconds:5`. Use zero to disable it.
- **Polls** — Staff with Manage Messages can use `/poll question:Which day? options:Saturday | Sunday hours:24`. Grant Send Polls and Send Messages to the bot and moderator. Use a regular text channel.
- **Quick tools** — Try `/choose options:Pizza | Pasta`, `/coinflip`, or `/roll sides:20`. Results appear in the channel. Anti-link also checks /choose options. Help and information commands are public. Staff confirmations, settings and warning history stay private.
- **Information** — Use `/userinfo`, `/avatar`, `/serverinfo`, `/channelinfo` and `/ping`.

Settings and warnings share the SQLite database. Use a persistent Railway volume to keep them across deployments. Restart the worker after updating to sync commands.

## Anti-nuke dashboard

Type `antinuke settings` in chat or run `/antinuke settings`. Both show a public snapshot with a 15-second cooldown per channel per command type. Grant Send Messages and Embed Links. Reopen to refresh.

The owner controls the whole group with `/protect feature:antinuke mode:on`, `off` or `kick`. The dashboard counts 23 audit event categories plus everyone/here mentions in new human messages visible to the bot. Channel Permissions groups permission overwrite creation, editing and deletion. Audit monitoring requires View Audit Log. Other bots' audit actions are included. The owner and Sentinel are exempt. Monitoring records events and does not undo them. Only bans, kicks, channel deletions and role deletions count toward the existing three-event threshold. Configure a private security destination with /logs.
