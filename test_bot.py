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
