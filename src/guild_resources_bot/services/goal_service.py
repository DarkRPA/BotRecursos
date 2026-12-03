"""Gestión de objetivos de mejora y de sus materiales."""

from datetime import datetime

import aiosqlite

from guild_resources_bot.database.connection import Database
from guild_resources_bot.domain.errors import ConflictError, ValidationError
from guild_resources_bot.domain.models import (
    DEFAULT_PROGRESS_BAR_COLOR,
    Goal,
    GoalMaterial,
    GoalProgress,
    GoalStatus,
    ProgressBarColor,
    choose_next_material_color,
)
from guild_resources_bot.repositories.audit_log_repository import AuditAction
from guild_resources_bot.services.clock import Clock
from guild_resources_bot.services.material_list_parser import MaterialDraft
from guild_resources_bot.services.repository_bundle import RepositoryBundle
from guild_resources_bot.services.validation import (
    GOAL_DESCRIPTION_MAX_LENGTH,
    GOAL_NAME_MAX_LENGTH,
    MATERIAL_NAME_MAX_LENGTH,
    MAX_MATERIALS_PER_GOAL,
    normalize_name,
    normalize_optional_text,
    validate_quantity,
)


class GoalService:
    """Casos de uso de los gestores: crear objetivos, definir materiales y cerrarlos."""

    def __init__(self, database: Database, repositories: RepositoryBundle, clock: Clock) -> None:
        self.database: Database = database
        self.repositories: RepositoryBundle = repositories
        self.clock: Clock = clock

    async def create_goal(
        self,
        guild_id: int,
        raw_name: str,
        raw_description: str | None,
        actor_user_id: int,
        material_drafts: list[MaterialDraft] | None = None,
        progress_bar_color: ProgressBarColor = DEFAULT_PROGRESS_BAR_COLOR,
    ) -> Goal:
        """Crea un objetivo abierto y, opcionalmente, sus materiales, todo en una única transacción.

        Si algún material no es válido no se crea nada (ni siquiera el objetivo).

        Raises:
            ValidationError: Si el nombre, la descripción o algún material no son válidos.
            ConflictError: Si ya hay un objetivo abierto con ese nombre.
        """
        name: str = normalize_name(raw_name, "El nombre del objetivo", GOAL_NAME_MAX_LENGTH)
        description: str = normalize_optional_text(raw_description, "La descripción", GOAL_DESCRIPTION_MAX_LENGTH)
        drafts_to_add: list[MaterialDraft] = material_drafts if material_drafts is not None else []
        now: datetime = self.clock.now()

        async with self.database.transaction() as connection:
            existing_goal: Goal | None = await self.repositories.goals.find_open_by_name(connection, guild_id, name)
            if existing_goal is not None:
                raise ConflictError(f"Ya existe un objetivo abierto llamado **{existing_goal.name}**.")
            goal_id: int = await self.repositories.goals.insert(
                connection, guild_id, name, description, actor_user_id, progress_bar_color, now
            )
            await self.repositories.audit_log.record(
                connection, guild_id, actor_user_id, AuditAction.GOAL_CREATED, {"goal_id": goal_id, "name": name}, now
            )
            goal: Goal = await self.repositories.load_goal_in_guild(connection, goal_id, guild_id)
            await self.insert_materials_in_transaction(connection, goal, drafts_to_add, actor_user_id, now)
            return goal

    async def add_material(
        self, guild_id: int, goal_id: int, raw_material_name: str, required_quantity: int, actor_user_id: int
    ) -> GoalMaterial:
        """Añade un único material al objetivo.

        Raises:
            ValidationError: Nombre o cantidad inválidos, o se supera el máximo de materiales.
            ConflictError: El objetivo está cerrado o ya tiene un material con ese nombre.
        """
        material_name: str = normalize_name(raw_material_name, "El nombre del material", MATERIAL_NAME_MAX_LENGTH)
        validate_quantity(required_quantity)
        added_materials: list[GoalMaterial] = await self.add_materials(
            guild_id, goal_id, [MaterialDraft(material_name, required_quantity)], actor_user_id
        )
        return added_materials[0]

    async def add_materials(
        self, guild_id: int, goal_id: int, material_drafts: list[MaterialDraft], actor_user_id: int
    ) -> list[GoalMaterial]:
        """Añade varios materiales a la vez: se guardan todos o ninguno.

        Raises:
            ValidationError: Lista vacía o se supera el máximo de materiales.
            ConflictError: El objetivo está cerrado o algún material ya existe.
        """
        if len(material_drafts) == 0:
            raise ValidationError("No has indicado ningún material.")
        now: datetime = self.clock.now()
        async with self.database.transaction() as connection:
            goal: Goal = await self.repositories.load_open_goal_in_guild(connection, goal_id, guild_id)
            return await self.insert_materials_in_transaction(connection, goal, material_drafts, actor_user_id, now)

    async def insert_materials_in_transaction(
        self,
        connection: aiosqlite.Connection,
        goal: Goal,
        material_drafts: list[MaterialDraft],
        actor_user_id: int,
        now: datetime,
    ) -> list[GoalMaterial]:
        """Valida e inserta materiales dentro de la transacción recibida. Cualquier error la deshace entera."""
        active_materials: list[GoalMaterial] = await self.repositories.materials.list_active_by_goal(
            connection, goal.id
        )
        if len(active_materials) + len(material_drafts) > MAX_MATERIALS_PER_GOAL:
            free_slots: int = MAX_MATERIALS_PER_GOAL - len(active_materials)
            raise ValidationError(
                f"Un objetivo no puede tener más de {MAX_MATERIALS_PER_GOAL} materiales "
                f"(quedan {free_slots} huecos y has indicado {len(material_drafts)})."
            )

        colors_in_use: list[ProgressBarColor] = []
        for active_material in active_materials:
            colors_in_use.append(active_material.progress_bar_color)

        inserted_materials: list[GoalMaterial] = []
        for draft in material_drafts:
            validate_quantity(draft.required_quantity)
            duplicated_material: GoalMaterial | None = await self.repositories.materials.find_active_by_name(
                connection, goal.id, draft.material_name
            )
            if duplicated_material is not None:
                raise ConflictError(
                    f"**{duplicated_material.material_name}** ya está en el objetivo; no se ha guardado nada. "
                    "Cambia su cantidad con «✏️ Cambiar cantidad»."
                )
            material_color: ProgressBarColor = choose_next_material_color(colors_in_use)
            colors_in_use.append(material_color)
            material_id: int = await self.repositories.materials.insert(
                connection, goal.id, draft.material_name, draft.required_quantity, material_color, now
            )
            await self.repositories.audit_log.record(
                connection,
                goal.guild_id,
                actor_user_id,
                AuditAction.MATERIAL_ADDED,
                {
                    "goal_id": goal.id,
                    "material_id": material_id,
                    "material_name": draft.material_name,
                    "required": draft.required_quantity,
                },
                now,
            )
            inserted_materials.append(
                await self.repositories.load_active_material_of_goal(connection, goal, material_id)
            )
        return inserted_materials

    async def change_material_quantity(
        self, guild_id: int, goal_id: int, material_id: int, required_quantity: int, actor_user_id: int
    ) -> GoalMaterial:
        """Cambia la cantidad requerida de un material.

        Raises:
            ValidationError: Cantidad inválida.
            NotFoundError / ConflictError: Objetivo o material inexistente, u objetivo cerrado.
        """
        validate_quantity(required_quantity)
        now: datetime = self.clock.now()

        async with self.database.transaction() as connection:
            goal: Goal = await self.repositories.load_open_goal_in_guild(connection, goal_id, guild_id)
            material: GoalMaterial = await self.repositories.load_active_material_of_goal(connection, goal, material_id)
            await self.repositories.materials.update_required_quantity(connection, material.id, required_quantity, now)
            await self.repositories.audit_log.record(
                connection,
                guild_id,
                actor_user_id,
                AuditAction.MATERIAL_QUANTITY_CHANGED,
                {
                    "goal_id": goal.id,
                    "material_id": material.id,
                    "previous_required": material.required_quantity,
                    "new_required": required_quantity,
                },
                now,
            )
            return await self.repositories.load_active_material_of_goal(connection, goal, material.id)

    async def remove_material(self, guild_id: int, goal_id: int, material_id: int, actor_user_id: int) -> GoalMaterial:
        """Retira un material del objetivo. Sus aportaciones se conservan en el historial y en la exportación."""
        now: datetime = self.clock.now()
        async with self.database.transaction() as connection:
            goal: Goal = await self.repositories.load_open_goal_in_guild(connection, goal_id, guild_id)
            material: GoalMaterial = await self.repositories.load_active_material_of_goal(connection, goal, material_id)
            await self.repositories.materials.mark_removed(connection, material.id, now)
            await self.repositories.audit_log.record(
                connection,
                guild_id,
                actor_user_id,
                AuditAction.MATERIAL_REMOVED,
                {"goal_id": goal.id, "material_id": material.id, "material_name": material.material_name},
                now,
            )
            return material

    async def close_goal(self, guild_id: int, goal_id: int, final_status: GoalStatus, actor_user_id: int) -> Goal:
        """Cierra el objetivo como completado o cancelado.

        Raises:
            ValidationError: Si el estado final indicado es OPEN.
        """
        if final_status == GoalStatus.OPEN:
            raise ValidationError("El estado de cierre debe ser completado o cancelado.")
        now: datetime = self.clock.now()
        async with self.database.transaction() as connection:
            goal: Goal = await self.repositories.load_open_goal_in_guild(connection, goal_id, guild_id)
            await self.repositories.goals.update_status(connection, goal.id, final_status, actor_user_id, now)
            await self.repositories.audit_log.record(
                connection,
                guild_id,
                actor_user_id,
                AuditAction.GOAL_CLOSED,
                {"goal_id": goal.id, "status": final_status.value},
                now,
            )
            return await self.repositories.load_goal_in_guild(connection, goal.id, guild_id)

    async def change_progress_bar_color(
        self, guild_id: int, goal_id: int, progress_bar_color: ProgressBarColor, actor_user_id: int
    ) -> Goal:
        """Cambia el color de las barras del panel. Es solo estético: se permite también en objetivos cerrados."""
        now: datetime = self.clock.now()
        async with self.database.transaction() as connection:
            goal: Goal = await self.repositories.load_goal_in_guild(connection, goal_id, guild_id)
            await self.repositories.goals.update_progress_bar_color(connection, goal.id, progress_bar_color)
            await self.repositories.audit_log.record(
                connection,
                guild_id,
                actor_user_id,
                AuditAction.GOAL_COLOR_CHANGED,
                {
                    "goal_id": goal.id,
                    "previous_color": goal.progress_bar_color.value,
                    "new_color": progress_bar_color.value,
                },
                now,
            )
            return await self.repositories.load_goal_in_guild(connection, goal.id, guild_id)

    async def change_material_color(
        self, guild_id: int, goal_id: int, material_id: int, progress_bar_color: ProgressBarColor, actor_user_id: int
    ) -> GoalMaterial:
        """Cambia el color de la barra de un material. Es solo estético: se permite también en objetivos cerrados."""
        now: datetime = self.clock.now()
        async with self.database.transaction() as connection:
            goal: Goal = await self.repositories.load_goal_in_guild(connection, goal_id, guild_id)
            material: GoalMaterial = await self.repositories.load_active_material_of_goal(connection, goal, material_id)
            await self.repositories.materials.update_progress_bar_color(
                connection, material.id, progress_bar_color, now
            )
            await self.repositories.audit_log.record(
                connection,
                guild_id,
                actor_user_id,
                AuditAction.MATERIAL_COLOR_CHANGED,
                {
                    "goal_id": goal.id,
                    "material_id": material.id,
                    "previous_color": material.progress_bar_color.value,
                    "new_color": progress_bar_color.value,
                },
                now,
            )
            return await self.repositories.load_active_material_of_goal(connection, goal, material.id)

    async def register_panel_location(
        self, guild_id: int, goal_id: int, channel_id: int, message_id: int, actor_user_id: int
    ) -> None:
        """Guarda en qué canal y mensaje está publicado el panel del objetivo."""
        now: datetime = self.clock.now()
        async with self.database.transaction() as connection:
            goal: Goal = await self.repositories.load_goal_in_guild(connection, goal_id, guild_id)
            await self.repositories.goals.update_panel_location(connection, goal.id, channel_id, message_id)
            await self.repositories.audit_log.record(
                connection,
                guild_id,
                actor_user_id,
                AuditAction.GOAL_PANEL_PUBLISHED,
                {"goal_id": goal.id, "channel_id": channel_id, "message_id": message_id},
                now,
            )

    async def get_goal(self, guild_id: int, goal_id: int) -> Goal:
        """Devuelve un objetivo del servidor (abierto o cerrado)."""
        async with self.database.read() as connection:
            return await self.repositories.load_goal_in_guild(connection, goal_id, guild_id)

    async def get_goal_progress(self, guild_id: int, goal_id: int) -> GoalProgress:
        """Devuelve el objetivo con el progreso de cada material."""
        async with self.database.read() as connection:
            goal: Goal = await self.repositories.load_goal_in_guild(connection, goal_id, guild_id)
            return await self.repositories.build_goal_progress(connection, goal)

    async def list_goals(self, guild_id: int, only_open: bool) -> list[Goal]:
        """Lista los objetivos del servidor, del más reciente al más antiguo."""
        async with self.database.read() as connection:
            return await self.repositories.goals.list_by_guild(connection, guild_id, only_open)

    async def list_active_materials(self, guild_id: int, goal_id: int) -> list[GoalMaterial]:
        """Lista los materiales activos de un objetivo del servidor."""
        async with self.database.read() as connection:
            goal: Goal = await self.repositories.load_goal_in_guild(connection, goal_id, guild_id)
            return await self.repositories.materials.list_active_by_goal(connection, goal.id)
