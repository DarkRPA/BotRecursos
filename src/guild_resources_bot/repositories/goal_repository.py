"""Persistencia de objetivos de mejora."""

from datetime import datetime

import aiosqlite

from guild_resources_bot.domain.models import Goal, GoalStatus, ProgressBarColor
from guild_resources_bot.repositories.row_conversion import (
    read_datetime,
    read_int,
    read_optional_datetime,
    read_optional_int,
    read_text,
    require_last_row_id,
)
from guild_resources_bot.time_utils import format_timestamp

GOAL_COLUMNS: str = (
    "id, guild_id, name, description, status, panel_channel_id, panel_message_id, "
    "created_by_user_id, created_at, closed_by_user_id, closed_at, progress_bar_color"
)


def build_goal_from_row(row: aiosqlite.Row) -> Goal:
    """Convierte una fila de `goals` en un {@link Goal}."""
    return Goal(
        id=read_int(row, "id"),
        guild_id=read_int(row, "guild_id"),
        name=read_text(row, "name"),
        description=read_text(row, "description"),
        status=GoalStatus(read_text(row, "status")),
        panel_channel_id=read_optional_int(row, "panel_channel_id"),
        panel_message_id=read_optional_int(row, "panel_message_id"),
        created_by_user_id=read_int(row, "created_by_user_id"),
        created_at=read_datetime(row, "created_at"),
        closed_by_user_id=read_optional_int(row, "closed_by_user_id"),
        closed_at=read_optional_datetime(row, "closed_at"),
        progress_bar_color=ProgressBarColor(read_text(row, "progress_bar_color")),
    )


class GoalRepository:
    """Lectura y escritura de la tabla `goals`."""

    async def insert(
        self,
        connection: aiosqlite.Connection,
        guild_id: int,
        name: str,
        description: str,
        created_by_user_id: int,
        progress_bar_color: ProgressBarColor,
        now: datetime,
    ) -> int:
        """Crea un objetivo abierto y devuelve su ID."""
        cursor: aiosqlite.Cursor = await connection.execute(
            """
            INSERT INTO goals (guild_id, name, description, status, created_by_user_id, created_at, progress_bar_color)
            VALUES (?, ?, ?, 'OPEN', ?, ?, ?)
            """,
            (guild_id, name, description, created_by_user_id, format_timestamp(now), progress_bar_color.value),
        )
        return require_last_row_id(cursor.lastrowid)

    async def get_by_id(self, connection: aiosqlite.Connection, goal_id: int) -> Goal | None:
        """Busca un objetivo por su ID."""
        async with connection.execute(f"SELECT {GOAL_COLUMNS} FROM goals WHERE id = ?", (goal_id,)) as cursor:
            row: aiosqlite.Row | None = await cursor.fetchone()
        if row is None:
            return None
        return build_goal_from_row(row)

    async def find_open_by_name(self, connection: aiosqlite.Connection, guild_id: int, name: str) -> Goal | None:
        """Busca un objetivo abierto por nombre (sin distinguir mayúsculas)."""
        query: str = (
            f"SELECT {GOAL_COLUMNS} FROM goals WHERE guild_id = ? AND status = 'OPEN' AND name = ? COLLATE NOCASE"
        )
        async with connection.execute(query, (guild_id, name)) as cursor:
            row: aiosqlite.Row | None = await cursor.fetchone()
        if row is None:
            return None
        return build_goal_from_row(row)

    async def list_by_guild(self, connection: aiosqlite.Connection, guild_id: int, only_open: bool) -> list[Goal]:
        """Lista los objetivos del servidor, del más reciente al más antiguo."""
        query: str = f"SELECT {GOAL_COLUMNS} FROM goals WHERE guild_id = ?"
        if only_open:
            query += " AND status = 'OPEN'"
        query += " ORDER BY id DESC"
        goals: list[Goal] = []
        async with connection.execute(query, (guild_id,)) as cursor:
            async for row in cursor:
                goals.append(build_goal_from_row(row))
        return goals

    async def update_status(
        self,
        connection: aiosqlite.Connection,
        goal_id: int,
        status: GoalStatus,
        closed_by_user_id: int,
        now: datetime,
    ) -> None:
        """Cierra un objetivo como completado o cancelado."""
        await connection.execute(
            "UPDATE goals SET status = ?, closed_by_user_id = ?, closed_at = ? WHERE id = ?",
            (status.value, closed_by_user_id, format_timestamp(now), goal_id),
        )

    async def update_panel_location(
        self, connection: aiosqlite.Connection, goal_id: int, channel_id: int, message_id: int
    ) -> None:
        """Guarda dónde está publicado el panel del objetivo."""
        await connection.execute(
            "UPDATE goals SET panel_channel_id = ?, panel_message_id = ? WHERE id = ?",
            (channel_id, message_id, goal_id),
        )

    async def update_progress_bar_color(
        self, connection: aiosqlite.Connection, goal_id: int, progress_bar_color: ProgressBarColor
    ) -> None:
        """Cambia el color de las barras de progreso del objetivo."""
        await connection.execute(
            "UPDATE goals SET progress_bar_color = ? WHERE id = ?", (progress_bar_color.value, goal_id)
        )
