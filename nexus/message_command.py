import logging
import re

import discord
from discord import app_commands
from discord.ext import commands

logger = logging.getLogger(__name__)
MESSAGE_MAX_LENGTH = 1900
MESSAGE_ID_PATTERN = re.compile(r"(?:/)(\d{15,22})/?$")
UPDATE_EMBED_MAX_CHARS = 6000


def parse_message_id(value: str) -> int | None:
    value = value.strip()
    if value.isdecimal() and 15 <= len(value) <= 22:
        return int(value)
    match = MESSAGE_ID_PATTERN.search(value)
    return int(match.group(1)) if match else None


def update_embed_text_length(
    title: str, description: str | None, footer: str | None
) -> int:
    return len(title) + len(description or "") + len(footer or "")


def can_manage_messages(member: discord.Member) -> bool:
    permissions = member.guild_permissions
    return permissions.administrator or permissions.manage_messages


class MessagePreviewView(discord.ui.View):
    def __init__(
        self,
        *,
        author_id: int,
        channel: discord.TextChannel | discord.Thread,
        content: str,
        message_id: int | None = None,
    ) -> None:
        super().__init__(timeout=180)
        self.author_id = author_id
        self.channel = channel
        self.content = content
        self.message_id = message_id
        if message_id is not None:
            self.publish.label = "Guardar cambios"
        else:
            self.remove_item(self.publish_copy)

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
            or not can_manage_messages(member)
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
            if self.message_id is None:
                await self.channel.send(
                    self.content,
                    allowed_mentions=discord.AllowedMentions.none(),
                )
            else:
                message = await self.channel.fetch_message(self.message_id)
                if message.author.id != interaction.client.user.id:
                    await interaction.followup.send(
                        "Solo puedo editar mensajes enviados por este bot.",
                        ephemeral=True,
                    )
                    return
                await message.edit(
                    content=self.content,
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
            "Cambios guardados." if self.message_id is not None else "Mensaje publicado.",
            ephemeral=True,
        )

    @discord.ui.button(label="Enviar como nuevo", style=discord.ButtonStyle.primary)
    async def publish_copy(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if self.message_id is None:
            return
        member = interaction.user
        if (
            interaction.guild is None
            or not isinstance(member, discord.Member)
            or not can_manage_messages(member)
        ):
            await interaction.response.send_message(
                "Necesitas el permiso Gestionar mensajes para publicar con este comando.",
                ephemeral=True,
            )
            return
        await self._send_new_message(interaction)

    async def _send_new_message(self, interaction: discord.Interaction) -> None:
        bot_member = interaction.guild.me if interaction.guild else None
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
                "Discord denegó el envío de una copia de /mensaje en el canal %s",
                self.channel.id,
            )
            await interaction.followup.send(
                "Discord denegó el envío. Revisa los permisos del canal.",
                ephemeral=True,
            )
            return
        except discord.HTTPException:
            logger.exception(
                "No se pudo enviar una copia en el canal %s", self.channel.id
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
        await interaction.followup.send("Mensaje publicado como uno nuevo.", ephemeral=True)

    @discord.ui.button(label="Cancelar", style=discord.ButtonStyle.secondary)
    async def cancel(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        self.disable_all_items()
        await interaction.response.edit_message(
            content="Publicación cancelada.", embed=None, view=self
        )


class MessageDraftModal(discord.ui.Modal, title="Redactar mensaje"):
    def __init__(self, message_id: int | None = None) -> None:
        super().__init__()
        self.message_id = message_id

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
        if self.message_id is not None:
            preview = (
                f"Vista previa; se editará el mensaje `{self.message_id}` "
                f"(o puedes publicarlo como nuevo):\n\n{content}"
            )
        await interaction.response.send_message(
            content=preview,
            view=MessagePreviewView(
                author_id=interaction.user.id,
                channel=interaction.channel,
                content=content,
                message_id=self.message_id,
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
    async def mensaje(
        self, interaction: discord.Interaction, mensaje_id: str | None = None
    ) -> None:
        if (
            interaction.guild is None
            or not isinstance(interaction.user, discord.Member)
            or not can_manage_messages(interaction.user)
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
        parsed_id = None
        if mensaje_id:
            parsed_id = parse_message_id(mensaje_id)
            if parsed_id is None:
                await interaction.response.send_message(
                    "Indica un ID o enlace válido de un mensaje.", ephemeral=True
                )
                return
            try:
                message = await interaction.channel.fetch_message(parsed_id)
            except discord.NotFound:
                await interaction.response.send_message(
                    "No encontré ese mensaje en este canal.", ephemeral=True
                )
                return
            except discord.Forbidden:
                await interaction.response.send_message(
                    "No tengo permiso para consultar ese mensaje.", ephemeral=True
                )
                return
            except discord.HTTPException:
                logger.exception("No se pudo consultar el mensaje %s", parsed_id)
                await interaction.response.send_message(
                    "No pude consultar el mensaje. Inténtalo de nuevo.",
                    ephemeral=True,
                )
                return
            if message.author.id != self._bot_user_id(interaction):
                await interaction.response.send_message(
                    "Solo puedes editar mensajes enviados por este bot.",
                    ephemeral=True,
                )
                return
        await interaction.response.send_modal(MessageDraftModal(parsed_id))

    @staticmethod
    def _bot_user_id(interaction: discord.Interaction) -> int | None:
        return interaction.client.user.id if interaction.client.user else None


class UpdatesPreviewView(discord.ui.View):
    def __init__(
        self,
        *,
        author_id: int,
        channel: discord.TextChannel | discord.Thread,
        content: str,
        title: str,
        description: str | None,
        footer: str | None,
    ) -> None:
        super().__init__(timeout=180)
        self.author_id = author_id
        self.channel = channel
        self.content = content
        self.embed = discord.Embed(
            title=title,
            description=description or None,
            color=discord.Color.blurple(),
        )
        if footer:
            self.embed.set_footer(text=footer)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.author_id:
            return True
        await interaction.response.send_message(
            "Solo quien creó esta actualización puede publicarla.", ephemeral=True
        )
        return False

    @discord.ui.button(label="Publicar actualización", style=discord.ButtonStyle.success)
    async def publish(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        member = interaction.user
        guild = interaction.guild
        if (
            guild is None
            or not isinstance(member, discord.Member)
            or not can_manage_messages(member)
        ):
            await interaction.response.send_message(
                "Necesitas el permiso Gestionar mensajes para publicar actualizaciones.",
                ephemeral=True,
            )
            return
        if update_embed_text_length(
            self.embed.title or "",
            self.embed.description,
            self.embed.footer.text if self.embed.footer else None,
        ) > UPDATE_EMBED_MAX_CHARS:
            await interaction.response.send_message(
                "El texto combinado del Embed supera el límite de Discord. "
                "Reduce la descripción o el pie.",
                ephemeral=True,
            )
            return
        bot_member = guild.me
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
        if not permissions.view_channel or not can_send or not permissions.embed_links:
            await interaction.response.send_message(
                "Me faltan permisos para ver el canal, enviar mensajes o insertar "
                "enlaces (Embeds).",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True)
        try:
            await self.channel.send(
                content=self.content,
                embed=self.embed,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.Forbidden:
            logger.warning(
                "Discord denegó la publicación de /updates en el canal %s",
                self.channel.id,
            )
            await interaction.followup.send(
                "Discord denegó la publicación. Revisa los permisos del canal.",
                ephemeral=True,
            )
            return
        except discord.HTTPException:
            logger.exception("No se pudo publicar /updates en canal %s", self.channel.id)
            await interaction.followup.send(
                "No se pudo publicar la actualización. Inténtalo de nuevo más tarde.",
                ephemeral=True,
            )
            return
        self.disable_all_items()
        try:
            await interaction.edit_original_response(view=self)
        except discord.HTTPException:
            logger.warning("No se pudo cerrar el panel de vista previa de /updates")
        await interaction.followup.send("Actualización publicada.", ephemeral=True)

    @discord.ui.button(label="Cancelar", style=discord.ButtonStyle.secondary)
    async def cancel(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        self.disable_all_items()
        await interaction.response.edit_message(
            content="Publicación cancelada.", embeds=[], view=self
        )


class UpdatesCommand(commands.Cog):
    @app_commands.command(
        name="updates",
        description="Prepara una actualización con vista previa y confirmación",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.describe(
        titulo="Título del Embed",
        mensaje="Texto del mensaje que acompañará el Embed",
        descripcion="Descripción opcional dentro del Embed",
        pie="Texto opcional al pie del Embed",
    )
    async def updates(
        self,
        interaction: discord.Interaction,
        titulo: str,
        mensaje: str,
        descripcion: str | None = None,
        pie: str | None = None,
    ) -> None:
        if (
            interaction.guild is None
            or not isinstance(interaction.user, discord.Member)
            or not can_manage_messages(interaction.user)
        ):
            await interaction.response.send_message(
                "Necesitas el permiso Gestionar mensajes para usar /updates.",
                ephemeral=True,
            )
            return
        if not isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message(
                "Usa /updates dentro de un canal de texto o hilo.", ephemeral=True
            )
            return
        if not titulo.strip() or len(titulo) > 256:
            await interaction.response.send_message(
                "El título debe tener entre 1 y 256 caracteres.", ephemeral=True
            )
            return
        if not mensaje.strip() or len(mensaje) > MESSAGE_MAX_LENGTH:
            await interaction.response.send_message(
                f"El mensaje debe tener entre 1 y {MESSAGE_MAX_LENGTH} caracteres.",
                ephemeral=True,
            )
            return
        if descripcion and len(descripcion) > 4096:
            await interaction.response.send_message(
                "La descripción no puede superar 4096 caracteres.", ephemeral=True
            )
            return
        if pie and len(pie) > 2048:
            await interaction.response.send_message(
                "El pie no puede superar 2048 caracteres.", ephemeral=True
            )
            return
        if (
            update_embed_text_length(titulo.strip(), descripcion, pie)
            > UPDATE_EMBED_MAX_CHARS
        ):
            await interaction.response.send_message(
                "La suma del título, la descripción y el pie no puede superar "
                "6000 caracteres.",
                ephemeral=True,
            )
            return

        embed = discord.Embed(
            title=titulo.strip(),
            description=descripcion or None,
            color=discord.Color.blurple(),
        )
        if pie:
            embed.set_footer(text=pie)
        await interaction.response.send_message(
            content=f"Vista previa (solo tú puedes verla):\n{mensaje}",
            embed=embed,
            view=UpdatesPreviewView(
                author_id=interaction.user.id,
                channel=interaction.channel,
                content=mensaje,
                title=titulo.strip(),
                description=descripcion,
                footer=pie,
            ),
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )
