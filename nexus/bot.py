import logging
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

from nexus.antinuke import AntiNukeCog
from nexus.audit import AuditLogEvents
from nexus.config import ConfigStore
from nexus.message_command import MessageCommand, UpdatesCommand
from nexus.moderation import ModerationCommands
from nexus.security import JoinRateLimiter, MessageRateLimiter, find_blocked_urls
from nexus.ui import SecurityPanel

logger = logging.getLogger(__name__)


class NexusBot(commands.Bot):
    def __init__(self, *, intents: discord.Intents) -> None:
        super().__init__(command_prefix=commands.when_mentioned, intents=intents)
        self.config_store = ConfigStore()
        self.message_limiter = MessageRateLimiter()
        self.join_limiter = JoinRateLimiter()

    async def setup_hook(self) -> None:
        await self.config_store.initialize()
        await self.add_cog(SecurityCommands(self))
        await self.add_cog(AuditLogEvents(self))
        await self.add_cog(AntiNukeCog(self))
        await self.add_cog(ModerationCommands(self))
        await self.add_cog(MessageCommand())
        await self.add_cog(UpdatesCommand())
        await self.tree.sync()

    async def on_message(self, message: discord.Message) -> None:
        if not message.guild or message.author.bot:
            return

        guild_id = message.guild.id
        user_id = message.author.id
        antispam = self.config_store.get(guild_id, "antispam")
        mentions = self.config_store.get(guild_id, "menciones")
        links = self.config_store.get(guild_id, "enlaces")

        if antispam["enabled"] and self.message_limiter.exceeded(
            guild_id,
            user_id,
            antispam["max_messages"],
            antispam["interval_seconds"],
        ):
            await self._moderate(
                message,
                timedelta(minutes=antispam["timeout_minutes"]),
                "Flood de mensajes",
            )
            return

        mention_count = (
            len(message.mentions)
            + len(message.role_mentions)
            + int(message.mention_everyone)
        )
        if mentions["enabled"] and mention_count > mentions["max_mentions"]:
            await self._moderate(
                message,
                timedelta(minutes=mentions["timeout_minutes"]),
                "Exceso de menciones",
            )
            return

        if links["enabled"] and find_blocked_urls(
            message.content, links["allowed_domains"]
        ):
            try:
                await message.delete()
                await self._send_audit(
                    message.guild,
                    category="moderacion",
                    title="Enlace bloqueado",
                    description=(
                        f"Se eliminó un enlace no permitido de {message.author.mention}."
                    ),
                    color=discord.Color.orange(),
                )
            except discord.Forbidden:
                logger.warning(
                    "Falta el permiso para borrar mensajes en el servidor %s",
                    guild_id,
                )
            except discord.HTTPException:
                logger.exception("No se pudo borrar un enlace en el servidor %s", guild_id)

    async def on_member_join(self, member: discord.Member) -> None:
        settings = self.config_store.get(member.guild.id, "antiraid")
        if settings["enabled"] and self.join_limiter.exceeded(
            member.guild.id,
            settings["join_threshold"],
            settings["interval_seconds"],
        ):
            await self._send_audit(
                member.guild,
                category="moderacion",
                title="Alerta antiraid",
                description=(
                    f"Se detectó una oleada de al menos {settings['join_threshold']} "
                    f"entradas en {settings['interval_seconds']} segundos. "
                    "No se tomó ninguna medida automática."
                ),
                color=discord.Color.orange(),
            )

    async def on_member_remove(self, member: discord.Member) -> None:
        self.message_limiter.forget_user(member.guild.id, member.id)

    async def _moderate(
        self, message: discord.Message, duration: timedelta, reason: str
    ) -> None:
        try:
            await message.delete()
        except discord.Forbidden:
            logger.warning(
                "Falta gestionar mensajes en el servidor %s", message.guild.id
            )
        except discord.HTTPException:
            logger.exception(
                "No se pudo borrar el mensaje en el servidor %s", message.guild.id
            )

        timeout_applied = False
        if isinstance(message.author, discord.Member):
            try:
                await message.author.timeout(duration, reason=reason)
                timeout_applied = True
            except discord.Forbidden:
                logger.warning(
                    "Falta moderar miembros o el rol es demasiado bajo en el servidor %s",
                    message.guild.id,
                )
            except discord.HTTPException:
                logger.exception(
                    "No se pudo aplicar timeout en el servidor %s", message.guild.id
                )
        await self._send_audit(
            message.guild,
            category="moderacion",
            title=reason,
            description=(
                f"Usuario: {message.author.mention}\n"
                f"Timeout {'aplicado' if timeout_applied else 'no aplicado'}."
            ),
            color=discord.Color.orange(),
        )

    async def _send_audit(
        self,
        guild: discord.Guild,
        *,
        category: str,
        title: str,
        description: str,
        color: discord.Color = discord.Color.blurple(),
        fields: list[tuple[str, str, bool]] | None = None,
    ) -> None:
        settings = self.config_store.get(guild.id, "registros")
        if (
            not settings["enabled"]
            or not settings["channel_id"]
            or category not in settings["categories"]
        ):
            return
        channel = guild.get_channel(settings["channel_id"])
        if not isinstance(channel, discord.TextChannel):
            logger.warning("El canal de registros configurado ya no existe en %s", guild.id)
            return
        embed = discord.Embed(
            title=title[:256],
            description=description[:4096],
            color=color,
            timestamp=discord.utils.utcnow(),
        )
        for name, value, inline in fields or []:
            embed.add_field(name=name[:256], value=value[:1024], inline=inline)
        embed.set_footer(text=f"{guild.name} · Nexus")
        try:
            await channel.send(
                embed=embed, allowed_mentions=discord.AllowedMentions.none()
            )
        except discord.Forbidden:
            logger.warning("No se puede escribir en el canal de registros de %s", guild.id)
        except discord.HTTPException:
            logger.exception("No se pudo enviar un registro al servidor %s", guild.id)


