import json
from datetime import datetime
from typing import Any

import aiosqlite

DEFAULTS: dict[str, dict[str, Any]] = {
    "antispam": {
        "enabled": False,
        "max_messages": 6,
        "interval_seconds": 8,
        "timeout_minutes": 5,
    },
    "antiraid": {
        "enabled": False,
        "join_threshold": 10,
        "interval_seconds": 30,
    },
    "enlaces": {
        "enabled": False,
        "allowed_domains": [],
    },
    "menciones": {
        "enabled": False,
        "max_mentions": 5,
        "timeout_minutes": 1,
    },
    "antinuke": {
        "enabled": False,
        "window_seconds": 10,
        "delete_threshold": 3,
        "member_remove_threshold": 5,
        "channel_create_threshold": 12,
        "other_threshold": 5,
        "action_mode": "quarantine",
        "categories": [
            "canales",
            "roles",
            "expulsiones",
            "webhooks",
            "emojis_stickers",
            "hilos",
            "servidor",
        ],
        "trusted_users": [],
        "trusted_roles": [],
    },
    "registros": {
        "enabled": False,
        "channel_id": None,
        "categories": [
            "miembros",
            "mensajes",
            "canales",
            "roles",
            "emojis_stickers",
            "voz",
            "moderacion",
            "servidor",
        ],
    },
}


class ConfigStore:
    def __init__(self, path: str = "nexus.db") -> None:
        self.path = path
        self._cache: dict[int, dict[str, dict[str, Any]]] = {}
        self._global_trusted_users: set[int] = set()

    async def initialize(self) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS guild_config (
                    guild_id INTEGER NOT NULL,
                    feature TEXT NOT NULL,
                    settings TEXT NOT NULL,
                    PRIMARY KEY (guild_id, feature)
                )
                """
            )
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS antinuke_actions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER NOT NULL,
                    member_id INTEGER NOT NULL,
                    role_ids TEXT NOT NULL,
                    previous_timeout_until TEXT,
                    quarantine_role_id INTEGER,
                    mode TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    restored INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS antinuke_global_whitelist (
                    user_id INTEGER PRIMARY KEY
                )
                """
            )
            async with db.execute(
                "SELECT guild_id, feature, settings FROM guild_config"
            ) as cursor:
                async for guild_id, feature, settings in cursor:
                    self._cache.setdefault(guild_id, {})[feature] = json.loads(settings)
            async with db.execute(
                "SELECT user_id FROM antinuke_global_whitelist"
            ) as cursor:
                self._global_trusted_users = {
                    row[0] async for row in cursor
                }
            await db.commit()

    def get(self, guild_id: int, feature: str) -> dict[str, Any]:
        defaults = DEFAULTS[feature]
        stored = self._cache.get(guild_id, {}).get(feature, {})
        return {**defaults, **stored}

    async def update(self, guild_id: int, feature: str, **changes: Any) -> dict[str, Any]:
        if feature not in DEFAULTS:
            raise ValueError(f"Característica desconocida: {feature}")
        settings = self.get(guild_id, feature)
        settings.update(changes)
        serialized = json.dumps(settings, separators=(",", ":"), ensure_ascii=True)
        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                """
                INSERT INTO guild_config (guild_id, feature, settings)
                VALUES (?, ?, ?)
                ON CONFLICT(guild_id, feature)
                DO UPDATE SET settings = excluded.settings
                """,
                (guild_id, feature, serialized),
            )
            await db.commit()
        self._cache.setdefault(guild_id, {})[feature] = settings
        return settings

    async def create_antinuke_action(
        self,
        *,
        guild_id: int,
        member_id: int,
        role_ids: list[int],
        previous_timeout_until: str | None,
        quarantine_role_id: int | None,
        mode: str,
        reason: str,
    ) -> int:
        async with aiosqlite.connect(self.path) as db:
            async with db.execute(
                """
                INSERT INTO antinuke_actions (
                    guild_id, member_id, role_ids, previous_timeout_until,
                    quarantine_role_id, mode, reason, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    guild_id,
                    member_id,
                    json.dumps(role_ids),
                    previous_timeout_until,
                    quarantine_role_id,
                    mode,
                    reason,
                    datetime.now().astimezone().isoformat(),
                ),
            ) as cursor:
                action_id = cursor.lastrowid
            await db.commit()
        if action_id is None:
            raise RuntimeError("No se pudo guardar la acción Anti-Nuke.")
        return int(action_id)

    async def get_antinuke_action(self, action_id: int) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.path) as db:
            async with db.execute(
                """
                SELECT id, guild_id, member_id, role_ids, previous_timeout_until,
                       quarantine_role_id, mode, reason, created_at, restored
                FROM antinuke_actions WHERE id = ?
                """,
                (action_id,),
            ) as cursor:
                row = await cursor.fetchone()
        if row is None:
            return None
        return {
            "id": row[0],
            "guild_id": row[1],
            "member_id": row[2],
            "role_ids": json.loads(row[3]),
            "previous_timeout_until": row[4],
            "quarantine_role_id": row[5],
            "mode": row[6],
            "reason": row[7],
            "created_at": row[8],
            "restored": bool(row[9]),
        }

    async def pending_antinuke_actions(self) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.path) as db:
            async with db.execute(
                """
                SELECT id, guild_id, member_id, role_ids, previous_timeout_until,
                       quarantine_role_id, mode, reason, created_at, restored
                FROM antinuke_actions WHERE restored = 0 ORDER BY id DESC LIMIT 500
                """
            ) as cursor:
                rows = await cursor.fetchall()
        return [
            {
                "id": row[0],
                "guild_id": row[1],
                "member_id": row[2],
                "role_ids": json.loads(row[3]),
                "previous_timeout_until": row[4],
                "quarantine_role_id": row[5],
                "mode": row[6],
                "reason": row[7],
                "created_at": row[8],
                "restored": bool(row[9]),
            }
            for row in rows
        ]

    async def mark_antinuke_action_restored(self, action_id: int) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                "UPDATE antinuke_actions SET restored = 1 WHERE id = ?",
                (action_id,),
            )
            await db.commit()

    def global_trusted_users(self) -> set[int]:
        return set(self._global_trusted_users)

    async def set_global_trusted_users(self, user_ids: list[int]) -> None:
        normalized = sorted(set(user_ids))
        async with aiosqlite.connect(self.path) as db:
            await db.execute("DELETE FROM antinuke_global_whitelist")
            await db.executemany(
                "INSERT INTO antinuke_global_whitelist (user_id) VALUES (?)",
                [(user_id,) for user_id in normalized],
            )
            await db.commit()
        self._global_trusted_users = set(normalized)
