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
