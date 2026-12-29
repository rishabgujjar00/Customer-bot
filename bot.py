import os, re, sqlite3, time, logging
from collections import defaultdict, deque
from datetime import timedelta
from typing import Literal
import discord
from discord import app_commands as app

from discord.ext import tasks

class Sentinel(discord.Client):
    async def publish_activity(self):
        await self.change_presence(status=discord.Status.online, activity=watching)
        print(f"Activity sent: Watching {watching.name}")

    async def update_profile_once(self):
        if self.user.name.casefold() != "owo" or self.user.discriminator != "8544":
            print("PROFILE identity mismatch")
            return
        info=await self.application_info()
        target="The two legends here to dominate"
        if info.description.strip().split() == "Made with BotGhost: https://botghost.com/bot Make your own Discord bot for free.".split():
            await info.edit(description=target)
            info=await self.application_info()
        print("PROFILE verified" if info.description==target else "PROFILE description mismatch")

    async def on_ready(self):
        print(f"READY bot_id={self.user.id} servers={len(self.guilds)} available={sum(not g.unavailable for g in self.guilds)}")
        if not housekeeping.is_running():
            housekeeping.start()
        if not self.report_connection.is_running():
            self.report_connection.start()
            try:
                await self.update_profile_once()
            except discord.HTTPException as e:
                print("PROFILE failed",e.status,e.code)
        await self.publish_activity()

    @tasks.loop(minutes=5)
    async def report_connection(self):
        print(f"CONNECTION ready={self.is_ready()} servers={len(self.guilds)} latency_ms={self.latency*1000:.0f}")

    async def on_disconnect(self):
        print("Gateway disconnected")

    async def on_resumed(self):
        print("Gateway resumed")
        await self.publish_activity()

    async def setup_hook(self):
        bot.add_view(Controls())
        synced=await tree.sync()
        print("Synced",len(synced),"commands")

intents = discord.Intents(guilds=True, guild_messages=True, message_content=True,
                          moderation=True, members=True, voice_states=True, guild_reactions=True)
watching = discord.Activity(type=discord.ActivityType.watching, name="Specially made by rishab and built for professional works in redx community")
bot = Sentinel(activity=watching, status=discord.Status.online, intents=intents, allowed_mentions=discord.AllowedMentions.none())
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
async def logs(i:discord.Interaction, category:Literal["security","moderation","members","messages","channels","roles"], channel:discord.TextChannel):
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
    for k in ("security","moderation","members","messages","channels","roles"):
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
    violation=filter_reason(m)
    if not spam and not violation and not (get(g,"antilink")=="on" and link.search(m.content)):
        return
    result = "spam" if spam else violation or "link"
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
    try:
        await bump(message.channel)
    except discord.HTTPException:
        logging.warning("Sticky failed in %s", message.channel.id)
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
                msg=await c.fetch_message(payload.message_id)
                await inspect_message(msg,True)
                if not msg.author.bot and configured(msg.guild,"messages"):
                    await log(msg.guild,"messages",f"Edited • {msg.author.id} • {msg.jump_url} • {len(msg.content)} characters")
            except discord.HTTPException:
                logging.warning("Could not inspect edit %s",payload.message_id)

@bot.event
async def on_audit_log_entry_create(entry):
    g,uid=entry.guild,entry.user_id
    action=entry.action.name
    mode=get(g,"antinuke")
    target=getattr(entry.target,"id",None)
    category="channels" if action.startswith(("channel_","overwrite_")) else "roles" if action.startswith(("role_","member_role")) else None
    info=f"{uid} • {action} • target {target} • audit {entry.id}"
    if category and configured(g,category):
        await log(g,category,info)
    if action in ("ban","unban","kick","member_prune") and uid!=bot.user.id and configured(g,"moderation"):
        await log(g,"moderation",info)
    if not uid or uid in (g.owner_id,bot.user.id) or mode=="off":
        return
    if action.startswith("overwrite_"):
        action="overwrite"
    if action not in MODULES:
        return
    result=info
    if configured(g,f"trusted:{uid}"):
        return await log(g,"security",result+" • trusted")
    if action=="bot_add" and configured(g,"blockbots") and target and target!=bot.user.id:
        try:
            added=await g.fetch_member(target)
            if added.bot:
                await added.kick(reason="Untrusted bot addition")
                result+=" • bot removed"
        except discord.HTTPException:
            result+=" • removal failed"
    limit,seconds=read(g,"limits",[3,15])
    if action in HIGH_RISK and burst((g.id,uid,"audit"),limit,seconds,time.monotonic()):
        result+=f" • ALERT {limit} destructive actions in {seconds}s"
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
    if not member.bot:
        role=member.guild.get_role(int(get(member.guild,"autorole","0")))
        if role and safe_role(role):
            try:
                await member.add_roles(role,reason="Join role")
            except discord.HTTPException:
                await log(member.guild,"moderation","Autorole failed")
    channel = member.guild.get_channel(int(get(member.guild,"welcome","0")))
    if channel and not member.bot:
        await channel.send(f"Welcome to the server, {member.mention}! 👋")

