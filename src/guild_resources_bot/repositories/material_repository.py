"""Persistencia de los materiales requeridos por cada objetivo."""

from datetime import datetime

import aiosqlite

from guild_resources_bot.domain.models import GoalMaterial, ProgressBarColor
from guild_resources_bot.repositories.row_conversion import read_bool, read_int, read_text, require_last_row_id
from guild_resources_bot.time_utils import format_timestamp

MATERIAL_COLUMNS: str = "id, goal_id, material_name, required_quantity, is_removed, progress_bar_color"


def build_material_from_row(row: aiosqlite.Row) -> GoalMaterial:
    """Convierte una fila de `goal_materials` en un {@link GoalMaterial}."""
    return GoalMaterial(
        id=read_int(row, "id"),
        goal_id=read_int(row, "goal_id"),
        material_name=read_text(row, "material_name"),
        required_quantity=read_int(row, "required_quantity"),
        is_removed=read_bool(row, "is_removed"),
        progress_bar_color=ProgressBarColor(read_text(row, "progress_bar_color")),
    )


class MaterialRepository:
    """Lectura y escritura de la tabla `goal_materials`."""

    async def insert(
        self,
        connection: aiosqlite.Connection,
        goal_id: int,
        material_name: str,
        required_quantity: int,
        progress_bar_color: ProgressBarColor,
        now: datetime,
    ) -> int:
        """Añade un material a un objetivo y devuelve su ID."""
        timestamp: str = format_timestamp(now)
        cursor: aiosqlite.Cursor = await connection.execute(
            """
            INSERT INTO goal_materials
                (goal_id, material_name, required_quantity, progress_bar_color, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (goal_id, material_name, required_quantity, progress_bar_color.value, timestamp, timestamp),
        )
        return require_last_row_id(cursor.lastrowid)

    async def get_by_id(self, connection: aiosqlite.Connection, material_id: int) -> GoalMaterial | None:
        """Busca un material por su ID (incluidos los retirados)."""
        query: str = f"SELECT {MATERIAL_COLUMNS} FROM goal_materials WHERE id = ?"
        async with connection.execute(query, (material_id,)) as cursor:
            row: aiosqlite.Row | None = await cursor.fetchone()
        if row is None:
            return None
        return build_material_from_row(row)

    async def find_active_by_name(
        self, connection: aiosqlite.Connection, goal_id: int, material_name: str
    ) -> GoalMaterial | None:
        """Busca un material activo del objetivo por nombre (sin distinguir mayúsculas)."""
        query: str = (
            f"SELECT {MATERIAL_COLUMNS} FROM goal_materials "
            "WHERE goal_id = ? AND is_removed = 0 AND material_name = ? COLLATE NOCASE"
        )
        async with connection.execute(query, (goal_id, material_name)) as cursor:
            row: aiosqlite.Row | None = await cursor.fetchone()
        if row is None:
            return None
        return build_material_from_row(row)

    async def list_active_by_goal(self, connection: aiosqlite.Connection, goal_id: int) -> list[GoalMaterial]:
        """Lista los materiales activos del objetivo en el orden en que se añadieron."""
        query: str = f"SELECT {MATERIAL_COLUMNS} FROM goal_materials WHERE goal_id = ? AND is_removed = 0 ORDER BY id"
        materials: list[GoalMaterial] = []
        async with connection.execute(query, (goal_id,)) as cursor:
            async for row in cursor:
                materials.append(build_material_from_row(row))
        return materials

    async def update_required_quantity(
        self, connection: aiosqlite.Connection, material_id: int, required_quantity: int, now: datetime
    ) -> None:
        """Cambia la cantidad requerida de un material."""
        await connection.execute(
            "UPDATE goal_materials SET required_quantity = ?, updated_at = ? WHERE id = ?",
            (required_quantity, format_timestamp(now), material_id),
        )

    async def mark_removed(self, connection: aiosqlite.Connection, material_id: int, now: datetime) -> None:
        """Retira un material del objetivo sin borrarlo (sus aportaciones se conservan)."""
        await connection.execute(
            "UPDATE goal_materials SET is_removed = 1, updated_at = ? WHERE id = ?",
            (format_timestamp(now), material_id),
        )

    async def update_progress_bar_color(
        self, connection: aiosqlite.Connection, material_id: int, progress_bar_color: ProgressBarColor, now: datetime
    ) -> None:
        """Cambia el color de la barra de un material."""
        await connection.execute(
            "UPDATE goal_materials SET progress_bar_color = ?, updated_at = ? WHERE id = ?",
            (progress_bar_color.value, format_timestamp(now), material_id),
        )
