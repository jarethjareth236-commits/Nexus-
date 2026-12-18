import unittest

from nexus.message_command import (
    MESSAGE_MAX_LENGTH,
    MessageCommand,
    MessageDraftModal,
    MessagePreviewView,
)


class MessageCommandTests(unittest.TestCase):
    def test_slash_command_is_registered_and_requires_manage_messages(self) -> None:
        command = MessageCommand.__cog_app_commands__[0]

        self.assertEqual(command.name, "mensaje")
        self.assertTrue(command.default_permissions.manage_messages)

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


if __name__ == "__main__":
    unittest.main()
