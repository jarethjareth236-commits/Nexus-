import logging
import re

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
        elif feature == "antiraid":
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

    @discord.ui.button(label="Activar protección", style=discord.ButtonStyle.success)
    async def toggle(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message("Servidor no disponible.", ephemeral=True)
            return
        enabled = not self.bot.config_store.get(guild.id, self.feature)["enabled"]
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
        permissions = channel.permissions_for(interaction.guild.me)
        if not permissions.view_channel or not permissions.send_messages:
            await interaction.response.send_message(
                "El bot necesita ver y enviar mensajes en ese canal.", ephemeral=True
            )
            return
        await self.bot.config_store.update(
            interaction.guild.id, "registros", channel_id=channel.id
        )
        await interaction.response.send_message(
            f"Canal de registros configurado: {channel.mention}.", ephemeral=True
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