@bot.event
async def on_member_remove(member):
    await log(member.guild,"members",f"Left or removed • {member.id}")

@tree.command(description="Timeout, clear a timeout, kick or ban a member")
@app.guild_only()
async def moderate(i:discord.Interaction, action:Literal["timeout","untimeout","kick","ban","tempban","softban"], member:discord.Member, reason:app.Range[str,1,300], minutes:app.Range[int,1,40320]=10):
    g=i.guild
    perm={"tempban":"ban_members","softban":"ban_members","kick":"kick_members","ban":"ban_members"}.get(action,"moderate_members")
    if (not getattr(i.user.guild_permissions,perm) or not getattr(g.me.guild_permissions,perm)
        or member.id in (i.user.id,g.owner_id,bot.user.id)
        or member.top_role>=g.me.top_role
        or (i.user.id!=g.owner_id and member.top_role>=i.user.top_role)):
        return await i.response.send_message("Check permissions and role order.",ephemeral=True)
    await i.response.defer(ephemeral=True)
    why=f"{i.user.id}: {reason}"
    if action=="kick":
        await member.kick(reason=why)
    elif action in ("tempban","softban"):
        marker=f"Sentinel-{secrets.token_hex(8)} {why}"
        expiry=int(time.time())+(minutes*60 if action=="tempban" else 60)
        key=f"expiry:{member.id}"
        save(g,key,[expiry,marker])
        try:
            await member.ban(reason=marker,delete_message_seconds=86400 if action=="softban" else 0)
        except discord.Forbidden:
            drop(g,key)
            raise
        if action=="softban":
            await release(g,key,[expiry,marker])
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
        ("Server safety","status protect logs welcome guard trust snapshot nightmode automod"),
        ("Support and voice","ticketpanel voicehub voice"),
        ("Community setup","autorole rolepanel giveaway sticky"),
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

import json, asyncio, io, html, unicodedata


def read(g,key,default=None):
    try:
        return json.loads(get(g,key,"null")) or default
    except (TypeError,ValueError):
        return default

def save(g,key,data):
    set_value(g,key,json.dumps(data))

def configured(g,key):
    return get(g,key,"0").isdigit() and int(get(g,key,"0"))>0

def drop(g,key):
    with db:
        db.execute("DELETE FROM config WHERE g=? AND k=?",(g.id,key))

def records(g,prefix):
    return db.execute("SELECT k,v FROM config WHERE g=? AND k LIKE ?",(g.id,prefix+":%")).fetchall()

async def reply(i,text):
    if i.response.is_done():
        return await i.followup.send(text,ephemeral=True)
    await i.response.send_message(text,ephemeral=True)

admin=app.check(lambda i:i.user.guild_permissions.administrator)
owner=app.check(lambda i:i.user.id==i.guild.owner_id)

@tree.command(description="Owner • tune anti-nuke and optionally remove bots added by untrusted users")
@app.guild_only()
@owner
async def guard(i:discord.Interaction,threshold:app.Range[int,2,50],seconds:app.Range[int,5,300],block_bots:bool):
    save(i.guild,"limits",[threshold,seconds])
    set_value(i.guild,"blockbots",int(block_bots))
    await reply(i,f"Threshold {threshold} in {seconds}s. Remove untrusted bot additions = {block_bots}.")
    await log(i.guild,"security",f"Owner set {threshold}/{seconds}s, bot removal {block_bots}")

@tree.command(description="Owner • exempt an actor from anti-nuke enforcement or revoke trust")
@app.guild_only()
@owner
async def trust(i:discord.Interaction,member:discord.Member,trusted:bool):
    set_value(i.guild,f"trusted:{member.id}",int(trusted))
    await reply(i,f"Trust for {member.id} = {trusted}")
    await log(i.guild,"security",f"Owner set trust for {member.id} to {trusted}")

