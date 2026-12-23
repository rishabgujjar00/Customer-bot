import os, re, sqlite3, time, logging
from collections import defaultdict, deque
from datetime import timedelta
from typing import Literal
import discord
from discord import app_commands as app

from discord.ext import tasks

class Sentinel(discord.Client):
    async def on_ready(self):
        print(f"READY bot_id={self.user.id} servers={len(self.guilds)} available={sum(not g.unavailable for g in self.guilds)}")
        if not self.report_connection.is_running():
            self.report_connection.start()

    @tasks.loop(minutes=5)
    async def report_connection(self):
        print(f"CONNECTION ready={self.is_ready()} servers={len(self.guilds)} latency_ms={self.latency*1000:.0f}")

    async def on_disconnect(self):
        print("Gateway disconnected")

    async def on_resumed(self):
        print("Gateway resumed")

    async def setup_hook(self):
        await tree.sync()

intents = discord.Intents(guilds=True, guild_messages=True, message_content=True,
                          moderation=True, members=True)
bot = Sentinel(status=discord.Status.online, intents=intents, allowed_mentions=discord.AllowedMentions.none())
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

from discord.ext import commands
MODULES = {
    "ban":"Ban", "unban":"Unban", "kick":"Kick", "bot_add":"Bot",
    "member_prune":"Prune",
    **{f"{kind}_{op}":f"{kind.title()} {op.title()}"
       for kind in ("channel","role") for op in ("create","update","delete")},
    "member_role_update":"Member Role Update", "mass_ping":"Everyone/Here Ping",
    "guild_update":"Server Update",
    **{f"{kind}_{op}":f"{kind.title()} {op.title()}"
       for kind in ("emoji","sticker","webhook") for op in ("create","update","delete")},
    "overwrite":"Channel Permissions",
}
HIGH_RISK = {"ban","kick","role_delete","channel_delete"}

def security_panel(g):
    mode=get(g,"antinuke")
    perms=g.me.guild_permissions
    audit=perms.view_audit_log and mode!="off"
    ping=mode!="off"
    count=(len(MODULES)-1)*int(audit)+int(ping)
    level="Inactive" if not count else "Monitoring"
    if mode=="kick" and audit and perms.kick_members:
        level="Monitoring + auto-kick"
    state="❌ Inactive" if not count else ("⚠️ Limited" if not audit or (mode=="kick" and not perms.kick_members) else "✅ Active")
    panel=discord.Embed(title="Advanced Security Configuration",color=0xD62F42,
        description=f"**Security Status**  {state}\n\n**System Overview**\n• **Protection Level**  {level}\n• **Active Modules**  {count} / {len(MODULES)}")
    panel.set_author(name="🛡️  Sentinel Security System")
    if g.icon:
        panel.set_thumbnail(url=g.icon.url)
    lines=[("✅" if (ping if key=="mass_ping" else audit) else "❌")+f" Anti {label}" for key,label in MODULES.items()]
    panel.add_field(name="Security Modules",value="\n".join(lines),inline=False)
    notes=[]
    if not perms.view_audit_log:
        notes.append("Missing View Audit Log.")
    if mode=="kick" and not perms.kick_members:
        notes.append("Missing Kick Members.")
    if not g.get_channel(int(get(g,"security","0"))):
        notes.append("No security channel set. Events go to the console.")
    if notes:
        panel.add_field(name="Setup",value="\n".join(notes),inline=False)
    panel.set_footer(text="Monitoring logs events. Only the server owner can change modes with /protect.")
    return panel

antinuke=app.Group(name="antinuke",description="Sentinel security dashboard",guild_only=True)

@antinuke.command(description="Show this server's anti-nuke settings and monitored events")
@app.checks.cooldown(1,15,key=lambda i:(i.guild_id,i.channel_id))
async def settings(i:discord.Interaction):
    await i.response.send_message(embed=security_panel(i.guild))

