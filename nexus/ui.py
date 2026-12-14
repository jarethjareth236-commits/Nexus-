import logging
import re
import sqlite3

import discord
from discord import app_commands


logger = logging.getLogger(__name__)
DOMAIN_PATTERN = re.compile(
    r"^(?=.{1,253}$)(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,}$"
)


class SettingsModal(discord.ui.Modal):
    def __init__(self, bot, feature: str, current_settings: dict) -> None:
        super().__init__(title="Ajustes de protección")
        self.bot = bot
        self.feature = feature
        settings = current_settings
        if feature == "antispam":
            self.add_item(
                discord.ui.TextInput(
                    label="Mensajes permitidos antes de actuar (2–30)",
                    custom_id="max_messages",
                    default=str(settings["max_messages"]),
                    min_length=1,
                    max_length=2,
                )
            )
            self.add_item(
                discord.ui.TextInput(
                    label="Intervalo en segundos (2–60)",
                    custom_id="interval_seconds",
                    default=str(settings["interval_seconds"]),
                    min_length=1,
                    max_length=2,
                )
            )
            self.add_item(
                discord.ui.TextInput(
                    label="Timeout en minutos (1–1440)",
                    custom_id="timeout_minutes",
                    default=str(settings["timeout_minutes"]),
                    min_length=1,
                    max_length=4,
                )
            )
        elif feature == "antiraid":
            self.add_item(
                discord.ui.TextInput(
                    label="Entradas para alertar (3–100)",
                    custom_id="join_threshold",
                    default=str(settings["join_threshold"]),
                    min_length=1,
                    max_length=3,
                )
            )
            self.add_item(
                discord.ui.TextInput(
                    label="Intervalo en segundos (5–300)",
                    custom_id="interval_seconds",
                    default=str(settings["interval_seconds"]),
                    min_length=1,
                    max_length=3,
                )
            )
        elif feature == "menciones":
            self.add_item(
                discord.ui.TextInput(
                    label="Máximo de menciones (2–50)",
                    custom_id="max_mentions",
                    default=str(settings["max_mentions"]),
                    min_length=1,
                    max_length=2,
                )
            )
            self.add_item(
                discord.ui.TextInput(
                    label="Timeout en minutos (1–1440)",
                    custom_id="timeout_minutes",
                    default=str(settings["timeout_minutes"]),
                    min_length=1,
                    max_length=4,
                )
            )
        elif feature == "enlaces":
            self.add_item(
                discord.ui.TextInput(
                    label="Dominios permitidos, separados por coma",
                    placeholder="ejemplo.com, discord.com",
                    default=", ".join(settings["allowed_domains"])[:500],
                    required=False,
                    max_length=500,
                    custom_id="allowed_domains",
                )
            )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "Este panel solo funciona dentro de un servidor.", ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message(
                "Solo un administrador puede cambiar estos ajustes.", ephemeral=True
            )
            return

        try:
            changes = {}
            if self.feature == "antispam":
                changes = {
                    "max_messages": _bounded(self.children[0].value, 2, 30, "mensajes"),
                    "interval_seconds": _bounded(
                        self.children[1].value, 2, 60, "intervalo"
                    ),
                    "timeout_minutes": _bounded(
                        self.children[2].value, 1, 1440, "timeout"
                    ),
                }
            elif self.feature == "antiraid":
                changes = {
                    "join_threshold": _bounded(
                        self.children[0].value, 3, 100, "entradas"
                    ),
                    "interval_seconds": _bounded(
                        self.children[1].value, 5, 300, "intervalo"
                    ),
                }
            elif self.feature == "menciones":
                changes = {
                    "max_mentions": _bounded(
                        self.children[0].value, 2, 50, "menciones"
                    ),
                    "timeout_minutes": _bounded(
                        self.children[1].value, 1, 1440, "timeout"
                    ),
                }
            elif self.feature == "enlaces":
                raw_domains = self.children[0].value
                domains = [
                    item.strip().casefold().strip(".")
                    for item in raw_domains.split(",")
                ]
                domains = [domain for domain in domains if domain]
                if any(not DOMAIN_PATTERN.fullmatch(domain) for domain in domains):
                    await interaction.response.send_message(
                        "Dominio inválido. Introduce nombres como `ejemplo.com`, sin "
                        "protocolo ni ruta.",
                        ephemeral=True,
                    )
                    return
                changes = {"allowed_domains": sorted(set(domains))}
        except app_commands.AppCommandError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return

        await self.bot.config_store.update(guild.id, self.feature, **changes)
        await interaction.response.send_message(
            "Ajustes guardados para este servidor.", ephemeral=True
        )

    async def on_error(
        self, interaction: discord.Interaction, error: Exception
    ) -> None:
        logger.exception("Error al guardar el panel %s", self.feature, exc_info=error)
        response = "No se pudieron guardar los ajustes."
        if interaction.response.is_done():
            await interaction.followup.send(response, ephemeral=True)
        else:
            await interaction.response.send_message(response, ephemeral=True)


