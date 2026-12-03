"""Persistencia de las aportaciones de los miembros."""

from datetime import datetime

import aiosqlite

from guild_resources_bot.domain.models import Contribution
from guild_resources_bot.repositories.row_conversion import (
    read_bool,
    read_datetime,
    read_int,
    read_optional_datetime,
    read_optional_int,
    read_optional_text,
    read_text,
    require_last_row_id,
)
from guild_resources_bot.time_utils import format_timestamp

CONTRIBUTION_SELECT: str = """
SELECT
    contributions.id,
    goal_materials.goal_id,
    contributions.goal_material_id,
    goal_materials.material_name,
    contributions.user_id,
    contributions.user_display_name,
    contributions.quantity,
    contributions.created_at,
    contributions.is_voided,
    contributions.voided_by_user_id,
    contributions.voided_at,
    contributions.void_reason
FROM contributions
JOIN goal_materials ON goal_materials.id = contributions.goal_material_id
JOIN goals ON goals.id = goal_materials.goal_id
"""


def build_contribution_from_row(row: aiosqlite.Row) -> Contribution:
    """Convierte una fila de la consulta {@link CONTRIBUTION_SELECT} en una {@link Contribution}."""
    return Contribution(
        id=read_int(row, "id"),
        goal_id=read_int(row, "goal_id"),
        goal_material_id=read_int(row, "goal_material_id"),
        material_name=read_text(row, "material_name"),
        user_id=read_int(row, "user_id"),
        user_display_name=read_text(row, "user_display_name"),
        quantity=read_int(row, "quantity"),
        created_at=read_datetime(row, "created_at"),
        is_voided=read_bool(row, "is_voided"),
        voided_by_user_id=read_optional_int(row, "voided_by_user_id"),
        voided_at=read_optional_datetime(row, "voided_at"),
        void_reason=read_optional_text(row, "void_reason"),
    )


class ContributionRepository:
    """Lectura y escritura de la tabla `contributions`. No existe operación de borrado."""

    async def insert(
        self,
        connection: aiosqlite.Connection,
        goal_material_id: int,
        user_id: int,
        user_display_name: str,
        quantity: int,
        now: datetime,
    ) -> int:
        """Registra una aportación y devuelve su ID."""
        cursor: aiosqlite.Cursor = await connection.execute(
            """
            INSERT INTO contributions (goal_material_id, user_id, user_display_name, quantity, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (goal_material_id, user_id, user_display_name, quantity, format_timestamp(now)),
        )
        return require_last_row_id(cursor.lastrowid)

    async def get_by_id_in_guild(
        self, connection: aiosqlite.Connection, contribution_id: int, guild_id: int
    ) -> Contribution | None:
        """Busca una aportación por ID, limitada a los objetivos del servidor indicado."""
        query: str = CONTRIBUTION_SELECT + " WHERE contributions.id = ? AND goals.guild_id = ?"
        async with connection.execute(query, (contribution_id, guild_id)) as cursor:
            row: aiosqlite.Row | None = await cursor.fetchone()
        if row is None:
            return None
        return build_contribution_from_row(row)

    async def find_last_active_by_user(
        self, connection: aiosqlite.Connection, guild_id: int, user_id: int
    ) -> Contribution | None:
        """Devuelve la última aportación no anulada del usuario en el servidor."""
        query: str = (
            CONTRIBUTION_SELECT
            + " WHERE goals.guild_id = ? AND contributions.user_id = ? AND contributions.is_voided = 0"
            + " ORDER BY contributions.id DESC LIMIT 1"
        )
        async with connection.execute(query, (guild_id, user_id)) as cursor:
            row: aiosqlite.Row | None = await cursor.fetchone()
        if row is None:
            return None
        return build_contribution_from_row(row)

    async def list_by_goal(
        self, connection: aiosqlite.Connection, goal_id: int, include_voided: bool
    ) -> list[Contribution]:
        """Lista las aportaciones de un objetivo en orden cronológico."""
        query: str = CONTRIBUTION_SELECT + " WHERE goal_materials.goal_id = ?"
        if not include_voided:
            query += " AND contributions.is_voided = 0"
        query += " ORDER BY contributions.id"
        return await self.fetch_contributions(connection, query, (goal_id,))

    async def list_active_by_guild(self, connection: aiosqlite.Connection, guild_id: int) -> list[Contribution]:
        """Lista todas las aportaciones válidas del servidor (para el ranking histórico)."""
        query: str = (
            CONTRIBUTION_SELECT + " WHERE goals.guild_id = ? AND contributions.is_voided = 0 ORDER BY contributions.id"
        )
        return await self.fetch_contributions(connection, query, (guild_id,))

    async def sum_active_quantities_by_material(self, connection: aiosqlite.Connection, goal_id: int) -> dict[int, int]:
        """Suma las aportaciones válidas de cada material del objetivo.

        Returns:
            Diccionario {ID de material: cantidad aportada}.
        """
        query: str = """
            SELECT contributions.goal_material_id AS material_id, SUM(contributions.quantity) AS total
            FROM contributions
            JOIN goal_materials ON goal_materials.id = contributions.goal_material_id
            WHERE goal_materials.goal_id = ? AND contributions.is_voided = 0
            GROUP BY contributions.goal_material_id
        """
        totals_by_material: dict[int, int] = {}
        async with connection.execute(query, (goal_id,)) as cursor:
            async for row in cursor:
                totals_by_material[read_int(row, "material_id")] = read_int(row, "total")
        return totals_by_material

    async def mark_voided(
        self,
        connection: aiosqlite.Connection,
        contribution_id: int,
        voided_by_user_id: int,
        reason: str,
        now: datetime,
    ) -> None:
        """Anula una aportación conservando el registro original."""
        await connection.execute(
            """
            UPDATE contributions
            SET is_voided = 1, voided_by_user_id = ?, voided_at = ?, void_reason = ?
            WHERE id = ? AND is_voided = 0
            """,
            (voided_by_user_id, format_timestamp(now), reason, contribution_id),
        )

    async def fetch_contributions(
        self, connection: aiosqlite.Connection, query: str, parameters: tuple[int, ...]
    ) -> list[Contribution]:
        """Ejecuta una consulta de aportaciones y convierte todas las filas."""
        contributions: list[Contribution] = []
        async with connection.execute(query, parameters) as cursor:
            async for row in cursor:
                contributions.append(build_contribution_from_row(row))
        return contributions