@tree.command(description="Owner • save a text channel or recreate a deleted one by original ID")
@app.guild_only()
@owner
async def snapshot(i:discord.Interaction,action:Literal["save","restore","list"],channel:discord.TextChannel=None,original_id:str=None):
    g=i.guild
    if action=="list":
        return await reply(i,"\n".join(k.split(":")[1]+" • "+json.loads(v)["name"] for k,v in records(g,"snap"))[:1900] or "No snapshots.")
    if action=="save" and channel:
        rules=[[isinstance(t,discord.Role),t.id,*[p.value for p in o.pair()]] for t,o in channel.overwrites.items()]
        save(g,f"snap:{channel.id}",dict(name=channel.name,topic=channel.topic,nsfw=channel.nsfw,slowmode_delay=channel.slowmode_delay,category=channel.category_id,rules=rules))
        return await reply(i,f"Snapshot saved • {channel.id}")
    key=f"snap:{original_id}"
    data=read(g,key)
    if action!="restore" or not data or g.get_channel(int(original_id)):
        return await reply(i,"Select a text channel to save or provide the ID of a deleted channel.")
    await i.response.defer(ephemeral=True)
    rules={}
    for isrole,ident,a,b in data.pop("rules"):
        target=g.get_role(ident) if isrole else g.get_member(ident)
        if not target:
            return await reply(i,"Missing permission target. Restore stopped to protect privacy.")
        rules[target]=discord.PermissionOverwrite.from_pair(discord.Permissions(a),discord.Permissions(b))
    cat=g.get_channel(data.pop("category") or 0)
    async with locks[g.id]:
        if not read(g,key):
            return await reply(i,"Already restored.")
        new=await g.create_text_channel(**data,category=cat,overwrites=rules,reason="Owner snapshot restoration")
        drop(g,key)
    await reply(i,f"Restored {new.mention} with a new ID. Message history is unavailable.")

locks=defaultdict(asyncio.Lock)

@tree.command(description="Lock or restore @everyone posting in one text channel")
@app.guild_only()
@admin
async def nightmode(i:discord.Interaction,channel:discord.TextChannel,enabled:bool):
    g=i.guild
    key=f"night:{channel.id}"
    await i.response.defer(ephemeral=True)
    async with locks[g.id]:
        old=read(g,key)
        if enabled==bool(old):
            return await reply(i,"Already in that mode.")
        o=channel.overwrites_for(g.default_role)
        fields=["send_messages","send_messages_in_threads","create_public_threads","create_private_threads"]
        previous={k:getattr(o,k) for k in fields}
        if enabled:
            save(g,key,previous)
        for k in fields:
            setattr(o,k,False if enabled else old[k])
        try:
            await channel.set_permissions(g.default_role,overwrite=None if o.is_empty() else o,reason=f"Nightmode by {i.user.id}")
        except discord.Forbidden:
            if enabled:
                drop(g,key)
            raise
        if not enabled:
            drop(g,key)
    await reply(i,f"Nightmode {enabled} • explicit role and member allows may override it.")
    await log(g,"security",f"{i.user.id} • nightmode {enabled} in {channel.mention}")

@tree.command(description="Set one AutoMod filter. For words or phishing enter comma-separated terms or domains")
@app.guild_only()
@admin
async def automod(i:discord.Interaction,filter:Literal["words","phishing","caps","mentions","zalgo"],enabled:bool,entries:app.Range[str,1,1200]=None):
    values=[x.strip().casefold() for x in (entries or "").split(",") if x.strip()]
    if enabled and filter in ("words","phishing") and not values:
        return await reply(i,"Supply a comma-separated list.")
    save(i.guild,"filter:"+filter,values or True if enabled else False)
    await reply(i,f"{filter} enabled = {enabled}")

def filter_reason(m):
    s=unicodedata.normalize("NFKC",m.content)
    active=lambda k:read(m.guild,"filter:"+k)
    if any(re.search(r"(?<!\w)"+re.escape(w)+r"(?!\w)",s.casefold()) for w in active("words") or []):
        return "blocked word"
    if any(re.search(r"(?<![\w-])"+re.escape(d)+r"(?![\w-])",s.casefold()) for d in active("phishing") or []):
        return "blocked domain"
    letters=[x for x in s if x.isalpha()]
    if active("caps") and len(letters)>=12 and sum(x.isupper() for x in letters)>=.8*len(letters):
        return "caps"
    if active("mentions") and (m.mention_everyone or len(set(m.raw_mentions))+len(set(m.raw_role_mentions))>=5):
        return "mass mentions"
    if active("zalgo") and sum(bool(unicodedata.combining(x)) for x in s)>=8:
        return "combining marks"

