import logging
import re
import sqlite3
from datetime import datetime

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


ANTINUKE_CATEGORY_LABELS = {
    "canales": "Canales",
    "roles": "Roles",
    "expulsiones": "Baneos y expulsiones",
    "webhooks": "Webhooks",
    "emojis_stickers": "Emojis y stickers",
    "hilos": "Hilos y foros",
    "servidor": "Ajustes del servidor",
}

ANTINUKE_MODE_LABELS = {
    "quarantine": "Quitar roles + cuarentena + timeout",
    "timeout": "Timeout de 24 horas",
    "dangerous_roles": "Quitar solo roles peligrosos",
}


class AntiNukePanel(discord.ui.View):
    def __init__(self, bot, guild_id: int) -> None:
        super().__init__(timeout=300)
        self.bot = bot
        self.guild_id = guild_id
        enabled = bot.config_store.get(guild_id, "antinuke")["enabled"]
        self.toggle.label = "Desactivar Anti-Nuke" if enabled else "Activar Anti-Nuke"
        self.toggle.style = (
            discord.ButtonStyle.danger if enabled else discord.ButtonStyle.success
        )
        self.add_item(AntiNukeModeSelect(bot, guild_id))
        self.add_item(AntiNukeCategorySelect(bot, guild_id))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if (
            interaction.guild is not None
            and isinstance(interaction.user, discord.Member)
            and interaction.user.guild_permissions.administrator
        ):
            return True
        await interaction.response.send_message(
            "Solo un administrador puede configurar Anti-Nuke.", ephemeral=True
        )
        return False

    @discord.ui.button(
        label="Activar Anti-Nuke",
        style=discord.ButtonStyle.success,
        row=0,
    )
    async def toggle(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        guild = interaction.guild
        if guild is None or guild.me is None:
            await interaction.response.send_message(
                "No pude verificar el servidor o los permisos del bot.",
                ephemeral=True,
            )
            return
        current = self.bot.config_store.get(guild.id, "antinuke")
        enabled = not current["enabled"]
        if enabled:
            required = {"view_audit_log": "Ver registro de auditoría"}
            if current["action_mode"] in {"quarantine", "dangerous_roles"}:
                required["manage_roles"] = "Gestionar roles"
            if current["action_mode"] in {"quarantine", "timeout"}:
                required["moderate_members"] = "Moderar miembros"
            missing = [
                label
                for permission, label in required.items()
                if not getattr(guild.me.guild_permissions, permission)
            ]
            if missing:
                await interaction.response.send_message(
                    "No puedo activar Anti-Nuke. Otórgame estos permisos: "
                    + ", ".join(missing)
                    + ".",
                    ephemeral=True,
                )
                return
        try:
            await self.bot.config_store.update(guild.id, "antinuke", enabled=enabled)
        except sqlite3.Error:
            logger.exception("No se pudo cambiar el estado Anti-Nuke")
            await interaction.response.send_message(
                "No se pudo guardar el estado Anti-Nuke.", ephemeral=True
            )
            return
        button.label = "Desactivar Anti-Nuke" if enabled else "Activar Anti-Nuke"
        button.style = (
            discord.ButtonStyle.danger if enabled else discord.ButtonStyle.success
        )
        await interaction.response.edit_message(view=self)

    @discord.ui.button(
        label="Editar límites",
        style=discord.ButtonStyle.secondary,
        row=0,
    )
    async def thresholds(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "Servidor no disponible.", ephemeral=True
            )
            return
        settings = self.bot.config_store.get(interaction.guild.id, "antinuke")
        await interaction.response.send_modal(
            AntiNukeSettingsModal(self.bot, settings)
        )

    @discord.ui.button(
        label="Personas y roles permitidos",
        style=discord.ButtonStyle.primary,
        row=0,
    )
    async def whitelist(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "Servidor no disponible.", ephemeral=True
            )
            return
        settings = self.bot.config_store.get(interaction.guild.id, "antinuke")
        await interaction.response.send_message(
            embed=_whitelist_embed(settings),
            view=WhitelistPanel(self.bot),
            ephemeral=True,
        )


class AntiNukeSettingsModal(discord.ui.Modal):
    def __init__(self, bot, settings: dict) -> None:
        super().__init__(title="Límites Anti-Nuke")
        self.bot = bot
        for label, key, maximum in (
            ("Ventana en segundos (5–60)", "window_seconds", 2),
            ("Borrados canales/roles (2–20)", "delete_threshold", 2),
            ("Baneos/expulsiones (2–30)", "member_remove_threshold", 2),
            ("Canales creados (3–50)", "channel_create_threshold", 2),
            ("Otros cambios (2–30)", "other_threshold", 2),
        ):
            self.add_item(
                discord.ui.TextInput(
                    label=label,
                    custom_id=key,
                    default=str(settings[key]),
                    min_length=1,
                    max_length=maximum,
                )
            )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "Este panel solo funciona dentro de un servidor.", ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message(
                "Solo un administrador puede cambiar estos límites.", ephemeral=True
            )
            return
        try:
            changes = {
                "window_seconds": _bounded(self.children[0].value, 5, 60, "ventana"),
                "delete_threshold": _bounded(
                    self.children[1].value, 2, 20, "borrados"
                ),
                "member_remove_threshold": _bounded(
                    self.children[2].value, 2, 30, "baneos/expulsiones"
                ),
                "channel_create_threshold": _bounded(
                    self.children[3].value, 3, 50, "canales creados"
                ),
                "other_threshold": _bounded(
                    self.children[4].value, 2, 30, "otros cambios"
                ),
            }
        except app_commands.AppCommandError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return
        await self.bot.config_store.update(
            interaction.guild.id, "antinuke", **changes
        )
        await interaction.response.send_message(
            "Límites Anti-Nuke guardados.", ephemeral=True
        )

    async def on_error(
        self, interaction: discord.Interaction, error: Exception
    ) -> None:
        logger.exception("Error al guardar los límites Anti-Nuke", exc_info=error)
        if interaction.response.is_done():
            await interaction.followup.send(
                "No se pudieron guardar los límites.", ephemeral=True
            )
        else:
            await interaction.response.send_message(
                "No se pudieron guardar los límites.", ephemeral=True
            )


class AntiNukeModeSelect(discord.ui.Select):
    def __init__(self, bot, guild_id: int) -> None:
        current = bot.config_store.get(guild_id, "antinuke")["action_mode"]
        options = [
            discord.SelectOption(
                label=label,
                value=mode,
                default=mode == current,
            )
            for mode, label in ANTINUKE_MODE_LABELS.items()
        ]
        super().__init__(
            placeholder="Acción al detectar un ataque",
            min_values=1,
            max_values=1,
            options=options,
            row=1,
        )
        self.bot = bot

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "Servidor no disponible.", ephemeral=True
            )
            return
        mode = self.values[0]
        bot_member = interaction.guild.me
        if bot_member is not None:
            required = {"view_audit_log": "Ver registro de auditoría"}
            if mode in {"quarantine", "dangerous_roles"}:
                required["manage_roles"] = "Gestionar roles"
            if mode in {"quarantine", "timeout"}:
                required["moderate_members"] = "Moderar miembros"
            missing = [
                label
                for permission, label in required.items()
                if not getattr(bot_member.guild_permissions, permission)
            ]
            if missing:
                await interaction.response.send_message(
                    "Este modo requiere: " + ", ".join(missing) + ".",
                    ephemeral=True,
                )
                return
        try:
            await self.bot.config_store.update(
                interaction.guild.id, "antinuke", action_mode=mode
            )
        except sqlite3.Error:
            logger.exception("No se pudo guardar el modo Anti-Nuke")
            await interaction.response.send_message(
                "No se pudo guardar el modo.", ephemeral=True
            )
            return
        self.options = [
            discord.SelectOption(
                label=label,
                value=key,
                default=key == mode,
            )
            for key, label in ANTINUKE_MODE_LABELS.items()
        ]
        await interaction.response.edit_message(view=self.view)
        await interaction.followup.send(
            f"Modo Anti-Nuke: **{ANTINUKE_MODE_LABELS[mode]}**.",
            ephemeral=True,
        )


