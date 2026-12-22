import os, re, sqlite3, time, logging
from collections import defaultdict, deque
from datetime import timedelta
from typing import Literal
import discord
from discord import app_commands as app

class Sentinel(discord.Client):
    async def setup_hook(self):
        await tree.sync()

intents = discord.Intents(guilds=True, guild_messages=True, message_content=True,
                          moderation=True, members=True)
bot = Sentinel(intents=intents, allowed_mentions=discord.AllowedMentions.none())
tree = app.CommandTree(bot)
db = sqlite3.connect(os.path.join(os.getenv("RAILWAY_VOLUME_MOUNT_PATH", "."), "settings.db"))
db.execute("CREATE TABLE IF NOT EXISTS config(g INTEGER,k TEXT,v TEXT,PRIMARY KEY(g,k))")

def get(g, k, default="on"):
    row = db.execute("SELECT v FROM config WHERE g=? AND k=?", (g.id,k)).fetchone()
    return row[0] if row else default

def set_value(g,k,v):
    with db:
        db.execute("INSERT OR REPLACE INTO config VALUES(?,?,?)",(g.id,k,str(v)))

windows = defaultdict(deque)
def burst(key, count, seconds, now):
    if len(windows) > 10000 and key not in windows:
        windows.pop(next(iter(windows)))
    q = windows[key]
    while q and q[0] <= now-seconds:
        q.popleft()
    q.append(now)
    if len(q) >= count:
        del windows[key]
        return True
    return False

link = re.compile(r"(?i)https?://|www\.|discord(?:app)?\.com/invite/|(?<![\w@])(?:[\w-]+\.)+[a-z]{2,63}\b")

async def log(g, category, message):
    channel = g.get_channel(int(get(g,category,"0")))
    if channel:
        try:
            await channel.send(f"**{category.upper()}** • {message}")
            return
        except discord.HTTPException:
            logging.exception("Cannot send log")
    logging.warning("%s %s %s", g.id,category,message)

@tree.command(description="Choose a private staff channel for this log category")
@app.guild_only()
@app.default_permissions(administrator=True)
@app.checks.has_permissions(administrator=True)
async def logs(i:discord.Interaction, category:Literal["security","moderation","members"], channel:discord.TextChannel):
    p = channel.permissions_for(i.guild.me)
    if not (p.view_channel and p.send_messages) or channel.permissions_for(i.guild.default_role).view_channel:
        return await i.response.send_message("Hide the channel from @everyone and grant me View Channel and Send Messages.", ephemeral=True)
    await channel.send(f"Sentinel • {category} logs enabled")
    set_value(i.guild, category, channel.id)
    await i.response.send_message("Log channel saved.", ephemeral=True)

@tree.command(description="Server owner only • configure automatic protections")
@app.guild_only()
async def protect(i:discord.Interaction, feature:Literal["antilink","antispam","antinuke"], mode:Literal["on","off","kick"]):
    if i.user.id != i.guild.owner_id:
        return await i.response.send_message("Only the server owner can change protections.", ephemeral=True)
    if mode=="kick" and feature!="antinuke":
        return await i.response.send_message("Kick mode applies only to anti-nuke.", ephemeral=True)
    set_value(i.guild,feature,mode)
    await i.response.send_message(f"{feature} → {mode}",ephemeral=True)
    await log(i.guild,"security",f"Owner changed {feature} to {mode}")

@tree.command(description="View protections and log destinations")
@app.guild_only()
async def status(i:discord.Interaction):
    g=i.guild
    lines=[f"{k} • {get(g,k)}" for k in ("antilink","antispam","antinuke")]
    for k in ("security","moderation","members"):
        c=g.get_channel(int(get(g,k,"0")))
        lines.append(f"{k} • {c.mention if c else 'console only'}")
    await i.response.send_message("\n".join(lines),ephemeral=True)

