"""Registro, deshacer y anulación de aportaciones."""

from dataclasses import dataclass
from datetime import datetime, timedelta

import aiosqlite

from guild_resources_bot.database.connection import Database
from guild_resources_bot.domain.errors import ConflictError, NotFoundError, ValidationError
from guild_resources_bot.domain.models import Contribution, Goal, GoalMaterial, GoalProgress
from guild_resources_bot.repositories.audit_log_repository import AuditAction
from guild_resources_bot.services.clock import Clock
from guild_resources_bot.services.repository_bundle import RepositoryBundle
from guild_resources_bot.services.validation import VOID_REASON_MAX_LENGTH, normalize_optional_text, validate_quantity

UNDO_VOID_REASON: str = "Deshecha por el propio usuario"


@dataclass(frozen=True, slots=True)
class ContributionResult:
    """Resultado de registrar una aportación."""

    contribution: Contribution
    progress_after: GoalProgress
    material_just_completed: bool
    goal_just_completed: bool


@dataclass(frozen=True, slots=True)
class VoidResult:
    """Resultado de anular una aportación."""

    contribution: Contribution
    progress_after: GoalProgress


class ContributionService:
    """Casos de uso de los miembros (aportar, deshacer) y de los gestores (anular)."""

    def __init__(
        self, database: Database, repositories: RepositoryBundle, clock: Clock, undo_window: timedelta
    ) -> None:
        """
        Args:
            undo_window: Tiempo durante el que un usuario puede deshacer su última aportación.
        """
        self.database: Database = database
        self.repositories: RepositoryBundle = repositories
        self.clock: Clock = clock
        self.undo_window: timedelta = undo_window

    async def contribute(
        self, guild_id: int, goal_id: int, material_id: int, user_id: int, user_display_name: str, quantity: int
    ) -> ContributionResult:
        """Registra una aportación de un miembro.

        Se permite aportar por encima de lo requerido: el excedente cuenta como participación.

        Raises:
            ValidationError: Cantidad inválida.
            NotFoundError / ConflictError: Objetivo o material inexistente, u objetivo cerrado.
        """
        validate_quantity(quantity)
        now: datetime = self.clock.now()

        async with self.database.transaction() as connection:
            goal: Goal = await self.repositories.load_open_goal_in_guild(connection, goal_id, guild_id)
            material: GoalMaterial = await self.repositories.load_active_material_of_goal(connection, goal, material_id)
            progress_before: GoalProgress = await self.repositories.build_goal_progress(connection, goal)

            contribution_id: int = await self.repositories.contributions.insert(
                connection, material.id, user_id, user_display_name, quantity, now
            )
            await self.repositories.audit_log.record(
                connection,
                guild_id,
                user_id,
                AuditAction.CONTRIBUTION_ADDED,
                {
                    "contribution_id": contribution_id,
                    "goal_id": goal.id,
                    "material_id": material.id,
                    "quantity": quantity,
                },
                now,
            )

            progress_after: GoalProgress = await self.repositories.build_goal_progress(connection, goal)
            contribution: Contribution | None = await self.repositories.contributions.get_by_id_in_guild(
                connection, contribution_id, guild_id
            )
            if contribution is None:
                raise RuntimeError("La aportación recién creada no se encuentra; se deshace la transacción.")

        return ContributionResult(
            contribution=contribution,
            progress_after=progress_after,
            material_just_completed=was_material_just_completed(progress_before, progress_after, material.id),
            goal_just_completed=(not progress_before.is_completed) and progress_after.is_completed,
        )

    async def undo_last_contribution(self, guild_id: int, user_id: int) -> VoidResult:
        """Anula la última aportación del propio usuario si está dentro del margen permitido.

        Raises:
            NotFoundError: El usuario no tiene aportaciones válidas.
            ConflictError: Ha pasado el margen para deshacer o el objetivo está cerrado.
        """
        now: datetime = self.clock.now()
        async with self.database.transaction() as connection:
            last_contribution: Contribution | None = await self.repositories.contributions.find_last_active_by_user(
                connection, guild_id, user_id
            )
            if last_contribution is None:
                raise NotFoundError("No tienes ninguna aportación que deshacer.")
            if now - last_contribution.created_at > self.undo_window:
                window_minutes: int = int(self.undo_window.total_seconds() // 60)
                raise ConflictError(
                    f"Solo puedes deshacer una aportación durante los primeros {window_minutes} minutos. "
                    "Pide a un gestor que la anule."
                )
            goal: Goal = await self.repositories.load_open_goal_in_guild(
                connection, last_contribution.goal_id, guild_id
            )
            await self.void_and_audit(connection, goal, last_contribution, user_id, UNDO_VOID_REASON, now)
            return await self.build_void_result(connection, goal, last_contribution.id)

    async def void_contribution(
        self, guild_id: int, contribution_id: int, actor_user_id: int, raw_reason: str
    ) -> VoidResult:
        """Anula cualquier aportación (uso de gestores). El registro se conserva marcado como anulado.

        Raises:
            NotFoundError: La aportación no existe en este servidor.
            ConflictError: Ya estaba anulada.
            ValidationError: Motivo vacío o demasiado largo.
        """
        reason: str = normalize_optional_text(raw_reason, "El motivo", VOID_REASON_MAX_LENGTH)
        if reason == "":
            raise ValidationError("Indica el motivo de la anulación; queda registrado en el historial.")
        now: datetime = self.clock.now()

        async with self.database.transaction() as connection:
            contribution: Contribution | None = await self.repositories.contributions.get_by_id_in_guild(
                connection, contribution_id, guild_id
            )
            if contribution is None:
                raise NotFoundError(f"No existe la aportación #{contribution_id} en este servidor.")
            if contribution.is_voided:
                raise ConflictError(f"La aportación #{contribution_id} ya estaba anulada.")
            goal: Goal = await self.repositories.load_goal_in_guild(connection, contribution.goal_id, guild_id)
            await self.void_and_audit(connection, goal, contribution, actor_user_id, reason, now)
            return await self.build_void_result(connection, goal, contribution.id)

    async def void_and_audit(
        self,
        connection: aiosqlite.Connection,
        goal: Goal,
        contribution: Contribution,
        actor_user_id: int,
        reason: str,
        now: datetime,
    ) -> None:
        """Marca la aportación como anulada y lo registra en la auditoría, dentro de la transacción recibida."""
        await self.repositories.contributions.mark_voided(connection, contribution.id, actor_user_id, reason, now)
        await self.repositories.audit_log.record(
            connection,
            goal.guild_id,
            actor_user_id,
            AuditAction.CONTRIBUTION_VOIDED,
            {
                "contribution_id": contribution.id,
                "goal_id": goal.id,
                "quantity": contribution.quantity,
                "contributor_user_id": contribution.user_id,
                "reason": reason,
            },
            now,
        )

    async def build_void_result(self, connection: aiosqlite.Connection, goal: Goal, contribution_id: int) -> VoidResult:
        """Relee la aportación anulada y el progreso actualizado dentro de la transacción recibida."""
        voided_contribution: Contribution | None = await self.repositories.contributions.get_by_id_in_guild(
            connection, contribution_id, goal.guild_id
        )
        if voided_contribution is None or not voided_contribution.is_voided:
            raise RuntimeError("La anulación no se aplicó correctamente; se deshace la transacción.")
        progress_after: GoalProgress = await self.repositories.build_goal_progress(connection, goal)
        return VoidResult(contribution=voided_contribution, progress_after=progress_after)

    async def list_goal_contributions(self, guild_id: int, goal_id: int, include_voided: bool) -> list[Contribution]:
        """Lista las aportaciones de un objetivo en orden cronológico."""
        async with self.database.read() as connection:
            goal: Goal = await self.repositories.load_goal_in_guild(connection, goal_id, guild_id)
            return await self.repositories.contributions.list_by_goal(connection, goal.id, include_voided)


def was_material_just_completed(progress_before: GoalProgress, progress_after: GoalProgress, material_id: int) -> bool:
    """Indica si el material ha pasado de incompleto a completo con la última aportación."""
    was_completed_before: bool = False
    for material_progress in progress_before.materials:
        if material_progress.material.id == material_id:
            was_completed_before = material_progress.is_completed
    for material_progress in progress_after.materials:
        if material_progress.material.id == material_id:
            return material_progress.is_completed and not was_completed_before
    return False