tree.add_command(antinuke)

@bot.event
async def on_message(message):
    await inspect_message(message)
    if not message.guild or message.author.bot:
        return
    g=message.guild
    if message.mention_everyone and get(g,"antinuke")!="off" and message.author.id!=g.owner_id:
        await log(g,"security",f"{message.author.id} • everyone/here ping in {message.channel.mention}")
    if " ".join(message.content.lower().split())=="antinuke settings":
        if panel_limit.get_bucket(message).update_rate_limit() is None:
            await message.channel.send(embed=security_panel(g))

panel_limit=commands.CooldownMapping.from_cooldown(1,15,commands.BucketType.channel)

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
    if action.startswith("overwrite_"):
        action="overwrite"
    if action not in MODULES:
        return
    result=f"{uid} • {action}"
    if action in HIGH_RISK and burst((g.id,uid,"audit"),3,15,time.monotonic()):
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
    channel = member.guild.get_channel(int(get(member.guild,"welcome","0")))
    if channel and not member.bot:
        await channel.send(f"Welcome to the server, {member.mention}! 👋")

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
    if isinstance(exc,app.CommandOnCooldown):
        return await i.response.send_message(f"Please wait {math.ceil(exc.retry_after)} seconds before reopening the panel.",ephemeral=True)
    logging.error("Command error: %s",exc)
    send=i.followup.send if i.response.is_done() else i.response.send_message
    await send("Command failed. Check permissions and role order.",ephemeral=True)

import secrets
import math

db.execute("""CREATE TABLE IF NOT EXISTS warnings(
    id INTEGER PRIMARY KEY, guild INTEGER, member INTEGER, staff INTEGER,
    reason TEXT, created INTEGER)""")

@tree.command(name="help",description="Browse Sentinel commands")
@app.guild_only()
async def help_menu(i:discord.Interaction):
    panel=discord.Embed(title="Sentinel • Command guide",color=0x5865F2)
    for label,names in [
        ("Server safety","status protect logs welcome"),
        ("Moderation","moderate warn warnings clearwarning purge slowmode"),
        ("Community","poll choose coinflip roll"),
        ("Information","userinfo avatar serverinfo channelinfo ping help")]:
        panel.add_field(name=label,value="  ".join(f"`/{n}`" for n in names.split()),inline=False)
    panel.add_field(name="Security dashboard",value="`/antinuke settings` or type `antinuke settings`",inline=False)
    panel.set_footer(text="Type / and a command name to see its options.")
    await i.response.send_message(embed=panel)

@tree.command(description="Set a welcome channel or omit the channel to disable")
@app.guild_only()
@app.default_permissions(administrator=True)
@app.checks.has_permissions(administrator=True)
async def welcome(i:discord.Interaction, channel:discord.TextChannel=None):
    if channel:
        p=channel.permissions_for(i.guild.me)
        if not (p.view_channel and p.send_messages):
            return await i.response.send_message("I need View Channel and Send Messages there.",ephemeral=True)
    set_value(i.guild,"welcome",channel.id if channel else 0)
    await i.response.send_message(f"Welcome messages → {channel.mention if channel else 'off'}",ephemeral=True)

def can_warn(g,staff,target):
    return (not target.bot and target.id not in (g.owner_id,staff.id)
            and (staff.id==g.owner_id or staff.top_role>target.top_role))

