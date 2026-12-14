import asyncio
import unittest
from types import SimpleNamespace

from nexus.audit import AuditLogEvents
from nexus.config import DEFAULTS
from nexus.ui import LogCategorySelect, LogChannelSelect, SecurityPanel


class AuditLogEventTests(unittest.TestCase):
    def test_message_edit_log_contains_metadata_not_message_text(self) -> None:
        bot = _AuditBot()
        cog = AuditLogEvents(bot)
        guild = SimpleNamespace(id=1)
        before = SimpleNamespace(content="private original text")
        after = SimpleNamespace(
            content="private edited text",
            guild=guild,
            author=SimpleNamespace(mention="<@123>"),
            channel=SimpleNamespace(mention="<#456>"),
            id=789,
        )

        asyncio.run(cog.on_message_edit(before, after))

        self.assertEqual(bot.record["category"], "mensajes")
        self.assertIn("<@123>", bot.record["description"])
        self.assertIn("<#456>", bot.record["description"])
        self.assertNotIn("private", str(bot.record))


class SecurityPanelTests(unittest.TestCase):
    def test_log_panel_offers_channel_creation_and_event_categories(self) -> None:
        bot = SimpleNamespace(config_store=_ConfigStub())

        view = SecurityPanel(bot, "registros", guild_id=1)

        self.assertTrue(any(type(item).__name__ == "LogChannelSelect" for item in view.children))
        category_select = next(
            item for item in view.children if isinstance(item, LogCategorySelect)
        )
        self.assertEqual(len(category_select.options), 8)
        self.assertTrue(any(item.label == "Crear canal privado" for item in view.children))

    def test_other_security_panels_only_offer_their_own_controls(self) -> None:
        bot = SimpleNamespace(config_store=_ConfigStub())

        for feature in ("antispam", "antiraid", "enlaces", "menciones"):
            with self.subTest(feature=feature):
                view = SecurityPanel(bot, feature, guild_id=1)
                self.assertEqual(len(view.children), 2)
                self.assertFalse(any(isinstance(item, LogChannelSelect) for item in view.children))


class _AuditBot:
    def __init__(self) -> None:
        self.record = None

    async def _send_audit(self, guild, **record) -> None:
        self.record = record

    def get_guild(self, guild_id: int):
        return None


class _ConfigStub:
    def get(self, guild_id: int, feature: str) -> dict:
        return {**DEFAULTS[feature]}


if __name__ == "__main__":
    unittest.main()