class SecurityPanel(discord.ui.View):
    def __init__(self, bot, feature: str, guild_id: int) -> None:
        super().__init__(timeout=180)
        self.bot = bot
        self.feature = feature
        self.guild_id = guild_id
        enabled = bot.config_store.get(guild_id, feature)["enabled"]
        self.toggle.label = (
            "Desactivar protección"
            if enabled
            else "Activar protección"
        )
        self.toggle.style = (
            discord.ButtonStyle.danger if enabled else discord.ButtonStyle.success
        )

        if feature == "registros":
            self.remove_item(self.settings)
            self.add_item(LogChannelSelect(bot))
            self.add_item(LogCategorySelect(bot, guild_id))
        else:
            self.remove_item(self.create_channel)
            if feature == "antiraid":
                self.settings.label = "Editar umbrales"
            elif feature == "enlaces":
                self.settings.label = "Editar lista permitida"

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if (
            interaction.guild is not None
            and isinstance(interaction.user, discord.Member)
            and interaction.user.guild_permissions.administrator
        ):
            return True
        await interaction.response.send_message(
            "Solo un administrador puede usar este panel.", ephemeral=True
        )
        return False

    @discord.ui.button(
        label="Crear canal privado",
        style=discord.ButtonStyle.primary,
        row=1,
    )
    async def create_channel(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(
                "Servidor no disponible.", ephemeral=True
            )
            return
        bot_member = guild.me
        if bot_member is None or not bot_member.guild_permissions.manage_channels:
            await interaction.response.send_message(
                "Necesito el permiso **Gestionar canales** para crear el canal.",
                ephemeral=True,
            )
            return

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            bot_member: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                embed_links=True,
            ),
        }
        for role in guild.roles:
            if role == guild.default_role:
                continue
            permissions = role.permissions
            if (
                permissions.administrator
                or permissions.manage_guild
                or permissions.manage_messages
            ):
                overwrites[role] = discord.PermissionOverwrite(
                    view_channel=True,
                    send_messages=True,
                    read_message_history=True,
                )

        await interaction.response.defer()
        try:
            channel = await guild.create_text_channel(
                "nexus-registros",
                topic="Canal privado de registros de auditoría de Nexus.",
                overwrites=overwrites,
                reason=f"Canal de auditoría creado por {interaction.user}",
            )
        except discord.Forbidden:
            await interaction.followup.send(
                "Discord denegó la creación del canal. Revisa mis permisos.",
                ephemeral=True,
            )
            return
        except discord.HTTPException:
            logger.exception("No se pudo crear el canal de registros en %s", guild.id)
            await interaction.followup.send(
                "Discord no pudo crear el canal. Inténtalo de nuevo más tarde.",
                ephemeral=True,
            )
            return

        try:
            settings = await self.bot.config_store.update(
                guild.id,
                "registros",
                channel_id=channel.id,
                enabled=True,
            )
        except sqlite3.Error:
            logger.exception(
                "El canal de registros se creó, pero no se guardó su configuración"
            )
            await interaction.followup.send(
                f"Se creó {channel.mention}, pero no pude guardar la configuración. "
                "Vuelve a elegirlo con el selector.",
                ephemeral=True,
            )
            return

        self.toggle.label = "Desactivar protección"
        self.toggle.style = discord.ButtonStyle.danger
        embed = _log_panel_embed(interaction, settings)
        if embed is not None:
            try:
                await interaction.edit_original_response(embed=embed, view=self)
            except discord.HTTPException:
                logger.exception("No se pudo actualizar el panel de registros")

        try:
            await channel.send(
                embed=discord.Embed(
                    title="Nexus · Registros activados",
                    description=(
                        "Este canal privado recibirá los eventos seleccionados en "
                        "`/registros`. Los mensajes editados o eliminados se registran "
                        "sin incluir su contenido."
                    ),
                    color=discord.Color.blurple(),
                )
            )
        except discord.Forbidden:
            logger.warning("No se pudo enviar el mensaje inicial al canal %s", channel.id)
        except discord.HTTPException:
            logger.exception("No se pudo enviar el mensaje inicial al canal %s", channel.id)

        await interaction.followup.send(
            f"Canal privado creado y registros activados en {channel.mention}.",
            ephemeral=True,
        )

    @discord.ui.button(label="Activar protección", style=discord.ButtonStyle.success)
    async def toggle(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message("Servidor no disponible.", ephemeral=True)
            return
        current = self.bot.config_store.get(guild.id, self.feature)
        if self.feature == "registros" and not current["channel_id"]:
            await interaction.response.send_message(
                "Selecciona un canal o usa **Crear canal privado** antes de activar "
                "los registros.",
                ephemeral=True,
            )
            return
        enabled = not current["enabled"]
        await self.bot.config_store.update(guild.id, self.feature, enabled=enabled)
        button.label = "Desactivar protección" if enabled else "Activar protección"
        button.style = (
            discord.ButtonStyle.danger if enabled else discord.ButtonStyle.success
        )
        await interaction.response.edit_message(view=self)

    @discord.ui.button(label="Editar ajustes", style=discord.ButtonStyle.secondary)
    async def settings(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if self.feature == "registros":
            return
        if interaction.guild is None:
            await interaction.response.send_message(
                "Servidor no disponible.", ephemeral=True
            )
            return
        current_settings = self.bot.config_store.get(
            interaction.guild.id, self.feature
        )
        await interaction.response.send_modal(
            SettingsModal(self.bot, self.feature, current_settings)
        )


class LogChannelSelect(discord.ui.ChannelSelect):
    def __init__(self, bot) -> None:
        super().__init__(
            placeholder="Selecciona el canal de registros",
            channel_types=[discord.ChannelType.text],
            row=3,
        )
        self.bot = bot

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not self.values:
            await interaction.response.send_message(
                "No se pudo seleccionar un canal.", ephemeral=True
            )
            return
        channel = self.values[0]
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(
                "Selecciona un canal de texto del servidor.", ephemeral=True
            )
            return
        bot_member = interaction.guild.me
        if bot_member is None:
            await interaction.response.send_message(
                "No pude verificar los permisos del bot en el servidor.",
                ephemeral=True,
            )
            return
        permissions = channel.permissions_for(bot_member)
        if (
            not permissions.view_channel
            or not permissions.send_messages
            or not permissions.embed_links
        ):
            await interaction.response.send_message(
                "El bot necesita ver el canal, enviar mensajes e insertar enlaces "
                "para publicar los Embeds.",
                ephemeral=True,
            )
            return
        try:
            settings = await self.bot.config_store.update(
                interaction.guild.id, "registros", channel_id=channel.id
            )
        except sqlite3.Error:
            logger.exception("No se pudo guardar el canal de registros")
            await interaction.response.send_message(
                "No se pudo guardar el canal. Inténtalo de nuevo.",
                ephemeral=True,
            )
            return
        embed = _log_panel_embed(interaction, settings)
        if embed is not None:
            await interaction.response.edit_message(embed=embed, view=self.view)
            await interaction.followup.send(
                f"Canal de registros configurado: {channel.mention}.",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                f"Canal de registros configurado: {channel.mention}.", ephemeral=True
            )


CATEGORY_LABELS = {
    "miembros": "Bienvenidas y miembros",
    "mensajes": "Edición y eliminación de mensajes",
    "canales": "Creación, eliminación y bloqueos de canales",
    "roles": "Roles",
    "emojis_stickers": "Emojis y stickers",
    "voz": "Canales de voz",
    "moderacion": "Moderación y seguridad",
    "servidor": "Cambios del servidor",
}


def _log_panel_embed(
    interaction: discord.Interaction, settings: dict
) -> discord.Embed | None:
    if interaction.message is None or not interaction.message.embeds:
        return None
    embed = interaction.message.embeds[0].copy()
    channel_id = settings["channel_id"]
    channel_label = f"<#{channel_id}>" if channel_id else "Canal no seleccionado"
    categories = ", ".join(
        CATEGORY_LABELS[key]
        for key in settings["categories"]
        if key in CATEGORY_LABELS
    )
    details = f"{channel_label}\nEventos: {categories or 'ninguno'}"
    for index, field in enumerate(embed.fields):
        if field.name == "Estado":
            embed.set_field_at(
                index,
                name=field.name,
                value="Activado" if settings["enabled"] else "Desactivado",
                inline=field.inline,
            )
        elif field.name == "Ajustes actuales":
            embed.set_field_at(
                index, name=field.name, value=details, inline=field.inline
            )
    return embed


class LogCategorySelect(discord.ui.Select):
    def __init__(self, bot, guild_id: int) -> None:
        enabled = bot.config_store.get(guild_id, "registros")["categories"]
        options = [
            discord.SelectOption(
                label=label,
                value=key,
                default=key in enabled,
            )
            for key, label in CATEGORY_LABELS.items()
        ]
        super().__init__(
            placeholder="Elige qué eventos registrar",
            min_values=1,
            max_values=len(options),
            options=options,
            row=2,
        )
        self.bot = bot

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "Servidor no disponible.", ephemeral=True
            )
            return
        try:
            settings = await self.bot.config_store.update(
                interaction.guild.id,
                "registros",
                categories=list(self.values),
            )
        except sqlite3.Error:
            logger.exception("No se pudieron guardar las categorías de registros")
            await interaction.response.send_message(
                "No se pudieron guardar las categorías.", ephemeral=True
            )
            return
        self.options = [
            discord.SelectOption(
                label=label,
                value=key,
                default=key in self.values,
            )
            for key, label in CATEGORY_LABELS.items()
        ]
        embed = _log_panel_embed(interaction, settings)
        await interaction.response.edit_message(embed=embed, view=self.view)
        await interaction.followup.send(
            "Categorías de auditoría actualizadas.", ephemeral=True
        )


def _bounded(raw: str, minimum: int, maximum: int, label: str) -> int:
    try:
        value = int(raw)
    except ValueError as error:
        raise app_commands.AppCommandError(f"{label} debe ser un número entero.") from error
    if not minimum <= value <= maximum:
        raise app_commands.AppCommandError(
            f"{label} debe estar entre {minimum} y {maximum}."
        )
    return value