@tree.command(description="Record a staff warning and attempt to notify the member")
@app.guild_only()
@app.default_permissions(moderate_members=True)
@app.check(lambda i: i.user.guild_permissions.moderate_members)
async def warn(i:discord.Interaction,member:discord.Member,reason:app.Range[str,1,200]):
    if not can_warn(i.guild,i.user,member):
        return await i.response.send_message("Choose another human member below your role.",ephemeral=True)
    await i.response.defer(ephemeral=True)
    with db:
        number=db.execute("INSERT INTO warnings(guild,member,staff,reason,created) VALUES(?,?,?,?,?)",
            (i.guild.id,member.id,i.user.id,reason,int(time.time()))).lastrowid
    notice=f"Warning #{number} in {i.guild.name} • {discord.utils.escape_markdown(reason)}"
    try:
        await member.send(notice)
        delivery="DM delivered"
    except discord.HTTPException:
        delivery="DM failed"
    await i.followup.send(f"Saved warning #{number}. {delivery}.",ephemeral=True)
    await log(i.guild,"moderation",f"{i.user.id} warned {member.id} • {notice} • {delivery}")

@tree.command(description="Review a member's staff warnings, four per page")
@app.guild_only()
@app.default_permissions(moderate_members=True)
@app.check(lambda i: i.user.guild_permissions.moderate_members)
async def warnings(i:discord.Interaction,member:discord.Member,page:app.Range[int,1,10000]=1):
    rows=db.execute("SELECT id,staff,reason,created FROM warnings WHERE guild=? AND member=? ORDER BY id DESC LIMIT 4 OFFSET ?",
                    (i.guild.id,member.id,(page-1)*4))
    lines=[f"#{n} • <t:{ts}:d> • <@{staff}>\n{discord.utils.escape_markdown(reason)[:320]}" for n,staff,reason,ts in rows]
    await i.response.send_message("\n".join(lines) or "No warnings on this page.",ephemeral=True)

@tree.command(description="Remove one warning by ID from this server")
@app.guild_only()
@app.default_permissions(manage_guild=True)
@app.check(lambda i: i.user.guild_permissions.manage_guild)
async def clearwarning(i:discord.Interaction,number:app.Range[int,1]):
    with db:
        removed=db.execute("DELETE FROM warnings WHERE guild=? AND id=?",(i.guild.id,number)).rowcount
    await i.response.send_message("Warning removed." if removed else "Warning not found.",ephemeral=True)
    if removed:
        await log(i.guild,"moderation",f"{i.user.id} removed warning #{number}")

@tree.command(description="Delete recent unpinned messages from this channel")
@app.guild_only()
@app.default_permissions(manage_messages=True)
@app.checks.has_permissions(manage_messages=True,read_message_history=True)
@app.checks.bot_has_permissions(manage_messages=True,read_message_history=True)
async def purge(i:discord.Interaction,count:app.Range[int,1,100]):
    await i.response.defer(ephemeral=True)
    deleted=await i.channel.purge(limit=count,check=lambda m:not m.pinned,reason=f"Purge by {i.user.id}")
    report=f"Deleted {len(deleted)} messages in {i.channel.mention}."
    await i.followup.send(report,ephemeral=True)
    await log(i.guild,"moderation",f"{i.user.id} • {report}")

@tree.command(description="Set text channel slowmode in seconds, or zero to turn it off")
@app.guild_only()
@app.default_permissions(manage_channels=True)
@app.checks.has_permissions(manage_channels=True)
@app.checks.bot_has_permissions(manage_channels=True)
async def slowmode(i:discord.Interaction,seconds:app.Range[int,0,21600]):
    if not isinstance(i.channel,discord.TextChannel):
        return await i.response.send_message("Use this in a server text channel.",ephemeral=True)
    await i.response.defer(ephemeral=True)
    await i.channel.edit(slowmode_delay=seconds,reason=f"Slowmode by {i.user.id}")
    await i.followup.send(f"Slowmode set to {seconds}s.",ephemeral=True)
    await log(i.guild,"moderation",f"{i.user.id} • {i.channel.mention} slowmode {seconds}s")

def choices(raw):
    return list(dict.fromkeys(s.strip() for s in raw.split("|") if s.strip()))

