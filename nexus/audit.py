import discord
from discord.ext import commands


class AuditLogEvents(commands.Cog):
    def __init__(self, bot) -> None:
        self.bot = bot

    async def _record(
        self,
        guild: discord.Guild,
        category: str,
        title: str,
        description: str,
        *,
        color: discord.Color = discord.Color.blurple(),
        fields: list[tuple[str, str, bool]] | None = None,
    ) -> None:
        await self.bot._send_audit(
            guild,
            category=category,
            title=title,
            description=description,
            color=color,
            fields=fields,
        )

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        await self._record(
            member.guild,
            "miembros",
            "Bienvenida",
            f"{member.mention} se unió al servidor.",
            color=discord.Color.green(),
            fields=[
                ("Cuenta creada", discord.utils.format_dt(member.created_at, "F"), True)
            ],
        )

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        await self._record(
            member.guild,
            "miembros",
            "Miembro salió",
            f"{member} salió o fue expulsado del servidor.",
            color=discord.Color.orange(),
            fields=[("Usuario ID", str(member.id), True)],
        )

    @commands.Cog.listener()
    async def on_member_update(
        self, before: discord.Member, after: discord.Member
    ) -> None:
        changes = []
        if before.nick != after.nick:
            changes.append(
                ("Apodo anterior", before.nick or "Sin apodo", True)
            )
            changes.append(("Apodo nuevo", after.nick or "Sin apodo", True))

        before_roles = {role.id: role for role in before.roles if role != before.guild.default_role}
        after_roles = {role.id: role for role in after.roles if role != after.guild.default_role}
        added = [role.mention for key, role in after_roles.items() if key not in before_roles]
        removed = [role.mention for key, role in before_roles.items() if key not in after_roles]
        if added:
            changes.append(("Roles añadidos", ", ".join(added), False))
        if removed:
            changes.append(("Roles retirados", ", ".join(removed), False))
        if changes:
            await self._record(
                after.guild,
                "miembros",
                "Miembro actualizado",
                f"Se actualizaron los datos de {after.mention}.",
                fields=changes,
            )

    @commands.Cog.listener()
    async def on_message_edit(
        self, before: discord.Message, after: discord.Message
    ) -> None:
        if after.guild is None or before.content == after.content:
            return
        await self._record(
            after.guild,
            "mensajes",
            "Mensaje editado",
            f"Un mensaje de {after.author.mention} fue editado en {after.channel.mention}.",
            fields=[("ID del mensaje", str(after.id), True)],
        )

    @commands.Cog.listener()
    async def on_raw_message_delete(
        self, payload: discord.RawMessageDeleteEvent
    ) -> None:
        if payload.guild_id is None:
            return
        guild = self.bot.get_guild(payload.guild_id)
        if guild is None:
            return
        message = payload.cached_message
        channel = guild.get_channel(payload.channel_id)
        author = message.author.mention if message else "No disponible (fuera de caché)"
        channel_label = channel.mention if channel else f"canal `{payload.channel_id}`"
        await self._record(
            guild,
            "mensajes",
            "Mensaje eliminado",
            f"Se eliminó un mensaje de {author} en {channel_label}.",
            color=discord.Color.red(),
            fields=[("ID del mensaje", str(payload.message_id), True)],
        )

    @commands.Cog.listener()
    async def on_raw_bulk_message_delete(
        self, payload: discord.RawBulkMessageDeleteEvent
    ) -> None:
        if payload.guild_id is None:
            return
        guild = self.bot.get_guild(payload.guild_id)
        if guild is None:
            return
        channel = guild.get_channel(payload.channel_id)
        channel_label = channel.mention if channel else f"canal `{payload.channel_id}`"
        await self._record(
            guild,
            "mensajes",
            "Mensajes eliminados en bloque",
            f"Se eliminaron {len(payload.message_ids)} mensajes de {channel_label}.",
            color=discord.Color.red(),
            fields=[("Cantidad", str(len(payload.message_ids)), True)],
        )

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel: discord.abc.GuildChannel) -> None:
        await self._record(
            channel.guild,
            "canales",
            "Canal creado",
            f"Se creó {channel.mention}.",
            color=discord.Color.green(),
        )

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        await self._record(
            channel.guild,
            "canales",
            "Canal eliminado",
            f"Se eliminó el canal `#{channel.name}`.",
            color=discord.Color.red(),
            fields=[("ID del canal", str(channel.id), True)],
        )

    @commands.Cog.listener()
    async def on_thread_create(self, thread: discord.Thread) -> None:
        await self._record(
            thread.guild,
            "canales",
            "Hilo creado",
            f"Se creó el hilo {thread.mention} en {thread.parent.mention}.",
            color=discord.Color.green(),
        )

    @commands.Cog.listener()
    async def on_thread_delete(self, thread: discord.Thread) -> None:
        await self._record(
            thread.guild,
            "canales",
            "Hilo eliminado",
            f"Se eliminó el hilo `#{thread.name}`.",
            color=discord.Color.red(),
            fields=[("ID del hilo", str(thread.id), True)],
        )

    @commands.Cog.listener()
    async def on_thread_update(
        self, before: discord.Thread, after: discord.Thread
    ) -> None:
        changes = []
        if before.name != after.name:
            changes.extend(
                [("Nombre anterior", before.name, True), ("Nombre nuevo", after.name, True)]
            )
        if before.archived != after.archived:
            changes.append(
                (
                    "Estado",
                    "Hilo archivado" if after.archived else "Hilo desarchivado",
                    False,
                )
            )
        if before.locked != after.locked:
            changes.append(
                ("Bloqueo", "Hilo bloqueado" if after.locked else "Hilo desbloqueado", False)
            )
        if changes:
            await self._record(
                after.guild,
                "canales",
                "Hilo actualizado",
                f"Se actualizaron los ajustes de {after.mention}.",
                fields=changes,
            )

    @commands.Cog.listener()
    async def on_guild_channel_update(
        self, before: discord.abc.GuildChannel, after: discord.abc.GuildChannel
    ) -> None:
        old_everyone = before.overwrites_for(before.guild.default_role)
        new_everyone = after.overwrites_for(after.guild.default_role)
        changes = []
        if before.name != after.name:
            changes.append(("Nombre anterior", before.name, True))
            changes.append(("Nombre nuevo", after.name, True))
        if old_everyone.view_channel != new_everyone.view_channel:
            visibility = (
                "Canal ocultado/bloqueado"
                if new_everyone.view_channel is False
                else "Canal visible/desbloqueado"
            )
            changes.append(("Visibilidad", visibility, False))
        if old_everyone.send_messages != new_everyone.send_messages:
            access = (
                "Canal bloqueado para enviar mensajes"
                if new_everyone.send_messages is False
                else "Canal desbloqueado para enviar mensajes"
            )
            changes.append(("Permiso de mensajes", access, False))
        if not changes:
            changes.append(("Cambio", "Se modificaron los ajustes del canal.", False))
        await self._record(
            after.guild,
            "canales",
            "Canal actualizado",
            f"Se actualizaron los ajustes de {after.mention}.",
            fields=changes,
        )

    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role) -> None:
        await self._record(
            role.guild,
            "roles",
            "Rol creado",
            f"Se creó el rol {role.mention}.",
            color=discord.Color.green(),
            fields=[("ID del rol", str(role.id), True)],
        )

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role) -> None:
        await self._record(
            role.guild,
            "roles",
            "Rol eliminado",
            f"Se eliminó el rol `{role.name}`.",
            color=discord.Color.red(),
            fields=[("ID del rol", str(role.id), True)],
        )

    @commands.Cog.listener()
    async def on_guild_role_update(
        self, before: discord.Role, after: discord.Role
    ) -> None:
        changes = []
        if before.name != after.name:
            changes.extend(
                [("Nombre anterior", before.name, True), ("Nombre nuevo", after.name, True)]
            )
        if before.permissions != after.permissions:
            changes.append(("Permisos", "Se modificaron los permisos del rol.", False))
        if before.color != after.color:
            changes.append(("Color", "Se modificó el color del rol.", False))
        if before.mentionable != after.mentionable:
            changes.append(
                ("Mencionable", "Se modificó si el rol se puede mencionar.", False)
            )
        if changes:
            await self._record(
                after.guild,
                "roles",
                "Rol actualizado",
                f"Se actualizaron los ajustes de {after.mention}.",
                fields=changes,
            )

    @commands.Cog.listener()
    async def on_guild_emojis_update(
        self,
        guild: discord.Guild,
        before: list[discord.Emoji],
        after: list[discord.Emoji],
    ) -> None:
        old = {emoji.id: emoji for emoji in before}
        new = {emoji.id: emoji for emoji in after}
        added = [emoji.name for key, emoji in new.items() if key not in old]
        removed = [emoji.name for key, emoji in old.items() if key not in new]
        renamed = [
            f"{old[key].name} → {emoji.name}"
            for key, emoji in new.items()
            if key in old and old[key].name != emoji.name
        ]
        changes = []
        if added:
            changes.append(("Añadidos", ", ".join(added), False))
        if removed:
            changes.append(("Eliminados", ", ".join(removed), False))
        if renamed:
            changes.append(("Renombrados", ", ".join(renamed), False))
        if changes:
            await self._record(
                guild,
                "emojis_stickers",
                "Emojis actualizados",
                "Cambios en los emojis personalizados del servidor.",
                fields=changes,
            )

    @commands.Cog.listener()
    async def on_guild_stickers_update(
        self,
        guild: discord.Guild,
        before: list[discord.GuildSticker],
        after: list[discord.GuildSticker],
    ) -> None:
        old = {sticker.id: sticker for sticker in before}
        new = {sticker.id: sticker for sticker in after}
        added = [sticker.name for key, sticker in new.items() if key not in old]
        removed = [sticker.name for key, sticker in old.items() if key not in new]
        renamed = [
            f"{old[key].name} → {sticker.name}"
            for key, sticker in new.items()
            if key in old and old[key].name != sticker.name
        ]
        changes = []
        if added:
            changes.append(("Añadidos", ", ".join(added), False))
        if removed:
            changes.append(("Eliminados", ", ".join(removed), False))
        if renamed:
            changes.append(("Renombrados", ", ".join(renamed), False))
        if changes:
            await self._record(
                guild,
                "emojis_stickers",
                "Stickers actualizados",
                "Cambios en los stickers del servidor.",
                fields=changes,
            )

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        if before.channel == after.channel:
            return
        if before.channel is None:
            description = f"{member.mention} entró a {after.channel.mention}."
            title = "Entrada a canal de voz"
        elif after.channel is None:
            description = f"{member.mention} salió de {before.channel.mention}."
            title = "Salida de canal de voz"
        else:
            description = (
                f"{member.mention} se movió de {before.channel.mention} "
                f"a {after.channel.mention}."
            )
            title = "Cambio de canal de voz"
        await self._record(member.guild, "voz", title, description)

    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User) -> None:
        await self._record(
            guild,
            "moderacion",
            "Usuario baneado",
            f"{user.mention} fue baneado del servidor.",
            color=discord.Color.red(),
            fields=[("Usuario ID", str(user.id), True)],
        )

    @commands.Cog.listener()
    async def on_member_unban(self, guild: discord.Guild, user: discord.User) -> None:
        await self._record(
            guild,
            "moderacion",
            "Usuario desbaneado",
            f"{user.mention} fue desbaneado del servidor.",
            color=discord.Color.green(),
            fields=[("Usuario ID", str(user.id), True)],
        )

    @commands.Cog.listener()
    async def on_guild_update(
        self, before: discord.Guild, after: discord.Guild
    ) -> None:
        changes = []
        if before.name != after.name:
            changes.extend(
                [("Nombre anterior", before.name, True), ("Nombre nuevo", after.name, True)]
            )
        if before.icon != after.icon:
            changes.append(("Icono", "Se modificó el icono del servidor.", False))
        if changes:
            await self._record(
                after,
                "servidor",
                "Servidor actualizado",
                "Se modificaron los ajustes del servidor.",
                fields=changes,
            )
