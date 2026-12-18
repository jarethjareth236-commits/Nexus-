import logging
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

logger = logging.getLogger(__name__)


def _bot_can_act(
    action: str,
    bot_member: discord.Member,
    channel: discord.TextChannel | None = None,
) -> bool:
    permissions = bot_member.guild_permissions
    if action == "ban":
        return permissions.ban_members
    if action == "kick":
        return permissions.kick_members
    if action == "timeout":
        return permissions.moderate_members
    if action == "purge" and channel is not None:
        channel_permissions = channel.permissions_for(bot_member)
        return (
            channel_permissions.view_channel
            and channel_permissions.manage_messages
            and channel_permissions.read_message_history
        )
    return False


class ModerationConfirmation(discord.ui.View):
    def __init__(
        self,
        *,
        moderator_id: int,
        action: str,
        target: discord.Member | None = None,
        reason: str,
        duration_minutes: int = 0,
        channel: discord.TextChannel | None = None,
        amount: int = 0,
    ) -> None:
        super().__init__(timeout=60)
        self.moderator_id = moderator_id
        self.action = action
        self.target = target
        self.reason = reason
        self.duration_minutes = duration_minutes
        self.channel = channel
        self.amount = amount

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.moderator_id:
            return True
        await interaction.response.send_message(
            "Solo quien inició esta acción puede confirmarla.", ephemeral=True
        )
        return False

    @discord.ui.button(label="Confirmar", style=discord.ButtonStyle.danger)
    async def confirm(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(
                "Este panel solo funciona dentro de un servidor.", ephemeral=True
            )
            return

        member = interaction.user
        if not isinstance(member, discord.Member):
            await interaction.response.send_message(
                "No pude verificar tus permisos en este servidor.", ephemeral=True
            )
            return

        if self.target is not None and not ModerationCommands._valid_target(
            guild, member, self.target
        ):
            await interaction.response.send_message(
                "La jerarquía de roles cambió; no se realizó la acción.",
                ephemeral=True,
            )
            return

        if not self._has_permission(member):
            await interaction.response.send_message(
                "Ya no tienes el permiso necesario para realizar esta acción.",
                ephemeral=True,
            )
            return

        bot_member = guild.me
        if bot_member is None or not _bot_can_act(
            self.action, bot_member, self.channel
        ):
            await interaction.response.send_message(
                "Al bot le falta el permiso necesario para realizar esta acción.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True)
        try:
            if self.action == "ban":
                if self.target is None:
                    raise RuntimeError("Falta el usuario que se debe banear.")
                await guild.ban(self.target, reason=self.reason)
                result = f"{self.target.mention} fue baneado."
            elif self.action == "kick":
                if self.target is None:
                    raise RuntimeError("Falta el usuario que se debe expulsar.")
                await self.target.kick(reason=self.reason)
                result = f"{self.target.mention} fue expulsado."
            elif self.action == "timeout":
                if self.target is None:
                    raise RuntimeError("Falta el usuario que se debe silenciar.")
                await self.target.timeout(
                    timedelta(minutes=self.duration_minutes), reason=self.reason
                )
                result = (
                    f"{self.target.mention} recibió timeout por "
                    f"{self.duration_minutes} minutos."
                )
            elif self.action == "purge":
                if self.channel is None:
                    raise RuntimeError("Falta el canal donde se borrarán mensajes.")
                deleted = await self.channel.purge(
                    limit=self.amount, reason=self.reason
                )
                result = f"Se eliminaron {len(deleted)} mensajes."
            else:
                raise RuntimeError(f"Acción de moderación desconocida: {self.action}")
        except discord.Forbidden:
            logger.warning(
                "Discord denegó la acción %s en el servidor %s",
                self.action,
                guild.id,
            )
            await interaction.followup.send(
                "Discord denegó la acción. Revisa mis permisos y la jerarquía de roles.",
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return
        except discord.HTTPException:
            logger.exception(
                "Falló la acción %s en el servidor %s", self.action, guild.id
            )
            await interaction.followup.send(
                "Discord no pudo completar la acción. Inténtalo de nuevo más tarde.",
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return

        self.disable_all_items()
        try:
            await interaction.edit_original_response(view=self)
        except discord.HTTPException:
            logger.warning("No se pudo cerrar el panel de moderación")
        await interaction.followup.send(
            result,
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    def _has_permission(self, member: discord.Member) -> bool:
        permissions = member.guild_permissions
        if self.action == "ban":
            return permissions.ban_members
        if self.action == "kick":
            return permissions.kick_members
        if self.action == "timeout":
            return permissions.moderate_members
        if self.action == "purge":
            return bool(
                self.channel
                and self.channel.permissions_for(member).view_channel
                and self.channel.permissions_for(member).manage_messages
            )
        return False

    @discord.ui.button(label="Cancelar", style=discord.ButtonStyle.secondary)
    async def cancel(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        self.disable_all_items()
        await interaction.response.edit_message(
            content="Acción cancelada.", embed=None, view=self
        )


class ModerationCommands(commands.Cog):
    def __init__(self, bot) -> None:
        self.bot = bot

    async def _open_confirmation(
        self,
        interaction: discord.Interaction,
        *,
        action: str,
        description: str,
        target: discord.Member | None = None,
        reason: str,
        duration_minutes: int = 0,
        channel: discord.TextChannel | None = None,
        amount: int = 0,
    ) -> None:
        if interaction.guild is None or not isinstance(
            interaction.user, discord.Member
        ):
            await interaction.response.send_message(
                "Este comando solo funciona dentro de un servidor.", ephemeral=True
            )
            return
        actor = interaction.user
        permission_name = {
            "ban": "ban_members",
            "kick": "kick_members",
            "timeout": "moderate_members",
            "purge": "manage_messages",
        }[action]
        if not getattr(actor.guild_permissions, permission_name):
            await interaction.response.send_message(
                "No tienes el permiso necesario para realizar esta acción.",
                ephemeral=True,
            )
            return
        if len(reason) > 512:
            await interaction.response.send_message(
                "El motivo no puede superar 512 caracteres.", ephemeral=True
            )
            return
        if action == "purge" and channel is not None:
            channel_permissions = channel.permissions_for(actor)
            if not (
                channel_permissions.view_channel
                and channel_permissions.manage_messages
            ):
                await interaction.response.send_message(
                    "Necesitas ver el canal y gestionar sus mensajes para usar "
                    "este comando allí.",
                    ephemeral=True,
                )
                return
        if target is not None and not self._valid_target(
            interaction.guild, actor, target
        ):
            await interaction.response.send_message(
                "No puedes moderar al dueño del servidor, a ti mismo ni a alguien "
                "con un rol igual o superior al tuyo o al del bot.",
                ephemeral=True,
            )
            return

        bot_member = interaction.guild.me
        if bot_member is None or not _bot_can_act(action, bot_member, channel):
            await interaction.response.send_message(
                "Al bot le falta el permiso necesario para realizar esta acción.",
                ephemeral=True,
            )
            return

        embed = discord.Embed(
            title=f"Confirmar · {action.capitalize()}",
            description=description,
            color=discord.Color.orange(),
        )
        embed.add_field(name="Motivo", value=reason[:1024], inline=False)
        await interaction.response.send_message(
            embed=embed,
            view=ModerationConfirmation(
                moderator_id=interaction.user.id,
                action=action,
                target=target,
                reason=reason,
                duration_minutes=duration_minutes,
                channel=channel,
                amount=amount,
            ),
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @staticmethod
    def _valid_target(
        guild: discord.Guild, moderator: discord.Member, target: discord.Member
    ) -> bool:
        bot_member = guild.me
        if target.id in {guild.owner_id, moderator.id} or bot_member is None:
            return False
        if target.top_role >= bot_member.top_role:
            return False
        return moderator.id == guild.owner_id or target.top_role < moderator.top_role

    @app_commands.command(name="ban", description="Abre la confirmación para banear")
    @app_commands.guild_only()
    @app_commands.default_permissions(ban_members=True)
    async def ban(
        self,
        interaction: discord.Interaction,
        usuario: discord.Member,
        motivo: str = "Sin motivo especificado",
    ) -> None:
        await self._open_confirmation(
            interaction,
            action="ban",
            description=f"Se baneará a {usuario.mention}.",
            target=usuario,
            reason=motivo,
        )

    @app_commands.command(name="kick", description="Abre la confirmación para expulsar")
    @app_commands.guild_only()
    @app_commands.default_permissions(kick_members=True)
    async def kick(
        self,
        interaction: discord.Interaction,
        usuario: discord.Member,
        motivo: str = "Sin motivo especificado",
    ) -> None:
        await self._open_confirmation(
            interaction,
            action="kick",
            description=f"Se expulsará a {usuario.mention}.",
            target=usuario,
            reason=motivo,
        )

    @app_commands.command(name="mute", description="Abre la confirmación para aplicar timeout")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    async def mute(
        self,
        interaction: discord.Interaction,
        usuario: discord.Member,
        minutos: app_commands.Range[int, 1, 40320],
        motivo: str = "Sin motivo especificado",
    ) -> None:
        await self._open_confirmation(
            interaction,
            action="timeout",
            description=f"Se aplicará timeout a {usuario.mention} por {minutos} minutos.",
            target=usuario,
            reason=motivo,
            duration_minutes=minutos,
        )

    @app_commands.command(name="purge", description="Abre la confirmación para borrar mensajes")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    async def purge(
        self,
        interaction: discord.Interaction,
        cantidad: app_commands.Range[int, 1, 100],
        canal: discord.TextChannel | None = None,
        motivo: str = "Limpieza solicitada por moderación",
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "Este comando solo funciona dentro de un servidor.", ephemeral=True
            )
            return
        target_channel = canal or interaction.channel
        if not isinstance(target_channel, discord.TextChannel):
            await interaction.response.send_message(
                "Selecciona un canal de texto válido.", ephemeral=True
            )
            return
        await self._open_confirmation(
            interaction,
            action="purge",
            description=f"Se intentarán borrar hasta {cantidad} mensajes en "
            f"{target_channel.mention}.",
            reason=motivo,
            channel=target_channel,
            amount=cantidad,
        )