@tree.command(description="Create a single-choice poll with 2–10 options separated by |")
@app.guild_only()
@app.default_permissions(manage_messages=True)
@app.checks.has_permissions(manage_messages=True,send_polls=True,send_messages=True)
@app.checks.bot_has_permissions(send_polls=True)
async def poll(i:discord.Interaction,question:app.Range[str,1,200],options:app.Range[str,3,1000],hours:app.Range[int,1,168]=24):
    items=choices(options)
    if not 2<=len(items)<=10 or any(len(x)>55 for x in items):
        return await i.response.send_message("Use 2–10 different answers of up to 55 characters each, separated by |.",ephemeral=True)
    ballot=discord.Poll(question=question,duration=timedelta(hours=hours))
    for item in items:
        ballot.add_answer(text=item)
    await i.response.defer(ephemeral=True)
    await i.channel.send(poll=ballot)
    await i.followup.send("Poll posted.",ephemeral=True)

@tree.command(description="Pick publicly from options separated by |")
@app.guild_only()
async def choose(i:discord.Interaction,options:app.Range[str,3,500]):
    items=choices(options)
    if len(items)<2:
        return await i.response.send_message("Enter two or more choices separated by |.",ephemeral=True)
    if get(i.guild,"antilink")=="on" and link.search(options):
        return await i.response.send_message("Please use choices without links.",ephemeral=True)
    await i.response.send_message(discord.utils.escape_markdown(secrets.choice(items)),allowed_mentions=discord.AllowedMentions.none())

@tree.command(description="Flip a coin")
@app.guild_only()
async def coinflip(i:discord.Interaction):
    await i.response.send_message(secrets.choice(["Heads","Tails"]))

@tree.command(description="Roll a die with 2–100 sides")
@app.guild_only()
async def roll(i:discord.Interaction,sides:app.Range[int,2,100]=6):
    await i.response.send_message(f"🎲 d{sides} • {1+secrets.randbelow(sides)}")

@tree.command(description="Show a member's account and join dates")
@app.guild_only()
async def userinfo(i:discord.Interaction,member:discord.Member=None):
    m=member or i.user
    panel=discord.Embed(title=m.display_name,color=m.color)
    panel.set_thumbnail(url=m.display_avatar.url)
    panel.add_field(name="ID",value=str(m.id))
    panel.add_field(name="Account created",value=discord.utils.format_dt(m.created_at,"D"))
    if m.joined_at:
        panel.add_field(name="Joined",value=discord.utils.format_dt(m.joined_at,"D"))
    await i.response.send_message(embed=panel)

@tree.command(description="View a member's current server avatar")
@app.guild_only()
async def avatar(i:discord.Interaction,member:discord.Member=None):
    m=member or i.user
    await i.response.send_message(embed=discord.Embed(title=m.display_name).set_image(url=m.display_avatar.url))

@tree.command(description="Show server details and membership count")
@app.guild_only()
async def serverinfo(i:discord.Interaction):
    g=i.guild
    panel=discord.Embed(title=g.name,description=f"ID {g.id} • Created {discord.utils.format_dt(g.created_at,'D')}")
    if g.icon:
        panel.set_thumbnail(url=g.icon.url)
    panel.add_field(name="Members",value=str(g.member_count))
    panel.add_field(name="Roles",value=str(len(g.roles)))
    await i.response.send_message(embed=panel)

@tree.command(description="Show the current channel's ID, creation date and slowmode")
@app.guild_only()
async def channelinfo(i:discord.Interaction):
    c=i.channel
    await i.response.send_message(f"{c.mention} • ID {c.id}\nCreated {discord.utils.format_dt(c.created_at,'D')} • Slowmode {getattr(c,'slowmode_delay',0)}s")

@tree.command(description="Check the bot's Discord gateway latency")
@app.guild_only()
async def ping(i:discord.Interaction):
    await i.response.send_message(f"Gateway • {bot.latency*1000:.0f} ms" if math.isfinite(bot.latency) else "Connecting…")

if __name__=="__main__":
    bot.run(os.environ["DISCORD_TOKEN"])
