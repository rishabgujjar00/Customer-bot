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
        self.assertEqual(len(names),21)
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
