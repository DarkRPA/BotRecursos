"""Persistencia de la configuración de permisos por servidor."""

from datetime import datetime

import aiosqlite

from guild_resources_bot.domain.models import GuildSettings
from guild_resources_bot.repositories.row_conversion import read_int, read_optional_int
from guild_resources_bot.time_utils import format_timestamp


class GuildSettingsRepository:
    """Lectura y escritura de la tabla `guild_settings`."""

    async def get(self, connection: aiosqlite.Connection, guild_id: int) -> GuildSettings:
        """Devuelve la configuración del servidor, o una vacía si nunca se ha configurado."""
        query: str = "SELECT guild_id, manager_role_id, contributor_role_id FROM guild_settings WHERE guild_id = ?"
        async with connection.execute(query, (guild_id,)) as cursor:
            row: aiosqlite.Row | None = await cursor.fetchone()
        if row is None:
            return GuildSettings(guild_id=guild_id, manager_role_id=None, contributor_role_id=None)
        return GuildSettings(
            guild_id=read_int(row, "guild_id"),
            manager_role_id=read_optional_int(row, "manager_role_id"),
            contributor_role_id=read_optional_int(row, "contributor_role_id"),
        )

    async def save(self, connection: aiosqlite.Connection, settings: GuildSettings, now: datetime) -> None:
        """Crea o actualiza la configuración del servidor."""
        timestamp: str = format_timestamp(now)
        await connection.execute(
            """
            INSERT INTO guild_settings (guild_id, manager_role_id, contributor_role_id, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (guild_id) DO UPDATE SET
                manager_role_id = excluded.manager_role_id,
                contributor_role_id = excluded.contributor_role_id,
                updated_at = excluded.updated_at
            """,
            (settings.guild_id, settings.manager_role_id, settings.contributor_role_id, timestamp, timestamp),
        )
