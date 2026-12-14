import unittest
from types import SimpleNamespace

import discord

from nexus.antinuke import ACTION_POLICIES, NukeRateTracker
from nexus.config import DEFAULTS
from nexus.ui import AntiNukePanel, GlobalWhitelistPanel, WhitelistPanel


class NukeRateTrackerTests(unittest.TestCase):
    def test_triggers_at_threshold_and_respects_window(self) -> None:
        tracker = NukeRateTracker()
        self.assertFalse(tracker.record(1, 2, "deletes", 1, 10, 3))
        self.assertFalse(tracker.record(1, 2, "deletes", 2, 10, 3))
        self.assertTrue(tracker.record(1, 2, "deletes", 3, 10, 3))
        self.assertFalse(tracker.record(1, 2, "deletes", 4, 10, 3))

    def test_old_events_expire_and_actors_are_isolated(self) -> None:
        tracker = NukeRateTracker()
        self.assertFalse(tracker.record(1, 2, "deletes", 1, 10, 2))
        self.assertFalse(tracker.record(1, 2, "deletes", 12, 10, 2))
        self.assertFalse(tracker.record(1, 3, "deletes", 13, 10, 2))


class AntiNukePanelTests(unittest.TestCase):
    def test_panel_exposes_modes_categories_and_whitelist(self) -> None:
        bot = SimpleNamespace(config_store=_ConfigStub())

        panel = AntiNukePanel(bot, 1)
        whitelist = WhitelistPanel(bot)

        self.assertTrue(any(item.label == "Editar límites" for item in panel.children))
        self.assertTrue(any(item.label == "Personas y roles permitidos" for item in panel.children))
        self.assertEqual(len(whitelist.children), 5)
        self.assertEqual(len(GlobalWhitelistPanel(bot).children), 2)
        self.assertEqual(
            ACTION_POLICIES[discord.AuditLogAction.channel_delete],
            ("canales", "deletes"),
        )
        self.assertEqual(
            ACTION_POLICIES[discord.AuditLogAction.kick],
            ("expulsiones", "member_remove"),
        )


class _ConfigStub:
    def get(self, guild_id: int, feature: str) -> dict:
        return {**DEFAULTS[feature]}


if __name__ == "__main__":
    unittest.main()
