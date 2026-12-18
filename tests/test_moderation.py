import unittest
from types import SimpleNamespace

from nexus.moderation import (
    ModerationCommands,
    ModerationConfirmation,
    _bot_can_act,
)


class ModerationSafetyTests(unittest.TestCase):
    def test_target_must_be_below_moderator_and_bot(self) -> None:
        guild = SimpleNamespace(
            owner_id=1,
            me=SimpleNamespace(id=99, top_role=_Role(10)),
        )
        moderator = SimpleNamespace(id=2, top_role=_Role(5))

        self.assertTrue(
            ModerationCommands._valid_target(guild, moderator, _member(3, 4))
        )
        self.assertFalse(
            ModerationCommands._valid_target(guild, moderator, _member(4, 5))
        )
        self.assertFalse(
            ModerationCommands._valid_target(guild, moderator, _member(5, 10))
        )

    def test_purge_requires_channel_scoped_permissions(self) -> None:
        bot_member = SimpleNamespace(guild_permissions=SimpleNamespace())
        channel = SimpleNamespace(
            permissions_for=lambda _: SimpleNamespace(
                view_channel=True,
                manage_messages=True,
                read_message_history=True,
            )
        )

        self.assertTrue(_bot_can_act("purge", bot_member, channel))
        channel.permissions_for = lambda _: SimpleNamespace(
            view_channel=False,
            manage_messages=True,
            read_message_history=True,
        )
        self.assertFalse(_bot_can_act("purge", bot_member, channel))

    def test_moderation_commands_are_registered(self) -> None:
        names = {command.name for command in ModerationCommands.__cog_app_commands__}

        self.assertEqual(names, {"ban", "kick", "mute", "purge"})

    def test_confirmation_panel_has_confirm_and_cancel_controls(self) -> None:
        panel = ModerationConfirmation(
            moderator_id=2,
            action="ban",
            reason="Prueba",
        )

        self.assertEqual(
            {button.label for button in panel.children}, {"Confirmar", "Cancelar"}
        )


def _member(member_id: int, role_position: int):
    return SimpleNamespace(id=member_id, top_role=_Role(role_position))


class _Role:
    def __init__(self, position: int) -> None:
        self.position = position

    def __ge__(self, other: "_Role") -> bool:
        return self.position >= other.position

    def __lt__(self, other: "_Role") -> bool:
        return self.position < other.position


if __name__ == "__main__":
    unittest.main()