class AntiNukeCategorySelect(discord.ui.Select):
    def __init__(self, bot, guild_id: int) -> None:
        enabled = bot.config_store.get(guild_id, "antinuke")["categories"]
        options = [
            discord.SelectOption(
                label=label,
                value=key,
                default=key in enabled,
            )
            for key, label in ANTINUKE_CATEGORY_LABELS.items()
        ]
        super().__init__(
            placeholder="Elige qué vigilar",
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
            await self.bot.config_store.update(
                interaction.guild.id,
                "antinuke",
                categories=list(self.values),
            )
        except sqlite3.Error:
            logger.exception("No se pudieron guardar las categorías Anti-Nuke")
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
            for key, label in ANTINUKE_CATEGORY_LABELS.items()
        ]
        await interaction.response.edit_message(view=self.view)
        await interaction.followup.send(
            "Categorías Anti-Nuke actualizadas.", ephemeral=True
        )


class WhitelistPanel(discord.ui.View):
    def __init__(self, bot) -> None:
        super().__init__(timeout=300)
        self.bot = bot
        self.add_item(WhitelistUserSelect(bot, remove=False))
        self.add_item(WhitelistUserSelect(bot, remove=True))
        self.add_item(WhitelistRoleSelect(bot, remove=False))
        self.add_item(WhitelistRoleSelect(bot, remove=True))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if (
            interaction.guild is not None
            and isinstance(interaction.user, discord.Member)
            and interaction.user.guild_permissions.administrator
        ):
            return True
        await interaction.response.send_message(
            "Solo un administrador puede editar las listas permitidas.",
            ephemeral=True,
        )
        return False

    @discord.ui.button(
        label="Lista blanca global (dueño del bot)",
        style=discord.ButtonStyle.secondary,
        row=4,
    )
    async def global_whitelist(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not await self.bot.is_owner(interaction.user):
            await interaction.response.send_message(
                "Solo el dueño del bot puede editar la lista blanca global.",
                ephemeral=True,
            )
            return
        users = sorted(self.bot.config_store.global_trusted_users())
        await interaction.response.send_message(
            embed=_global_whitelist_embed(users),
            view=GlobalWhitelistPanel(self.bot),
            ephemeral=True,
        )


def _whitelist_embed(settings: dict) -> discord.Embed:
    embed = discord.Embed(
        title="Anti-Nuke · Listas permitidas",
        description=(
            "El dueño siempre queda exento. Las listas evitan el límite normal; la "
            "última defensa aún actúa si se duplica."
        ),
        color=discord.Color.blurple(),
    )
    embed.add_field(
        name="Personas",
        value=f"{len(settings['trusted_users'])}/50",
        inline=True,
    )
    embed.add_field(
        name="Roles",
        value=f"{len(settings['trusted_roles'])}/25",
        inline=True,
    )
    return embed


def _global_whitelist_embed(user_ids: list[int]) -> discord.Embed:
    embed = discord.Embed(
        title="Anti-Nuke · Lista blanca global",
        description=(
            "Solo el dueño del bot puede editar esta lista. Sus miembros evitan los "
            "límites normales, pero no la última defensa."
        ),
        color=discord.Color.blurple(),
    )
    embed.add_field(name="Personas", value=f"{len(user_ids)}/50", inline=False)
    if user_ids:
        embed.add_field(
            name="IDs permitidos",
            value=", ".join(str(user_id) for user_id in user_ids)[:1024],
            inline=False,
        )
    return embed


class GlobalWhitelistPanel(discord.ui.View):
    def __init__(self, bot) -> None:
        super().__init__(timeout=300)
        self.bot = bot
        self.add_item(GlobalWhitelistUserSelect(bot, remove=False))
        self.add_item(GlobalWhitelistUserSelect(bot, remove=True))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if await self.bot.is_owner(interaction.user):
            return True
        await interaction.response.send_message(
            "Solo el dueño del bot puede editar la lista blanca global.",
            ephemeral=True,
        )
        return False


class GlobalWhitelistUserSelect(discord.ui.UserSelect):
    def __init__(self, bot, *, remove: bool) -> None:
        super().__init__(
            placeholder=(
                "Quitar de la lista global"
                if remove
                else "Añadir a la lista global"
            ),
            min_values=1,
            max_values=25,
        )
        self.bot = bot
        self.remove = remove

    async def callback(self, interaction: discord.Interaction) -> None:
        current = self.bot.config_store.global_trusted_users()
        selected = {user.id for user in self.values}
        if self.remove:
            updated = sorted(current - selected)
        else:
            updated = sorted(current | selected)
            if len(updated) > 50:
                await interaction.response.send_message(
                    "La lista global admite hasta 50 personas.", ephemeral=True
                )
                return
        try:
            await self.bot.config_store.set_global_trusted_users(updated)
        except sqlite3.Error:
            logger.exception("No se pudo guardar la lista blanca global")
            await interaction.response.send_message(
                "No se pudo guardar la lista global.", ephemeral=True
            )
            return
        await interaction.response.edit_message(
            embed=_global_whitelist_embed(updated),
            view=GlobalWhitelistPanel(self.bot),
        )
        await interaction.followup.send(
            "Lista blanca global actualizada.", ephemeral=True
        )


class WhitelistUserSelect(discord.ui.UserSelect):
    def __init__(self, bot, *, remove: bool) -> None:
        super().__init__(
            placeholder=(
                "Quitar personas permitidas"
                if remove
                else "Añadir personas permitidas"
            ),
            min_values=1,
            max_values=25,
        )
        self.bot = bot
        self.remove = remove

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "Servidor no disponible.", ephemeral=True
            )
            return
        settings = self.bot.config_store.get(interaction.guild.id, "antinuke")
        selected = {user.id for user in self.values}
        current = list(settings["trusted_users"])
        if self.remove:
            updated = [user_id for user_id in current if user_id not in selected]
        else:
            updated = list(dict.fromkeys([*current, *selected]))
            if len(updated) > 50:
                await interaction.response.send_message(
                    "La lista admite hasta 50 personas.", ephemeral=True
                )
                return
        await self._save_and_refresh(interaction, updated)

    async def _save_and_refresh(
        self, interaction: discord.Interaction, updated: list[int]
    ) -> None:
        try:
            settings = await self.bot.config_store.update(
                interaction.guild.id, "antinuke", trusted_users=updated
            )
        except sqlite3.Error:
            logger.exception("No se pudo guardar la lista de personas permitidas")
            await interaction.response.send_message(
                "No se pudo guardar la lista.", ephemeral=True
            )
            return
        await interaction.response.edit_message(
            embed=_whitelist_embed(settings),
            view=WhitelistPanel(self.bot),
        )
        await interaction.followup.send(
            "Lista de personas actualizada.", ephemeral=True
        )


