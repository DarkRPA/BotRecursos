"""Agrupa los repositorios y las búsquedas comunes que comparten los servicios."""

from dataclasses import dataclass, field

import aiosqlite

from guild_resources_bot.domain.errors import ConflictError, NotFoundError
from guild_resources_bot.domain.models import Goal, GoalMaterial, GoalProgress, MaterialProgress
from guild_resources_bot.repositories.audit_log_repository import AuditLogRepository
from guild_resources_bot.repositories.contribution_repository import ContributionRepository
from guild_resources_bot.repositories.goal_repository import GoalRepository
from guild_resources_bot.repositories.guild_settings_repository import GuildSettingsRepository
from guild_resources_bot.repositories.material_repository import MaterialRepository


@dataclass(frozen=True, slots=True)
class RepositoryBundle:
    """Todos los repositorios de la aplicación, para inyectarlos juntos en los servicios."""

    goals: GoalRepository = field(default_factory=GoalRepository)
    materials: MaterialRepository = field(default_factory=MaterialRepository)
    contributions: ContributionRepository = field(default_factory=ContributionRepository)
    guild_settings: GuildSettingsRepository = field(default_factory=GuildSettingsRepository)
    audit_log: AuditLogRepository = field(default_factory=AuditLogRepository)

    async def load_goal_in_guild(self, connection: aiosqlite.Connection, goal_id: int, guild_id: int) -> Goal:
        """Carga un objetivo comprobando que pertenece al servidor.

        Raises:
            NotFoundError: Si no existe o es de otro servidor (no se revela cuál de los dos casos).
        """
        goal: Goal | None = await self.goals.get_by_id(connection, goal_id)
        if goal is None or goal.guild_id != guild_id:
            raise NotFoundError("No existe ese objetivo en este servidor.")
        return goal

    async def load_open_goal_in_guild(self, connection: aiosqlite.Connection, goal_id: int, guild_id: int) -> Goal:
        """Igual que {@link load_goal_in_guild} pero exige que el objetivo siga abierto.

        Raises:
            ConflictError: Si el objetivo está cerrado.
        """
        goal: Goal = await self.load_goal_in_guild(connection, goal_id, guild_id)
        if not goal.is_open:
            raise ConflictError(f"El objetivo **{goal.name}** está cerrado y ya no admite cambios.")
        return goal

    async def load_active_material_of_goal(
        self, connection: aiosqlite.Connection, goal: Goal, material_id: int
    ) -> GoalMaterial:
        """Carga un material activo comprobando que pertenece al objetivo.

        Raises:
            NotFoundError: Si no existe, es de otro objetivo o fue retirado.
        """
        material: GoalMaterial | None = await self.materials.get_by_id(connection, material_id)
        if material is None or material.goal_id != goal.id or material.is_removed:
            raise NotFoundError(f"Ese material no forma parte del objetivo **{goal.name}**.")
        return material

    async def build_goal_progress(self, connection: aiosqlite.Connection, goal: Goal) -> GoalProgress:
        """Calcula el progreso de cada material activo del objetivo a partir de las aportaciones válidas."""
        materials: list[GoalMaterial] = await self.materials.list_active_by_goal(connection, goal.id)
        totals_by_material: dict[int, int] = await self.contributions.sum_active_quantities_by_material(
            connection, goal.id
        )
        material_progress_list: list[MaterialProgress] = []
        for material in materials:
            material_progress_list.append(
                MaterialProgress(material=material, contributed_quantity=totals_by_material.get(material.id, 0))
            )
        return GoalProgress(goal=goal, materials=material_progress_list)