class SecurityCommands(commands.Cog):
    def __init__(self, bot: NexusBot) -> None:
        self.bot = bot

    async def _open_panel(
        self, interaction: discord.Interaction, feature: str
    ) -> None:
        if interaction.guild is None or not isinstance(
            interaction.user, discord.Member
        ):
            await interaction.response.send_message(
                "Este comando solo funciona dentro de un servidor.", ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message(
                "Solo un administrador puede configurar estas protecciones.",
                ephemeral=True,
            )
            return

        settings = self.bot.config_store.get(interaction.guild.id, feature)
        embed = discord.Embed(
            title=f"Panel de configuración · {feature.capitalize()}",
            description=(
                "Configura esta protección. Los cambios se aplican solo a este servidor."
            ),
            color=discord.Color.blurple(),
        )
        embed.add_field(
            name="Estado",
            value="Activado" if settings["enabled"] else "Desactivado",
            inline=True,
        )
        details = self._settings_summary(feature, settings)
        if details:
            embed.add_field(name="Ajustes actuales", value=details, inline=False)
        await interaction.response.send_message(
            embed=embed,
            view=SecurityPanel(self.bot, feature, interaction.guild.id),
            ephemeral=True,
        )

    @staticmethod
    def _settings_summary(feature: str, settings: dict) -> str:
        if feature == "antispam":
            return (
                f"{settings['max_messages']} mensajes / "
                f"{settings['interval_seconds']} s; timeout "
                f"{settings['timeout_minutes']} min"
            )
        if feature == "antiraid":
            return (
                f"{settings['join_threshold']} entradas / "
                f"{settings['interval_seconds']} s"
            )
        if feature == "enlaces":
            return ", ".join(settings["allowed_domains"]) or "Sin dominios permitidos"
        if feature == "menciones":
            return (
                f"Máximo {settings['max_mentions']} menciones; timeout "
                f"{settings['timeout_minutes']} min"
            )
        if feature == "registros":
            channel_id = settings["channel_id"]
            channel = f"<#{channel_id}>" if channel_id else "Canal no seleccionado"
            category_labels = {
                "miembros": "miembros",
                "mensajes": "mensajes",
                "canales": "canales",
                "roles": "roles",
                "emojis_stickers": "emojis/stickers",
                "voz": "voz",
                "moderacion": "moderación",
                "servidor": "servidor",
            }
            categories = ", ".join(
                category_labels[key]
                for key in settings["categories"]
                if key in category_labels
            )
            return f"{channel}\nEventos: {categories or 'ninguno'}"
        return ""

    @app_commands.command(name="antispam", description="Abre el panel antispam")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    async def antispam(self, interaction: discord.Interaction) -> None:
        await self._open_panel(interaction, "antispam")

    @app_commands.command(name="antiraid", description="Abre el panel antiraid")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    async def antiraid(self, interaction: discord.Interaction) -> None:
        await self._open_panel(interaction, "antiraid")

    @app_commands.command(name="enlaces", description="Abre el panel de enlaces")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    async def enlaces(self, interaction: discord.Interaction) -> None:
        await self._open_panel(interaction, "enlaces")

    @app_commands.command(name="menciones", description="Abre el panel de menciones")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    async def menciones(self, interaction: discord.Interaction) -> None:
        await self._open_panel(interaction, "menciones")

    @app_commands.command(name="registros", description="Abre el panel de registros")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    async def registros(self, interaction: discord.Interaction) -> None:
        await self._open_panel(interaction, "registros")