async def inspect_message(m, edited=False):
    if not m.guild or m.author.bot or not isinstance(m.author,discord.Member):
        return
    g,u=m.guild,m.author
    if u.guild_permissions.manage_messages:
        return
    spam = not edited and get(g,"antispam")=="on" and burst((g.id,u.id,"spam"),6,5,time.monotonic())
    if not spam and not (get(g,"antilink")=="on" and link.search(m.content)):
        return
    result = "spam" if spam else "link"
    try:
        await m.delete()
        result += " deleted"
    except discord.HTTPException:
        result += " deletion failed"
    if spam:
        try:
            if not u.is_timed_out():
                await u.timeout(timedelta(minutes=2),reason="Sentinel spam limit")
                result += ", timed out for 2 minutes"
        except discord.HTTPException:
            result += ", timeout failed"
    await log(g,"security",f"{u.id} in {m.channel.mention} • {result}")

@bot.event
async def on_message(message):
    await inspect_message(message)

@bot.event
async def on_raw_message_edit(payload):
    if payload.guild_id and "content" in payload.data:
        c=bot.get_channel(payload.channel_id)
        if c:
            try:
                await inspect_message(await c.fetch_message(payload.message_id),True)
            except discord.HTTPException:
                logging.warning("Could not inspect edit %s",payload.message_id)

@bot.event
async def on_audit_log_entry_create(entry):
    g,uid=entry.guild,entry.user_id
    action=entry.action.name
    mode=get(g,"antinuke")
    if not uid or uid in (g.owner_id,bot.user.id) or mode=="off":
        return
    if action not in ("channel_delete","role_delete","kick","ban"):
        return
    result=f"{uid} • {action}"
    if burst((g.id,uid,"audit"),3,15,time.monotonic()):
        result+=" • ALERT 3 destructive actions in 15s"
        if mode=="kick":
            try:
                member=await g.fetch_member(uid)
                if member.top_role < g.me.top_role and uid!=g.owner_id:
                    await member.kick(reason="Anti-nuke threshold reached")
                    result+=" • kicked"
                else:
                    result+=" • hierarchy blocked kick"
            except discord.HTTPException:
                result+=" • kick failed"
    await log(g,"security",result)

@bot.event
async def on_member_join(member):
    await log(member.guild,"members",f"Joined • {member.id}")

@bot.event
async def on_member_remove(member):
    await log(member.guild,"members",f"Left or removed • {member.id}")

@tree.command(description="Timeout, clear a timeout, kick or ban a member")
@app.guild_only()
async def moderate(i:discord.Interaction, action:Literal["timeout","untimeout","kick","ban"], member:discord.Member, reason:app.Range[str,1,300], minutes:app.Range[int,1,40320]=10):
    g=i.guild
    perm={"kick":"kick_members","ban":"ban_members"}.get(action,"moderate_members")
    if (not getattr(i.user.guild_permissions,perm) or not getattr(g.me.guild_permissions,perm)
        or member.id in (i.user.id,g.owner_id,bot.user.id)
        or member.top_role>=g.me.top_role
        or (i.user.id!=g.owner_id and member.top_role>=i.user.top_role)):
        return await i.response.send_message("Check permissions and role order.",ephemeral=True)
    await i.response.defer(ephemeral=True)
    why=f"{i.user.id}: {reason}"
    if action=="kick":
        await member.kick(reason=why)
    elif action=="ban":
        await member.ban(reason=why,delete_message_seconds=0)
    else:
        await member.timeout(timedelta(minutes=minutes) if action=="timeout" else None,reason=why)
    await i.followup.send(f"Completed {action} for {member.id}.",ephemeral=True)
    await log(g,"moderation",f"{action} • {member.id} • {discord.utils.escape_markdown(why)}")

@tree.error
async def error(i,exc):
    logging.error("Command error: %s",exc)
    send=i.followup.send if i.response.is_done() else i.response.send_message
    await send("Command failed. Check permissions and role order.",ephemeral=True)

if __name__=="__main__":
    bot.run(os.environ["DISCORD_TOKEN"])
