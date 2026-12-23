import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from types import SimpleNamespace
import discord
import bot

class Rules(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        bot.windows.clear()

    def test_links(self):
        for text in ["discord.gg/example", "https://example.org", "visit www.example.com"]:
            self.assertTrue(bot.link.search(text))
        self.assertFalse(bot.link.search("Hello everyone!"))

    def test_windows(self):
        for n in range(5):
            self.assertFalse(bot.burst("A",6,5,n))
        self.assertFalse(bot.burst("B",6,5,4))
        self.assertFalse(bot.burst("A",6,5,5))
        self.assertTrue(bot.burst("A",6,5,5.1))

    @patch("bot.log",new_callable=AsyncMock)
    @patch("bot.get",return_value="on")
    async def test_spam(self,config,log):
        m=MagicMock()
        m.author=MagicMock(spec=discord.Member)
        m.author.bot=False
        m.author.guild_permissions.manage_messages=False
        m.author.is_timed_out.return_value=False
        m.content="hi"
        m.delete=AsyncMock()
        for _ in range(6):
            await bot.inspect_message(m)
        m.delete.assert_awaited_once()
        m.author.timeout.assert_awaited_once()

    @patch("bot.bot",SimpleNamespace(user=SimpleNamespace(id=1)))
    @patch("bot.log",new_callable=AsyncMock)
    @patch("bot.get",return_value="on")
    async def test_alert(self,config,log):
        e=MagicMock()
        e.action.name="channel_delete"
        e.user_id=2
        for _ in range(3):
            await bot.on_audit_log_entry_create(e)
        self.assertIn("ALERT",log.call_args.args[-1])
        e.guild.fetch_member.assert_not_called()

class Commands(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.i=MagicMock()
        self.i.guild.id=123
        self.i.guild.owner_id=1
        self.i.user.id=2
        self.i.user.top_role=5
        self.i.response.send_message=AsyncMock()
        self.i.response.defer=AsyncMock()
        self.i.followup.send=AsyncMock()
        self.target=SimpleNamespace(id=3,top_role=4,bot=False,send=AsyncMock())

    def test_schema(self):
        names={c.to_dict(bot.tree)["name"] for c in bot.tree.get_commands()}
        self.assertTrue({"guard","trust","snapshot","nightmode","ticketpanel","voice","voicehub","automod","giveaway","rolepanel","sticky","autorole"}<=names)
        self.assertTrue({"help","welcome","warn","poll","purge"}<=names)

    def test_hierarchy(self):
        self.assertTrue(bot.can_warn(self.i.guild,self.i.user,self.target))
        self.target.top_role=5
        self.assertFalse(bot.can_warn(self.i.guild,self.i.user,self.target))
        self.target.id=1
        self.target.top_role=0
        self.assertFalse(bot.can_warn(self.i.guild,self.i.user,self.target))

    @patch("bot.log",new_callable=AsyncMock)
    async def test_warning_scope(self,log):
        db=bot.sqlite3.connect(":memory:")
        bot.db.backup(db)
        with patch.object(bot,"db",db):
            db.execute("DELETE FROM warnings")
            await bot.warn.callback(self.i,self.target,"Test reason")
            number=db.execute("SELECT id FROM warnings").fetchone()[0]
            self.i.guild.id=456
            await bot.clearwarning.callback(self.i,number)
            self.assertEqual(db.execute("SELECT count(*) FROM warnings").fetchone()[0],1)
            self.i.guild.id=123
            await bot.clearwarning.callback(self.i,number)
            self.assertEqual(db.execute("SELECT count(*) FROM warnings").fetchone()[0],0)
        db.close()

    async def test_ballot(self):
        self.i.channel.send=AsyncMock()
        await bot.poll.callback(self.i,"Which day?","Sat | Sun | Sat ||")
        ballot=self.i.channel.send.await_args.kwargs["poll"]
        self.assertEqual([x.text for x in ballot.answers],["Sat","Sun"])

    @patch("bot.log",new_callable=AsyncMock)
    async def test_pins(self,log):
        self.i.channel.purge=AsyncMock(return_value=[])
        await bot.purge.callback(self.i,5)
        check=self.i.channel.purge.await_args.kwargs["check"]
        self.assertFalse(check(SimpleNamespace(pinned=True)))
        self.assertTrue(check(SimpleNamespace(pinned=False)))

class Panel(unittest.IsolatedAsyncioTestCase):
    @patch("bot.get",side_effect=lambda g,k,*a:"on" if k=="antinuke" else "0")
    async def test_panel(self,get):
        g=MagicMock()
        g.icon=None
        g.me.guild_permissions.view_audit_log=True
        m=MagicMock(guild=g,content="AntiNuke Settings",mention_everyone=False)
        m.author.bot=False
        m.channel.send=AsyncMock()
        with patch("bot.inspect_message",new_callable=AsyncMock):
            await bot.on_message(m)
        embed=m.channel.send.await_args.kwargs["embed"]
        self.assertIn("24 / 24",embed.description)
        self.assertEqual(len(embed.fields[0].value.splitlines()),24)
        self.assertLess(len(embed.fields[0].value),1024)
        i=MagicMock(guild=g)
        i.response.send_message=AsyncMock()
        await bot.settings.callback(i)
        self.assertEqual(i.response.send_message.await_args.kwargs["embed"].description,embed.description)
        g.me.guild_permissions.view_audit_log=False
        self.assertIn("1 / 24",bot.security_panel(g).description)
        get.side_effect=lambda g,k,*a:"off" if k=="antinuke" else "0"
        self.assertIn("0 / 24",bot.security_panel(g).description)

    @patch("bot.bot",SimpleNamespace(user=SimpleNamespace(id=1)))
    @patch("bot.log",new_callable=AsyncMock)
    @patch("bot.get",return_value="kick")
    async def test_monitor_only(self,get,log):
        e=MagicMock()
        e.action=discord.AuditLogAction.role_update
        e.user_id=2
        for _ in range(3):
            await bot.on_audit_log_entry_create(e)
        self.assertEqual(log.await_count,3)
        e.guild.fetch_member.assert_not_called()

class Expansion(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.conn=bot.sqlite3.connect(":memory:")
        bot.db.backup(self.conn)
        self.dbpatch=patch.object(bot,"db",self.conn)
        self.dbpatch.start()
        self.addCleanup(self.conn.close)
        self.addCleanup(self.dbpatch.stop)
        self.g=MagicMock(id=204)
        self.g.owner_id=42
        self.m=SimpleNamespace(guild=self.g,content="",raw_mentions=[],raw_role_mentions=[],mention_everyone=False)

    async def test_filters(self):
        for key,value,txt in [("words",["bad"],"Bad!"),("phishing",["fake.example"],"https://fake.example/x"),("caps",True,"LOUD MESSAGE HERE"),("zalgo",True,"x"+"\u0301"*10),("mentions",True,"ping")]:
            self.m.content=txt
            self.m.mention_everyone=key=="mentions"
            self.assertIsNone(bot.filter_reason(self.m))
            bot.save(self.g,"filter:"+key,value)
            self.assertIsNotNone(bot.filter_reason(self.m))
            bot.drop(self.g,"filter:"+key)

    async def test_controls(self):
        self.assertTrue(bot.Controls().is_persistent())
        self.assertEqual(len(bot.buttons("claim","close").children),2)
        self.assertEqual(len(bot.TicketForm({"questions":["Why?","When?"]}).children),2)
        self.assertTrue(bot.intents.voice_states and bot.intents.guild_reactions)
        self.assertEqual(len(bot.tree.get_commands()),33)

    async def test_night_restore(self):
        c=MagicMock(id=501)
        c.mention="test"
        c.set_permissions=AsyncMock()
        o=discord.PermissionOverwrite(view_channel=True,send_messages=None,create_private_threads=True)
        c.overwrites_for.return_value=o
        i=MagicMock(guild=self.g)
        i.response.defer=AsyncMock()
        i.followup.send=AsyncMock()
        with patch("bot.log",new_callable=AsyncMock):
            await bot.nightmode.callback(i,c,True)
            self.assertFalse(o.send_messages)
            await bot.nightmode.callback(i,c,False)
            self.assertIsNone(o.send_messages)
            self.assertTrue(o.create_private_threads and o.view_channel)

    async def test_new_ban_not_removed(self):
        self.g.fetch_ban=AsyncMock(return_value=SimpleNamespace(reason="new case"))
        self.g.unban=AsyncMock()
        await bot.release(self.g,"expiry:22",[12,"old case"])
        self.g.unban.assert_not_called()

    async def test_roles(self):
        r=MagicMock(guild=self.g,id=555)
        r.is_default.return_value=False
        r.is_assignable.return_value=True
        r.permissions.value=0
        self.assertTrue(bot.safe_role(r))
        r.permissions.value=8
        self.assertFalse(bot.safe_role(r))
        r.permissions.value=0
        bot.set_value(self.g,"staff:555",1)
        self.assertFalse(bot.safe_role(r))

    async def test_room_cleanup(self):
        c=MagicMock(id=42,members=[self.m])
        c.delete=AsyncMock()
        bot.set_value(self.g,"room:42",22)
        await bot.cleanup_room(self.g,c)
        c.delete.assert_not_called()
        c.members=[]
        await bot.cleanup_room(self.g,c)
        c.delete.assert_awaited_once()
        self.assertFalse(bot.configured(self.g,"room:42"))

    @patch("bot.bot",SimpleNamespace(user=SimpleNamespace(id=1)))
    @patch("bot.log",new_callable=AsyncMock)
    async def test_trusted(self,log):
        e=MagicMock(guild=self.g,user_id=72,action=discord.AuditLogAction.bot_add)
        bot.set_value(self.g,"trusted:72",1)
        bot.set_value(self.g,"blockbots",1)
        await bot.on_audit_log_entry_create(e)
        self.g.fetch_member.assert_not_called()
        self.assertIn("trusted",log.await_args.args[-1])