class WhitelistRoleSelect(discord.ui.RoleSelect):
    def __init__(self, bot, *, remove: bool) -> None:
        super().__init__(
            placeholder=(
                "Quitar roles permitidos" if remove else "Añadir roles permitidos"
            ),
            min_values=1,
            max_values=25,
            row=2 if remove else 3,
        )
        self.bot = bot
        self.remove = remove

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "Servidor no disponible.", ephemeral=True
            )
            return
        settings = self.bot.config_store.get(interaction.guild.id, "antinuke")
        selected = {role.id for role in self.values}
        current = list(settings["trusted_roles"])
        if self.remove:
            updated = [role_id for role_id in current if role_id not in selected]
        else:
            updated = list(dict.fromkeys([*current, *selected]))
            if len(updated) > 25:
                await interaction.response.send_message(
                    "La lista admite hasta 25 roles.", ephemeral=True
                )
                return
        try:
            settings = await self.bot.config_store.update(
                interaction.guild.id, "antinuke", trusted_roles=updated
            )
        except sqlite3.Error:
            logger.exception("No se pudo guardar la lista de roles permitidos")
            await interaction.response.send_message(
                "No se pudo guardar la lista.", ephemeral=True
            )
            return
        await interaction.response.edit_message(
            embed=_whitelist_embed(settings),
            view=WhitelistPanel(self.bot),
        )
        await interaction.followup.send(
            "Lista de roles actualizada.", ephemeral=True
        )


