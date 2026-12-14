import asyncio
import logging
import sqlite3
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from nexus.ui import (
    AntiNukePanel,
    GlobalWhitelistPanel,
    RestoreActionView,
    _global_whitelist_embed,
)

logger = logging.getLogger(__name__)

ACTION_POLICIES: dict[discord.AuditLogAction, tuple[str, str]] = {
    discord.AuditLogAction.channel_create: ("canales", "channel_create"),
    discord.AuditLogAction.channel_delete: ("canales", "deletes"),
    discord.AuditLogAction.channel_update: ("canales", "other"),
    discord.AuditLogAction.overwrite_create: ("canales", "other"),
    discord.AuditLogAction.overwrite_update: ("canales", "other"),
    discord.AuditLogAction.overwrite_delete: ("canales", "other"),
    discord.AuditLogAction.role_create: ("roles", "other"),
    discord.AuditLogAction.role_update: ("roles", "other"),
    discord.AuditLogAction.role_delete: ("roles", "deletes"),
    discord.AuditLogAction.member_role_update: ("roles", "other"),
    discord.AuditLogAction.kick: ("expulsiones", "member_remove"),
    discord.AuditLogAction.ban: ("expulsiones", "member_remove"),
    discord.AuditLogAction.webhook_create: ("webhooks", "other"),
    discord.AuditLogAction.webhook_update: ("webhooks", "other"),
    discord.AuditLogAction.webhook_delete: ("webhooks", "other"),
    discord.AuditLogAction.emoji_create: ("emojis_stickers", "other"),
    discord.AuditLogAction.emoji_update: ("emojis_stickers", "other"),
    discord.AuditLogAction.emoji_delete: ("emojis_stickers", "other"),
    discord.AuditLogAction.sticker_create: ("emojis_stickers", "other"),
    discord.AuditLogAction.sticker_update: ("emojis_stickers", "other"),
    discord.AuditLogAction.sticker_delete: ("emojis_stickers", "other"),
    discord.AuditLogAction.thread_create: ("hilos", "other"),
    discord.AuditLogAction.thread_update: ("hilos", "other"),
    discord.AuditLogAction.thread_delete: ("hilos", "other"),
    discord.AuditLogAction.guild_update: ("servidor", "other"),
}

THRESHOLD_KEYS = {
    "deletes": "delete_threshold",
    "member_remove": "member_remove_threshold",
    "channel_create": "channel_create_threshold",
    "other": "other_threshold",
}

DANGEROUS_PERMISSIONS = (
    "administrator",
    "manage_guild",
    "manage_roles",
    "manage_channels",
    "manage_webhooks",
    "manage_emojis_and_stickers",
    "manage_threads",
    "manage_messages",
    "ban_members",
    "kick_members",
    "moderate_members",
    "manage_events",
)


class NukeRateTracker:
    def __init__(self) -> None:
        self._events: dict[tuple[int, int, str], deque[float]] = defaultdict(deque)
        self._cooldowns: dict[tuple[int, int, str], float] = {}

    def record(
        self,
        guild_id: int,
        user_id: int,
        bucket: str,
        timestamp: float,
        window_seconds: int,
        threshold: int,
    ) -> bool:
        key = (guild_id, user_id, bucket)
        events = self._events[key]
        while events and timestamp - events[0] > window_seconds:
            events.popleft()
        if timestamp < self._cooldowns.get(key, 0):
            return False
        events.append(timestamp)
        if len(events) < threshold:
            return False
        events.clear()
        self._cooldowns[key] = timestamp + window_seconds
        return True


