import logging

import discord
from discord import app_commands
from discord.ext import commands

logger = logging.getLogger(__name__)
MESSAGE_MAX_LENGTH = 1900


class MessagePreviewView(discord.ui.View):
    def __init__(
        self,
        *,
        author_id: int,
        channel: discord.TextChannel | discord.Thread,
        content: str,
    ) -> None:
        super().__init__(timeout=180)
        self.author_id = author_id
        self.channel = channel
        self.content = content

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.author_id:
            return True
        await interaction.response.send_message(
            "Solo quien redactó el mensaje puede publicarlo.", ephemeral=True
        )
        return False

    @discord.ui.button(label="Publicar mensaje", style=discord.ButtonStyle.success)
    async def publish(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        member = interaction.user
        if (
            interaction.guild is None
            or not isinstance(member, discord.Member)
            or not member.guild_permissions.manage_messages
        ):
            await interaction.response.send_message(
                "Necesitas el permiso Gestionar mensajes para publicar con este comando.",
                ephemeral=True,
            )
            return

        bot_member = interaction.guild.me
        if bot_member is None:
            await interaction.response.send_message(
                "No pude verificar los permisos del bot.", ephemeral=True
            )
            return

        permissions = self.channel.permissions_for(bot_member)
        can_send = (
            permissions.send_messages_in_threads
            if isinstance(self.channel, discord.Thread)
            else permissions.send_messages
        )
        if not permissions.view_channel or not can_send:
            await interaction.response.send_message(
                "Me falta permiso para ver el canal y enviar mensajes allí.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True)
        try:
            await self.channel.send(
                self.content,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.Forbidden:
            logger.warning(
                "Discord denegó el envío de /mensaje en el canal %s",
                self.channel.id,
            )
            await interaction.followup.send(
                "Discord denegó el envío. Revisa los permisos del canal.",
                ephemeral=True,
            )
            return
        except discord.HTTPException:
            logger.exception(
                "No se pudo enviar el mensaje en el canal %s", self.channel.id
            )
            await interaction.followup.send(
                "No se pudo publicar el mensaje. Inténtalo de nuevo más tarde.",
                ephemeral=True,
            )
            return

        self.disable_all_items()
        try:
            await interaction.edit_original_response(view=self)
        except discord.HTTPException:
            logger.warning("No se pudo cerrar el panel de vista previa de /mensaje")
        await interaction.followup.send(
            "Mensaje publicado.",
            ephemeral=True,
        )

    @discord.ui.button(label="Cancelar", style=discord.ButtonStyle.secondary)
    async def cancel(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        self.disable_all_items()
        await interaction.response.edit_message(
            content="Publicación cancelada.", embed=None, view=self
        )


class MessageDraftModal(discord.ui.Modal, title="Redactar mensaje"):
    message = discord.ui.TextInput(
        label="Mensaje",
        placeholder="Escribe el mensaje que quieres publicar...",
        style=discord.TextStyle.paragraph,
        max_length=MESSAGE_MAX_LENGTH,
        required=True,
    )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        content = str(self.message).strip()
        if not content:
            await interaction.response.send_message(
                "El mensaje no puede estar vacío.", ephemeral=True
            )
            return
        if not isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message(
                "Usa /mensaje dentro de un canal de texto o hilo.", ephemeral=True
            )
            return

        preview = f"Vista previa (solo tú puedes verla):\n\n{content}"
        await interaction.response.send_message(
            content=preview,
            view=MessagePreviewView(
                author_id=interaction.user.id,
                channel=interaction.channel,
                content=content,
            ),
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )


class MessageCommand(commands.Cog):
    @app_commands.command(
        name="mensaje",
        description="Redacta y confirma un mensaje para el canal actual",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    async def mensaje(self, interaction: discord.Interaction) -> None:
        if (
            interaction.guild is None
            or not isinstance(interaction.user, discord.Member)
            or not interaction.user.guild_permissions.manage_messages
        ):
            await interaction.response.send_message(
                "Necesitas el permiso Gestionar mensajes para usar este comando.",
                ephemeral=True,
            )
            return
        if not isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message(
                "Usa /mensaje dentro de un canal de texto o hilo.", ephemeral=True
            )
            return
        await interaction.response.send_modal(MessageDraftModal())