@bot.event
async def on_raw_message_delete(payload):
    g=bot.get_guild(payload.guild_id) if payload.guild_id else None
    if g and configured(g,"messages"):
        m=payload.cached_message
        if not m or not m.author.bot:
            await log(g,"messages",f"Deleted • channel {payload.channel_id} • message {payload.message_id} • author {m.author.id if m else 'uncached'}")

async def release(g,key,data):
    target=discord.Object(id=int(key.split(":")[1]))
    try:
        ban=await g.fetch_ban(target)
        if ban.reason==data[1]:
            await g.unban(target,reason="Scheduled Sentinel release")
            await log(g,"moderation",f"Released ban • {target.id}")
    except discord.NotFound:
        pass
    if read(g,key)==data:
        drop(g,key)

class TicketForm(discord.ui.Modal,title="Open a support ticket"):
    def __init__(self,route):
        super().__init__()
        self.route=route
        for question in route["questions"]:
            self.add_item(discord.ui.TextInput(label=question,max_length=700,style=discord.TextStyle.paragraph))

    async def on_submit(self,i):
        g=i.guild
        category=g.get_channel(self.route["category"])
        staff=g.get_role(self.route["staff"])
        if not category or not staff or staff.is_default() or public_role(g,staff):
            return await reply(i,"This support route is unavailable.")
        await i.response.defer(ephemeral=True)
        async with locks[g.id]:
            for k,v in records(g,"ticket"):
                if json.loads(v)["user"]==i.user.id and g.get_channel(int(k.split(":")[1])):
                    return await reply(i,"You already have an open ticket.")
            allow=discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True)
            c=await g.create_text_channel(f"ticket-{i.user.id}",category=category,overwrites={
                g.default_role:discord.PermissionOverwrite(view_channel=False),i.user:allow,staff:allow,g.me:allow})
            save(g,f"ticket:{c.id}",dict(user=i.user.id,staff=staff.id,claim=None))
        await reply(i,f"Opened {c.mention}")
        panel=discord.Embed(title="Support request",description=i.user.mention,color=0x5865F2)
        for item in self.children:
            panel.add_field(name=item.label,value=item.value,inline=False)
        await c.send(embed=panel,view=buttons("claim","close"))

    async def on_error(self,i,error):
        await reply(i,"Could not complete the ticket. Check the support category and bot permissions.")

async def handle_ticket(i,closing):
    g=i.guild
    key=f"ticket:{i.channel_id}"
    await i.response.defer(ephemeral=True)
    async with locks[g.id]:
        t=read(g,key)
        if not t or not (i.user.guild_permissions.administrator or g.get_role(t["staff"]) in i.user.roles):
            return await reply(i,"Ticket staff only.")
        if not closing:
            if t["claim"]:
                return await reply(i,f"Already claimed by {t['claim']}.")
            t["claim"]=i.user.id
            save(g,key,t)
            await i.channel.send(f"Claimed by {i.user.mention}")
            return await reply(i,"Claimed.")
        if t["claim"] not in (None,i.user.id) and not i.user.guild_permissions.administrator:
            return await reply(i,"Only the assigned staff member or an administrator can close this ticket.")
        c=i.channel
        user=g.get_member(t["user"])
        if user:
            await c.set_permissions(user,view_channel=False)
        if c.permissions_for(g.default_role).view_channel or (user and c.permissions_for(user).view_channel):
            return await reply(i,"Channel still visible to requester or everyone. Check permissions before archiving.")
        rows=[]
        async for m in c.history(limit=None,oldest_first=True):
            fields=[f"{m.created_at.isoformat()} • {m.author} ({m.author.id})",m.content]
            fields.extend(a.filename for a in m.attachments)
            for e in m.embeds:
                fields.extend(f"{f.name}: {f.value}" for f in e.fields)
            rows.append("<p>"+html.escape("\n".join(fields))+"</p>")
        body='<!doctype html><meta charset="utf-8"><title>Ticket</title><style>p{white-space:pre-wrap;font:16px monospace}</style>'+"".join(rows)
        data=body.encode()
        if len(data)>g.filesize_limit:
            return await reply(i,"Transcript exceeds upload limit. Ticket retained for staff review.")
        await c.send(f"Closed by {i.user.mention}",file=discord.File(io.BytesIO(data),filename=f"ticket-{c.id}.html"))
        drop(g,key)
        await reply(i,"Closed. Transcript saved here for staff.")