class AntiNukeCog(commands.Cog):
    def __init__(self, bot) -> None:
        self.bot = bot
        self._started_at = discord.utils.utcnow()
        self._seen_audit_ids: set[int] = set()
        self._scan_locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._tracker = NukeRateTracker()
        self._missing_audit_log_warning: set[int] = set()

    async def cog_load(self) -> None:
        for action in await self.bot.config_store.pending_antinuke_actions():
            self.bot.add_view(
                RestoreActionView(
                    self.bot,
                    action["id"],
                    action["guild_id"],
                    action["member_id"],
                )
            )

    @app_commands.command(name="antinuke", description="Abre el panel Anti-Nuke")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    async def antinuke(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "Este comando solo funciona dentro de un servidor.", ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message(
                "Solo un administrador puede configurar Anti-Nuke.", ephemeral=True
            )
            return

        settings = self.bot.config_store.get(guild.id, "antinuke")
        embed = discord.Embed(
            title="Anti-Nuke · Protección del servidor",
            description=(
                "Analiza el registro de auditoría de Discord y contiene al responsable "
                "si supera los límites configurados."
            ),
            color=discord.Color.blurple(),
        )
        embed.add_field(
            name="Estado",
            value="Encendido" if settings["enabled"] else "Apagado",
            inline=True,
        )
        embed.add_field(
            name="Modo",
            value=ACTION_MODE_LABELS[settings["action_mode"]],
            inline=True,
        )
        embed.add_field(
            name="Límites",
            value=(
                f"{settings['delete_threshold']} borrados de canales/roles, "
                f"{settings['member_remove_threshold']} expulsiones/baneos, "
                f"{settings['channel_create_threshold']} canales creados, "
                f"{settings['other_threshold']} otros cambios en "
                f"{settings['window_seconds']} s"
            ),
            inline=False,
        )
        embed.add_field(
            name="Vigilancia",
            value=(
                f"{len(settings['categories'])}/7 categorías · "
                f"{len(settings['trusted_users'])}/50 personas · "
                f"{len(settings['trusted_roles'])}/25 roles permitidos"
            ),
            inline=False,
        )
        embed.set_footer(
            text=(
                "El dueño es la única excepción total; la lista permitida activa "
                "la última defensa al doble del límite."
            )
        )
        await interaction.response.send_message(
            embed=embed,
            view=AntiNukePanel(self.bot, guild.id),
            ephemeral=True,
        )

    @app_commands.command(
        name="antinuke-global",
        description="Gestiona la lista blanca global de Anti-Nuke",
    )
    @app_commands.guild_only()
    async def antinuke_global(self, interaction: discord.Interaction) -> None:
        if not await self.bot.is_owner(interaction.user):
            await interaction.response.send_message(
                "Solo el dueño del bot puede gestionar la lista global.",
                ephemeral=True,
            )
            return
        users = sorted(self.bot.config_store.global_trusted_users())
        await interaction.response.send_message(
            embed=_global_whitelist_embed(users),
            view=GlobalWhitelistPanel(self.bot),
            ephemeral=True,
        )

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel: discord.abc.GuildChannel) -> None:
        await self._scan_audit_log(channel.guild)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        await self._scan_audit_log(channel.guild)

    @commands.Cog.listener()
    async def on_guild_channel_update(
        self, before: discord.abc.GuildChannel, after: discord.abc.GuildChannel
    ) -> None:
        await self._scan_audit_log(after.guild)

    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role) -> None:
        await self._scan_audit_log(role.guild)

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role) -> None:
        await self._scan_audit_log(role.guild)

    @commands.Cog.listener()
    async def on_guild_role_update(
        self, before: discord.Role, after: discord.Role
    ) -> None:
        await self._scan_audit_log(after.guild)

    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User) -> None:
        await self._scan_audit_log(guild)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        await self._scan_audit_log(member.guild)

    @commands.Cog.listener()
    async def on_member_update(
        self, before: discord.Member, after: discord.Member
    ) -> None:
        if before.roles != after.roles:
            await self._scan_audit_log(after.guild)

    @commands.Cog.listener()
    async def on_webhooks_update(self, channel: discord.abc.GuildChannel) -> None:
        await self._scan_audit_log(channel.guild)

    @commands.Cog.listener()
    async def on_guild_emojis_update(
        self,
        guild: discord.Guild,
        before: list[discord.Emoji],
        after: list[discord.Emoji],
    ) -> None:
        await self._scan_audit_log(guild)

    @commands.Cog.listener()
    async def on_guild_stickers_update(
        self,
        guild: discord.Guild,
        before: list[discord.GuildSticker],
        after: list[discord.GuildSticker],
    ) -> None:
        await self._scan_audit_log(guild)

    @commands.Cog.listener()
    async def on_thread_create(self, thread: discord.Thread) -> None:
        await self._scan_audit_log(thread.guild)

    @commands.Cog.listener()
    async def on_thread_delete(self, thread: discord.Thread) -> None:
        await self._scan_audit_log(thread.guild)

    @commands.Cog.listener()
    async def on_thread_update(
        self, before: discord.Thread, after: discord.Thread
    ) -> None:
        await self._scan_audit_log(after.guild)

    @commands.Cog.listener()
    async def on_guild_update(
        self, before: discord.Guild, after: discord.Guild
    ) -> None:
        await self._scan_audit_log(after)

    async def _scan_audit_log(self, guild: discord.Guild) -> None:
        settings = self.bot.config_store.get(guild.id, "antinuke")
        if not settings["enabled"]:
            return
        bot_member = guild.me
        if bot_member is None or not bot_member.guild_permissions.view_audit_log:
            if guild.id not in self._missing_audit_log_warning:
                logger.error(
                    "Anti-Nuke está activo pero falta Ver registro de auditoría en %s",
                    guild.id,
                )
                self._missing_audit_log_warning.add(guild.id)
            return

        async with self._scan_locks[guild.id]:
            for attempt in range(3):
                if attempt:
                    await asyncio.sleep(0.5)
                try:
                    entries = [
                        entry
                        async for entry in guild.audit_logs(
                            limit=100,
                            after=self._started_at - timedelta(seconds=1),
                        )
                    ]
                except discord.Forbidden:
                    logger.exception(
                        "Discord denegó acceso al registro de auditoría de %s", guild.id
                    )
                    return
                except discord.HTTPException:
                    logger.exception(
                        "No se pudo leer el registro de auditoría de %s", guild.id
                    )
                    return

                fresh_entries = [
                    entry
                    for entry in entries
                    if entry.id not in self._seen_audit_ids
                    and entry.created_at >= self._started_at
                    and entry.action in ACTION_POLICIES
                ]
                if not fresh_entries and attempt < 2:
                    continue
                self._seen_audit_ids.update(entry.id for entry in fresh_entries)
                if len(self._seen_audit_ids) > 5000:
                    self._seen_audit_ids = set(sorted(self._seen_audit_ids)[-2500:])
                for entry in sorted(fresh_entries, key=lambda item: item.created_at):
                    await self._process_entry(guild, entry, settings)
                return

    async def _process_entry(
        self, guild: discord.Guild, entry: discord.AuditLogEntry, settings: dict
    ) -> None:
        category, bucket = ACTION_POLICIES[entry.action]
        if category not in settings["categories"]:
            return
        actor_id = getattr(entry.user, "id", None)
        if (
            actor_id is None
            or self.bot.user is None
            or actor_id == self.bot.user.id
        ):
            return
        if actor_id == guild.owner_id:
            return

        actor = guild.get_member(actor_id)
        if actor is None:
            try:
                actor = await guild.fetch_member(actor_id)
            except discord.NotFound:
                return
            except discord.Forbidden:
                logger.warning(
                    "No se pudo obtener el miembro que ejecutó una acción en %s",
                    guild.id,
                )
                return
            except discord.HTTPException:
                logger.exception("No se pudo obtener el actor Anti-Nuke en %s", guild.id)
                return
        is_trusted = (
            actor_id in settings["trusted_users"]
            or actor_id in self.bot.config_store.global_trusted_users()
            or any(role.id in settings["trusted_roles"] for role in actor.roles)
        )

        threshold_key = THRESHOLD_KEYS[bucket]
        threshold = settings[threshold_key] * (2 if is_trusted else 1)
        triggered = self._tracker.record(
            guild.id,
            actor_id,
            bucket,
            entry.created_at.timestamp(),
            settings["window_seconds"],
            threshold,
        )
        if not triggered:
            return

        reason = (
            f"{threshold} acciones de {category} en {settings['window_seconds']} "
            f"segundos"
            + (" (última defensa)" if is_trusted else "")
        )
        await self._contain(guild, actor, settings["action_mode"], reason)

    async def _contain(
        self, guild: discord.Guild, actor: discord.Member, mode: str, reason: str
    ) -> None:
        if actor.id == guild.owner_id:
            return
        bot_member = guild.me
        if bot_member is None:
            return
        manageable_roles = [
            role
            for role in actor.roles
            if role != guild.default_role
            and not role.managed
            and role < bot_member.top_role
        ]
        if mode == "dangerous_roles":
            roles_to_remove = [
                role
                for role in manageable_roles
                if any(
                    getattr(role.permissions, permission)
                    for permission in DANGEROUS_PERMISSIONS
                )
            ]
        elif mode == "quarantine":
            roles_to_remove = manageable_roles
        else:
            roles_to_remove = []

        quarantine_role = None
        if mode == "quarantine":
            quarantine_role = discord.utils.get(
                [
                    role
                    for role in guild.roles
                    if role.name == "Nexus | Cuarentena"
                    and role.permissions.value == 0
                    and role < bot_member.top_role
                ],
                name="Nexus | Cuarentena",
            )
            if quarantine_role is None and bot_member.guild_permissions.manage_roles:
                try:
                    quarantine_role = await guild.create_role(
                        name="Nexus | Cuarentena",
                        permissions=discord.Permissions.none(),
                        reason="Rol de contención Anti-Nuke",
                    )
                except discord.Forbidden:
                    logger.warning("No se pudo crear el rol de cuarentena en %s", guild.id)
                except discord.HTTPException:
                    logger.exception("No se pudo crear el rol de cuarentena en %s", guild.id)

        previous_timeout = actor.timed_out_until
        try:
            action_id = await self.bot.config_store.create_antinuke_action(
                guild_id=guild.id,
                member_id=actor.id,
                role_ids=[role.id for role in roles_to_remove],
                previous_timeout_until=(
                    previous_timeout.isoformat() if previous_timeout else None
                ),
                quarantine_role_id=quarantine_role.id if quarantine_role else None,
                mode=mode,
                reason=reason,
            )
        except sqlite3.Error:
            logger.exception(
                "No se pudo guardar el estado restaurable Anti-Nuke en %s", guild.id
            )
            await self._notify_owner(
                guild,
                actor,
                reason,
                "No apliqué cambios porque no pude guardar un estado restaurable.",
                None,
            )
            return
        removed_count = 0
        timeout_applied = False
        try:
            if roles_to_remove:
                await actor.remove_roles(
                    *roles_to_remove,
                    reason=f"Anti-Nuke: {reason}",
                    atomic=True,
                )
                removed_count = len(roles_to_remove)
        except discord.Forbidden:
            logger.warning(
                "No se pudieron retirar roles de %s en el servidor %s",
                actor.id,
                guild.id,
            )
        except discord.HTTPException:
            logger.exception(
                "Error al retirar roles de %s en el servidor %s", actor.id, guild.id
            )

        if quarantine_role and quarantine_role not in actor.roles:
            try:
                await actor.add_roles(
                    quarantine_role, reason=f"Anti-Nuke: {reason}"
                )
            except discord.Forbidden:
                logger.warning(
                    "No se pudo asignar el rol de cuarentena en %s", guild.id
                )
            except discord.HTTPException:
                logger.exception("No se pudo asignar el rol de cuarentena en %s", guild.id)

        if mode in {"quarantine", "timeout"}:
            try:
                await actor.timeout(
                    timedelta(hours=24),
                    reason=f"Anti-Nuke: {reason}",
                )
                timeout_applied = True
            except discord.Forbidden:
                logger.warning(
                    "No se pudo aplicar timeout al actor %s en %s; revisa la jerarquía "
                    "de roles y Moderar miembros",
                    actor.id,
                    guild.id,
                )
            except discord.HTTPException:
                logger.exception(
                    "No se pudo aplicar timeout al actor %s en %s", actor.id, guild.id
                )

        outcome = (
            f"Modo: {ACTION_MODE_LABELS[mode]}\n"
            f"Roles retirados: {removed_count}\n"
            f"Timeout de 24 h: {'aplicado' if timeout_applied else 'no aplicado'}"
        )
        await self.bot._send_audit(
            guild,
            category="moderacion",
            title="Anti-Nuke activó la contención",
            description=f"Responsable: {actor.mention}\nMotivo: {reason}\n{outcome}",
            color=discord.Color.red(),
        )
        await self._notify_owner(guild, actor, reason, outcome, action_id)

    async def _notify_owner(
        self,
        guild: discord.Guild,
        actor: discord.Member,
        reason: str,
        outcome: str,
        action_id: int | None,
    ) -> None:
        owner = guild.get_member(guild.owner_id)
        if owner is None:
            try:
                owner = await self.bot.fetch_user(guild.owner_id)
            except discord.HTTPException:
                logger.exception("No se pudo obtener al dueño de %s", guild.id)
                return
        restore_note = (
            "El botón restaura los roles y el estado de timeout guardados. "
            "Discord no permite reconstruir automáticamente canales, roles u "
            "otros objetos borrados ni recuperar mensajes eliminados."
            if action_id is not None
            else "No se aplicó contención porque no pude guardar la información "
            "necesaria para restaurarla de forma segura."
        )
        embed = discord.Embed(
            title="⚠️ Anti-Nuke · Acción de emergencia",
            description=(
                f"Detecté actividad sospechosa de {actor} en **{guild.name}**.\n"
                f"**Motivo:** {reason}\n\n{outcome}\n\n{restore_note}"
            ),
            color=discord.Color.red(),
            timestamp=discord.utils.utcnow(),
        )
        view = None
        if action_id is not None:
            view = RestoreActionView(self.bot, action_id, guild.id, actor.id)
            self.bot.add_view(view)
        try:
            await owner.send(embed=embed, view=view)
        except discord.Forbidden:
            logger.warning(
                "No se pudo enviar la alerta Anti-Nuke por DM al dueño de %s", guild.id
            )
        except discord.HTTPException:
            logger.exception("No se pudo enviar la alerta Anti-Nuke al dueño de %s", guild.id)

    @staticmethod
    def required_permissions(mode: str) -> tuple[str, ...]:
        if mode == "quarantine":
            return ("view_audit_log", "manage_roles", "moderate_members")
        if mode == "timeout":
            return ("view_audit_log", "moderate_members")
        return ("view_audit_log", "manage_roles")


ACTION_MODE_LABELS = {
    "quarantine": "Quitar roles + rol Cuarentena + timeout",
    "timeout": "Timeout de 24 horas",
    "dangerous_roles": "Retirar roles con permisos peligrosos",
}
