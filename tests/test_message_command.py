import unittest
from types import SimpleNamespace

from nexus.message_command import (
    MESSAGE_MAX_LENGTH,
    MessageCommand,
    MessageDraftModal,
    MessagePreviewView,
    UpdatesCommand,
    UpdatesPreviewView,
    can_manage_messages,
    parse_message_id,
    update_embed_text_length,
)


class MessageCommandTests(unittest.TestCase):
    def test_slash_command_is_registered_and_requires_manage_messages(self) -> None:
        command = MessageCommand.__cog_app_commands__[0]

        self.assertEqual(command.name, "mensaje")
        self.assertTrue(command.default_permissions.manage_messages)
        self.assertIn("mensaje_id", {parameter.name for parameter in command.parameters})

    def test_message_id_accepts_snowflakes_and_discord_links(self) -> None:
        snowflake = "123456789012345678"
        self.assertEqual(parse_message_id(snowflake), int(snowflake))
        self.assertEqual(
            parse_message_id(f"https://discord.com/channels/1/2/{snowflake}"),
            int(snowflake),
        )
        self.assertIsNone(parse_message_id("not-a-message"))

    def test_administrators_can_use_commands_without_explicit_manage_messages(self) -> None:
        self.assertTrue(
            can_manage_messages(
                SimpleNamespace(
                    guild_permissions=SimpleNamespace(
                        administrator=True, manage_messages=False
                    )
                )
            )
        )
        self.assertTrue(
            can_manage_messages(
                SimpleNamespace(
                    guild_permissions=SimpleNamespace(
                        administrator=False, manage_messages=True
                    )
                )
            )
        )
        self.assertFalse(
            can_manage_messages(
                SimpleNamespace(
                    guild_permissions=SimpleNamespace(
                        administrator=False, manage_messages=False
                    )
                )
            )
        )

    def test_modal_limits_message_length_and_preview_has_confirmation_controls(self) -> None:
        modal = MessageDraftModal()
        field = modal.children[0]
        preview = MessagePreviewView(
            author_id=123,
            channel=None,
            content="Hola",
        )

        self.assertEqual(field.max_length, MESSAGE_MAX_LENGTH)
        self.assertEqual(
            {button.label for button in preview.children},
            {"Publicar mensaje", "Cancelar"},
        )

    def test_edit_preview_allows_saving_edits_or_sending_a_copy(self) -> None:
        preview = MessagePreviewView(
            author_id=123,
            channel=None,
            content="Editado",
            message_id=456,
        )

        self.assertEqual(
            {button.label for button in preview.children},
            {"Guardar cambios", "Enviar como nuevo", "Cancelar"},
        )

    def test_updates_command_and_preview_embed_optional_fields(self) -> None:
        command = UpdatesCommand.__cog_app_commands__[0]
        preview = UpdatesPreviewView(
            author_id=123,
            channel=None,
            content="Texto",
            title="Título",
            description="Descripción",
            footer="Pie",
        )

        self.assertEqual(command.name, "updates")
        self.assertEqual(preview.embed.title, "Título")
        self.assertEqual(preview.embed.description, "Descripción")
        self.assertEqual(preview.embed.footer.text, "Pie")
        self.assertEqual(update_embed_text_length("T", "D", "P"), 3)
        self.assertGreater(
            update_embed_text_length("T" * 256, "D" * 4096, "P" * 2048),
            6000,
        )


if __name__ == "__main__":
    unittest.main()
