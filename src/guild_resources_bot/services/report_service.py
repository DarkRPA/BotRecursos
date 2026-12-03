"""Informes de participación y exportación de datos."""

import csv
import io

from guild_resources_bot.database.connection import Database
from guild_resources_bot.domain.models import (
    Contribution,
    ContributorSummary,
    Goal,
    GoalMaterial,
    summarize_contributions_by_user,
)
from guild_resources_bot.services.repository_bundle import RepositoryBundle

CSV_HEADER: tuple[str, ...] = (
    "aportacion_id",
    "fecha_utc",
    "usuario_id",
    "usuario",
    "material",
    "cantidad",
    "anulada",
    "anulada_por_id",
    "fecha_anulacion_utc",
    "motivo_anulacion",
)


class ReportService:
    """Genera los listados de quién ha aportado qué y cuánto."""

    def __init__(self, database: Database, repositories: RepositoryBundle) -> None:
        self.database: Database = database
        self.repositories: RepositoryBundle = repositories

    async def build_goal_participation(self, guild_id: int, goal_id: int) -> tuple[Goal, list[ContributorSummary]]:
        """Participación de cada miembro en un objetivo, ordenada de mayor a menor."""
        async with self.database.read() as connection:
            goal: Goal = await self.repositories.load_goal_in_guild(connection, goal_id, guild_id)
            contributions: list[Contribution] = await self.repositories.contributions.list_by_goal(
                connection, goal.id, include_voided=False
            )
        return goal, summarize_contributions_by_user(contributions)

    async def build_material_participation(
        self, guild_id: int, goal_id: int, material_id: int
    ) -> tuple[Goal, GoalMaterial, list[ContributorSummary]]:
        """Participación de cada miembro en un material concreto del objetivo."""
        async with self.database.read() as connection:
            goal: Goal = await self.repositories.load_goal_in_guild(connection, goal_id, guild_id)
            material: GoalMaterial = await self.repositories.load_active_material_of_goal(connection, goal, material_id)
            contributions: list[Contribution] = await self.repositories.contributions.list_by_goal(
                connection, goal.id, include_voided=False
            )
        material_contributions: list[Contribution] = []
        for contribution in contributions:
            if contribution.goal_material_id == material.id:
                material_contributions.append(contribution)
        return goal, material, summarize_contributions_by_user(material_contributions)

    async def build_guild_ranking(self, guild_id: int) -> list[ContributorSummary]:
        """Ranking histórico del servidor sumando todos los objetivos (abiertos y cerrados)."""
        async with self.database.read() as connection:
            contributions: list[Contribution] = await self.repositories.contributions.list_active_by_guild(
                connection, guild_id
            )
        return summarize_contributions_by_user(contributions)

    async def export_goal_contributions_csv(self, guild_id: int, goal_id: int) -> tuple[Goal, str]:
        """Exporta TODAS las aportaciones del objetivo (también las anuladas) en formato CSV.

        Returns:
            El objetivo y el contenido CSV (separador `;`, apto para Excel en español).
        """
        async with self.database.read() as connection:
            goal: Goal = await self.repositories.load_goal_in_guild(connection, goal_id, guild_id)
            contributions: list[Contribution] = await self.repositories.contributions.list_by_goal(
                connection, goal.id, include_voided=True
            )
        return goal, build_contributions_csv(contributions)


def build_contributions_csv(contributions: list[Contribution]) -> str:
    """Convierte una lista de aportaciones a texto CSV."""
    output_buffer: io.StringIO = io.StringIO()
    csv_writer = csv.writer(output_buffer, delimiter=";", lineterminator="\n")
    csv_writer.writerow(CSV_HEADER)
    for contribution in contributions:
        csv_writer.writerow(
            (
                contribution.id,
                contribution.created_at.isoformat(),
                contribution.user_id,
                contribution.user_display_name,
                contribution.material_name,
                contribution.quantity,
                "si" if contribution.is_voided else "no",
                contribution.voided_by_user_id if contribution.voided_by_user_id is not None else "",
                contribution.voided_at.isoformat() if contribution.voided_at is not None else "",
                contribution.void_reason or "",
            )
        )
    return output_buffer.getvalue()