class Controls(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    async def on_error(self,i,error,item):
        await reply(i,"Action failed. Check permissions and panel settings.")

    @discord.ui.button(label="Open ticket",custom_id="sentinel:open",style=discord.ButtonStyle.primary)
    async def open_ticket(self,i,button):
        route=read(i.guild,f"route:{i.message.id}")
        if route:
            await i.response.send_modal(TicketForm(route))
        else:
            await reply(i,"Panel expired.")

    @discord.ui.button(label="Claim",custom_id="sentinel:claim",style=discord.ButtonStyle.success)
    async def claim(self,i,button):
        await handle_ticket(i,False)

    @discord.ui.button(label="Close & archive",custom_id="sentinel:close",style=discord.ButtonStyle.danger)
    async def close(self,i,button):
        await handle_ticket(i,True)

    @discord.ui.button(label="Toggle role",custom_id="sentinel:role")
    async def role(self,i,button):
        await i.response.defer(ephemeral=True)
        role=i.guild.get_role(int(get(i.guild,f"button:{i.message.id}","0")))
        await reply(i,await change_role(i.user,role,None))

    @discord.ui.button(label="Enter giveaway",custom_id="sentinel:enter",style=discord.ButtonStyle.success)
    async def enter(self,i,button):
        key=f"draw:{i.message.id}"
        data=read(i.guild,key)
        if not data or data["end"]<=time.time():
            return await reply(i,"Entries are closed.")
        with db:
            db.execute("INSERT OR IGNORE INTO entries VALUES(?,?)",(i.message.id,i.user.id))
        await reply(i,"Entry confirmed. One entry per member.")

def buttons(*names):
    v=Controls()
    for item in list(v.children):
        if item.custom_id.split(":")[1] not in names:
            v.remove_item(item)
    return v

@tree.command(description="Post a private support intake panel here with up to four questions separated by |")
@app.guild_only()
@admin
async def ticketpanel(i:discord.Interaction,category:discord.CategoryChannel,staff:discord.Role,title:app.Range[str,1,100]="Contact support",questions:app.Range[str,1,200]="How can we help?"):
    items=choices(questions)
    if not 1<=len(items)<=4 or any(len(q)>45 for q in items) or staff.is_default() or public_role(i.guild,staff):
        return await reply(i,"Choose a dedicated staff role and 1–4 questions of up to 45 characters each.")
    await i.response.defer(ephemeral=True)
    msg=await i.channel.send(embed=discord.Embed(title=title,description="Open a private channel with our staff.",color=0x5865F2),view=buttons("open"))
    save(i.guild,f"route:{msg.id}",dict(category=category.id,staff=staff.id,questions=items))
    set_value(i.guild,f"staff:{staff.id}",1)
    await reply(i,"Panel posted.")

def public_role(g,r):
    return str(r.id)==get(g,"autorole","0") or any(v==str(r.id) for p in ("button","reaction") for _,v in records(g,p))

def safe_role(r):
    return bool(r and r.is_assignable() and not r.is_default() and not r.permissions.value and
                not configured(r.guild,f"staff:{r.id}") and
                not any(c.overwrites_for(r).pair()[0].value for c in r.guild.channels))

async def change_role(member,role,add):
    if not safe_role(role):
        return "Role unavailable. Use a cosmetic role without permissions."
    if add is None:
        add=role not in member.roles
    await (member.add_roles if add else member.remove_roles)(role,reason="Self-assigned role")
    return "Role added." if add else "Role removed."

@tree.command(description="Choose a cosmetic role for new members or omit it to disable")
@app.guild_only()
@admin
async def autorole(i:discord.Interaction,role:discord.Role=None):
    if role and not safe_role(role):
        return await reply(i,"Choose a cosmetic role below the bot without permissions or channel grants.")
    set_value(i.guild,"autorole",role.id if role else 0)
    await reply(i,"Join role updated.")

@tree.command(description="Post a cosmetic self-role button or a ✅ reaction role")
@app.guild_only()
@admin
async def rolepanel(i:discord.Interaction,role:discord.Role,style:Literal["button","reaction"]):
    if not safe_role(role):
        return await reply(i,"Only cosmetic roles below the bot without permissions or channel grants are supported.")
    await i.response.defer(ephemeral=True)
    msg=await i.channel.send(f"Choose {role.mention} • "+("react with ✅" if style=="reaction" else "press to add or remove"),view=buttons("role") if style=="button" else None)
    set_value(i.guild,f"{style}:{msg.id}",role.id)
    if style=="reaction":
        await msg.add_reaction("✅")
    await reply(i,"Posted.")

async def reaction(p,add):
    g=bot.get_guild(p.guild_id)
    if not g or str(p.emoji)!="✅":
        return
    member=g.get_member(p.user_id)
    role=g.get_role(int(get(g,f"reaction:{p.message_id}","0")))
    if member and not member.bot and role:
        await change_role(member,role,add)

@bot.event
async def on_raw_reaction_add(payload):
    await reaction(payload,True)

@bot.event
async def on_raw_reaction_remove(payload):
    await reaction(payload,False)

db.execute("CREATE TABLE IF NOT EXISTS entries(message INTEGER,member INTEGER,PRIMARY KEY(message,member))")

@tree.command(description="Start a free community giveaway with one winner")
@app.guild_only()
@admin
async def giveaway(i:discord.Interaction,prize:app.Range[str,1,150],minutes:app.Range[int,1,43200]):
    end=int(time.time())+minutes*60
    await i.response.defer(ephemeral=True)
    msg=await i.channel.send(f"🎁 **{discord.utils.escape_markdown(prize)}** • Ends <t:{end}:R>",view=buttons("enter"))
    save(i.guild,f"draw:{msg.id}",dict(end=end,channel=i.channel.id,prize=prize))
    await reply(i,"Giveaway started.")

async def finish(g,key,data):
    mid=int(key.split(":")[1])
    c=g.get_channel_or_thread(data["channel"])
    if c:
        if "winner" not in data:
            pool=[uid for uid, in db.execute("SELECT member FROM entries WHERE message=?",(mid,)) if g.get_member(uid)]
            data["winner"]=secrets.choice(pool) if pool else None
            save(g,key,data)
        winner=data["winner"]
        result=f"Winner <@{winner}>" if winner else "No eligible entries."
        try:
            await c.get_partial_message(mid).edit(content=f"🎁 {discord.utils.escape_markdown(data['prize'])} • {result}",view=None,allowed_mentions=discord.AllowedMentions.none())
        except discord.NotFound:
            pass
    with db:
        db.execute("DELETE FROM entries WHERE message=?",(mid,))
    drop(g,key)

@tree.command(description="Set a repeating notice in this channel or omit text to remove")
@app.guild_only()
@admin
async def sticky(i:discord.Interaction,text:app.Range[str,1,1500]=None):
    await i.response.defer(ephemeral=True)
    await bump(i.channel,text,True)
    await reply(i,"Sticky notice updated.")

async def bump(c,text=None,replace=False):
    key=f"sticky:{c.id}"
    if not replace and not read(c.guild,key):
        return
    async with locks[c.id]:
        old=read(c.guild,key,{})
        if not replace:
            if not old or time.time()-old["at"]<20:
                return
            text=old["body"]
        if old:
            try:
                await c.get_partial_message(old["id"]).delete()
            except discord.NotFound:
                pass
        if text:
            msg=await c.send(text)
            save(c.guild,key,dict(id=msg.id,at=time.time(),body=text))
        else:
            drop(c.guild,key)

@tree.command(description="Select a join-to-create lobby or omit it to disable")
@app.guild_only()
@admin
async def voicehub(i:discord.Interaction,lobby:discord.VoiceChannel=None):
    if lobby and configured(i.guild,f"room:{lobby.id}"):
        return await reply(i,"Choose a permanent lobby.")
    set_value(i.guild,"hub",lobby.id if lobby else 0)
    await reply(i,"Voice lobby updated.")

async def cleanup_room(g,c):
    key=f"room:{c.id}"
    if configured(g,key) and not c.members:
        try:
            await c.delete(reason="Empty temporary voice room")
        except discord.NotFound:
            pass
        drop(g,key)

@bot.event
async def on_voice_state_update(member,before,after):
    if before.channel==after.channel:
        return
    g=member.guild
    async with locks[("voice",g.id)]:
        if before.channel:
            await cleanup_room(g,before.channel)
        c=after.channel
        if not c or member.bot or get(g,"hub","0")!=str(c.id):
            return
        if not member.voice or member.voice.channel!=c:
            return
        rules=c.overwrites
        mine=c.overwrites_for(member)
        mine.view_channel=mine.connect=True
        rules[member]=mine
        room=await g.create_voice_channel(f"{member.display_name}'s room",category=c.category,overwrites=rules,reason="VoiceMaster")
        set_value(g,f"room:{room.id}",member.id)
        if member.voice and member.voice.channel==c:
            await member.move_to(room)

@tree.command(description="Customize your current temporary voice room")
@app.guild_only()
async def voice(i:discord.Interaction,name:app.Range[str,1,80]=None,limit:app.Range[int,0,99]=None,locked:bool=None,hidden:bool=None,bitrate_kbps:app.Range[int,8,384]=None,member:discord.Member=None,access:Literal["allow","deny","reset"]=None):
    g=i.guild
    c=i.user.voice.channel if i.user.voice else None
    if not c or get(g,f"room:{c.id}","0")!=str(i.user.id):
        return await reply(i,"Join your temporary room first.")
    lobby=g.get_channel(int(get(g,"hub","0")))
    if not isinstance(lobby,discord.VoiceChannel):
        return await reply(i,"Lobby no longer configured.")
    if bitrate_kbps and bitrate_kbps*1000>g.bitrate_limit:
        return await reply(i,f"Maximum {g.bitrate_limit//1000} kbps.")
    if bool(member)!=bool(access) or member and (member.bot or member.id==i.user.id or member.guild_permissions.manage_channels or member.id==g.owner_id):
        return await reply(i,"Choose another regular member and an access option.")
    if member and access=="reset" and not lobby.permissions_for(member).view_channel:
        return await reply(i,"Keep the lobby access restriction in place.")
    if member and access=="allow":
        p=lobby.permissions_for(member)
        if not p.view_channel or not p.connect:
            return await reply(i,"That member cannot join the lobby.")
    await i.response.defer(ephemeral=True)
    changes={}
    if name:
        changes["name"]=name
    if limit is not None:
        changes["user_limit"]=limit
    if bitrate_kbps:
        changes["bitrate"]=bitrate_kbps*1000
    if locked is not None or hidden is not None:
        rules=c.overwrites
        for target in set(rules)|{g.default_role}:
            if target==i.user or target==g.me:
                continue
            o=c.overwrites_for(target)
            baseline=lobby.overwrites_for(target)
            for value,field in [(locked,"connect"),(hidden,"view_channel")]:
                if value is False:
                    setattr(o,field,getattr(baseline,field))
                elif value and target==g.default_role:
                    setattr(o,field,False)
                elif value and getattr(o,field) is True:
                    setattr(o,field,None)
            rules[target]=o
        changes["overwrites"]=rules
    if changes:
        await c.edit(**changes)
    if member:
        o=lobby.overwrites_for(member)
        if access!="reset":
            o.view_channel=o.connect=access=="allow"
        else:
            for field in ("view_channel","connect"):
                if getattr(o,field) is True and getattr(c.overwrites_for(g.default_role),field) is False:
                    setattr(o,field,None)
        await c.set_permissions(member,overwrite=None if o.is_empty() else o)
    await reply(i,"Room updated. Locks affect future joins. Apply individual allows after locking.")

@tasks.loop(seconds=30)
async def housekeeping():
    if not bot.is_ready():
        return
    for g in bot.guilds:
        if g.unavailable:
            continue
        for prefix in ("expiry","draw","room"):
            for key,raw in records(g,prefix):
                try:
                    data=json.loads(raw)
                    if prefix=="expiry" and data[0]<=time.time():
                        await release(g,key,data)
                    elif prefix=="draw" and data["end"]<=time.time():
                        await finish(g,key,data)
                    elif prefix=="room":
                        async with locks[("voice",g.id)]:
                            channel=g.get_channel(int(key.split(":")[1]))
                            if channel:
                                await cleanup_room(g,channel)
                            else:
                                drop(g,key)
                except Exception:
                    logging.exception("Scheduled action failed for %s",key)

if __name__=="__main__":
    bot.run(os.environ["DISCORD_TOKEN"])