class RestoreActionView(discord.ui.View):
    def __init__(self, bot, action_id: int, guild_id: int, member_id: int) -> None:
        super().__init__(timeout=None)
        self.bot = bot
        self.action_id = action_id
        self.guild_id = guild_id
        self.member_id = member_id
        self.add_item(RestoreActionButton(self))


class RestoreActionButton(discord.ui.Button):
    def __init__(self, view: RestoreActionView) -> None:
        super().__init__(
            label="Restaurar roles y quitar contención",
            style=discord.ButtonStyle.success,
            custom_id=f"nexus:antinuke:restore:{view.action_id}",
        )
        self.parent_view = view

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.parent_view
        guild = view.bot.get_guild(view.guild_id)
        if guild is None:
            await interaction.response.send_message(
                "El servidor no está disponible en este momento.", ephemeral=True
            )
            return
        if interaction.user.id != guild.owner_id:
            await interaction.response.send_message(
                "Solo el dueño del servidor puede restaurar esta acción.",
                ephemeral=True,
            )
            return
        action = await view.bot.config_store.get_antinuke_action(view.action_id)
        if action is None or action["restored"]:
            await interaction.response.send_message(
                "Esta acción ya fue restaurada o no está disponible.",
                ephemeral=True,
            )
            return
        guild = view.bot.get_guild(action["guild_id"])
        if guild is None:
            await interaction.response.send_message(
                "El servidor no está disponible en este momento.", ephemeral=True
            )
            return
        member = guild.get_member(action["member_id"])
        if member is None:
            try:
                member = await guild.fetch_member(action["member_id"])
            except discord.NotFound:
                await interaction.response.send_message(
                    "La persona ya no está en el servidor; no puedo restaurar sus roles.",
                    ephemeral=True,
                )
                return
            except discord.HTTPException:
                logger.exception("No se pudo obtener el miembro para restaurar Anti-Nuke")
                await interaction.response.send_message(
                    "No pude consultar al miembro. Inténtalo más tarde.",
                    ephemeral=True,
                )
                return

        roles = [
            role
            for role_id in action["role_ids"]
            if (role := guild.get_role(role_id)) is not None
        ]
        quarantine_role = (
            guild.get_role(action["quarantine_role_id"])
            if action["quarantine_role_id"]
            else None
        )
        try:
            if roles:
                await member.add_roles(*roles, reason="Restauración Anti-Nuke por el dueño")
            if quarantine_role is not None and quarantine_role in member.roles:
                await member.remove_roles(
                    quarantine_role, reason="Restauración Anti-Nuke por el dueño"
                )
            if action["mode"] in {"quarantine", "timeout"}:
                previous_timeout = action["previous_timeout_until"]
                await member.timeout(
                    datetime.fromisoformat(previous_timeout)
                    if previous_timeout
                    else None,
                    reason="Restauración Anti-Nuke por el dueño",
                )
        except discord.Forbidden:
            await interaction.response.send_message(
                "Discord no permitió restaurar el estado. Comprueba los permisos y "
                "la posición del rol del bot.",
                ephemeral=True,
            )
            return
        except discord.HTTPException:
            logger.exception("Falló la restauración Anti-Nuke %s", view.action_id)
            await interaction.response.send_message(
                "Discord no pudo completar la restauración. Inténtalo de nuevo.",
                ephemeral=True,
            )
            return
        try:
            await view.bot.config_store.mark_antinuke_action_restored(view.action_id)
        except sqlite3.Error:
            logger.exception("No se pudo guardar el estado restaurado Anti-Nuke")
            await interaction.response.send_message(
                "Roles restaurados, pero no pude registrar la restauración. "
                "Si vuelve a aparecer el botón, ya puedes ignorarlo.",
                ephemeral=True,
            )
            return
        self.disabled = True
        await interaction.response.edit_message(
            content="Roles restaurados y contención retirada.",
            embed=None,
            view=view,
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
