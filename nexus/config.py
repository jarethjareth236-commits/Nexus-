import json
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
            async with db.execute(
                "SELECT guild_id, feature, settings FROM guild_config"
            ) as cursor:
                async for guild_id, feature, settings in cursor:
                    self._cache.setdefault(guild_id, {})[feature] = json.loads(settings)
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
