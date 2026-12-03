"""Entidades del dominio y cálculos de progreso y participación."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class GoalStatus(StrEnum):
    """Estado de un objetivo de mejora."""

    OPEN = "OPEN"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


GOAL_STATUS_LABELS: dict[GoalStatus, str] = {
    GoalStatus.OPEN: "Abierto",
    GoalStatus.COMPLETED: "Completado",
    GoalStatus.CANCELLED: "Cancelado",
}


class ProgressBarColor(StrEnum):
    """Color de las barras de progreso del panel. Los valores coinciden con el CHECK de la migración 0002."""

    GREEN = "GREEN"
    BLUE = "BLUE"
    RED = "RED"
    YELLOW = "YELLOW"
    ORANGE = "ORANGE"
    PURPLE = "PURPLE"
    BROWN = "BROWN"
    WHITE = "WHITE"


DEFAULT_PROGRESS_BAR_COLOR: ProgressBarColor = ProgressBarColor.GREEN

PROGRESS_BAR_COLOR_LABELS: dict[ProgressBarColor, str] = {
    ProgressBarColor.GREEN: "Verde",
    ProgressBarColor.BLUE: "Azul",
    ProgressBarColor.RED: "Rojo",
    ProgressBarColor.YELLOW: "Amarillo",
    ProgressBarColor.ORANGE: "Naranja",
    ProgressBarColor.PURPLE: "Morado",
    ProgressBarColor.BROWN: "Marrón",
    ProgressBarColor.WHITE: "Blanco",
}

# Orden en que se reparten colores a los materiales nuevos: colores contrastados primero.
# Debe coincidir con el CASE de la migración 0003.
AUTOMATIC_MATERIAL_COLOR_SEQUENCE: tuple[ProgressBarColor, ...] = (
    ProgressBarColor.GREEN,
    ProgressBarColor.BLUE,
    ProgressBarColor.ORANGE,
    ProgressBarColor.PURPLE,
    ProgressBarColor.YELLOW,
    ProgressBarColor.RED,
    ProgressBarColor.BROWN,
    ProgressBarColor.WHITE,
)


def choose_next_material_color(colors_in_use: list[ProgressBarColor]) -> ProgressBarColor:
    """Elige el color para un material nuevo: el primero de la secuencia que nadie use todavía.

    Si ya están todos en uso, se reparte de forma cíclica según cuántos materiales hay.
    """
    for candidate_color in AUTOMATIC_MATERIAL_COLOR_SEQUENCE:
        if candidate_color not in colors_in_use:
            return candidate_color
    return AUTOMATIC_MATERIAL_COLOR_SEQUENCE[len(colors_in_use) % len(AUTOMATIC_MATERIAL_COLOR_SEQUENCE)]


@dataclass(frozen=True, slots=True)
class GuildSettings:
    """Configuración de permisos de un servidor."""

    guild_id: int
    manager_role_id: int | None
    contributor_role_id: int | None


@dataclass(frozen=True, slots=True)
class Goal:
    """Objetivo de mejora del gremio (ej. "Sede nivel 3")."""

    id: int
    guild_id: int
    name: str
    description: str
    status: GoalStatus
    panel_channel_id: int | None
    panel_message_id: int | None
    created_by_user_id: int
    created_at: datetime
    closed_by_user_id: int | None
    closed_at: datetime | None
    progress_bar_color: ProgressBarColor = DEFAULT_PROGRESS_BAR_COLOR

    @property
    def is_open(self) -> bool:
        """Indica si el objetivo admite aportaciones y cambios."""
        return self.status == GoalStatus.OPEN


@dataclass(frozen=True, slots=True)
class GoalMaterial:
    """Material requerido por un objetivo."""

    id: int
    goal_id: int
    material_name: str
    required_quantity: int
    is_removed: bool
    progress_bar_color: ProgressBarColor = DEFAULT_PROGRESS_BAR_COLOR


@dataclass(frozen=True, slots=True)
class Contribution:
    """Aportación de un miembro. Nunca se borra: si es errónea se anula."""

    id: int
    goal_id: int
    goal_material_id: int
    material_name: str
    user_id: int
    user_display_name: str
    quantity: int
    created_at: datetime
    is_voided: bool
    voided_by_user_id: int | None
    voided_at: datetime | None
    void_reason: str | None


@dataclass(frozen=True, slots=True)
class MaterialProgress:
    """Progreso de un material: cuánto se ha aportado frente a lo requerido."""

    material: GoalMaterial
    contributed_quantity: int

    @property
    def is_completed(self) -> bool:
        """El material ha alcanzado (o superado) la cantidad requerida."""
        return self.contributed_quantity >= self.material.required_quantity

    @property
    def missing_quantity(self) -> int:
        """Cantidad que falta por aportar (0 si está completo)."""
        return max(self.material.required_quantity - self.contributed_quantity, 0)

    @property
    def surplus_quantity(self) -> int:
        """Cantidad aportada por encima de lo requerido."""
        return max(self.contributed_quantity - self.material.required_quantity, 0)

    @property
    def counted_quantity(self) -> int:
        """Cantidad que cuenta para el progreso (sin excedente)."""
        return min(self.contributed_quantity, self.material.required_quantity)

    @property
    def completion_ratio(self) -> float:
        """Progreso entre 0.0 y 1.0."""
        return self.counted_quantity / self.material.required_quantity


@dataclass(frozen=True, slots=True)
class GoalProgress:
    """Estado completo de un objetivo con el progreso de cada material."""

    goal: Goal
    materials: list[MaterialProgress]

    @property
    def is_completed(self) -> bool:
        """Todos los materiales están completos (y hay al menos uno)."""
        if len(self.materials) == 0:
            return False
        return all(material_progress.is_completed for material_progress in self.materials)

    @property
    def overall_ratio(self) -> float:
        """Progreso global entre 0.0 y 1.0, sumando unidades sin contar el excedente."""
        total_required: int = 0
        total_counted: int = 0
        for material_progress in self.materials:
            total_required += material_progress.material.required_quantity
            total_counted += material_progress.counted_quantity
        if total_required == 0:
            return 0.0
        return total_counted / total_required


@dataclass(slots=True)
class ContributorSummary:
    """Participación acumulada de un miembro."""

    user_id: int
    display_name: str
    total_quantity: int = 0
    contribution_count: int = 0
    quantity_by_material: dict[str, int] = field(default_factory=dict)


def get_contributor_ranking_key(summary: ContributorSummary) -> tuple[int, int, str]:
    """Clave de orden del ranking: más unidades primero, luego más aportaciones, luego por nombre."""
    return (-summary.total_quantity, -summary.contribution_count, summary.display_name.casefold())


def summarize_contributions_by_user(contributions: list[Contribution]) -> list[ContributorSummary]:
    """Agrupa las aportaciones válidas por miembro y devuelve el ranking ordenado.

    Las aportaciones anuladas se ignoran. Se usa el nombre visible más reciente de cada miembro.

    Args:
        contributions: Aportaciones a resumir (pueden incluir anuladas).

    Returns:
        Lista de resúmenes ordenada de mayor a menor participación.
    """
    summaries_by_user: dict[int, ContributorSummary] = {}
    latest_contribution_date_by_user: dict[int, datetime] = {}

    for contribution in contributions:
        if contribution.is_voided:
            continue
        summary: ContributorSummary | None = summaries_by_user.get(contribution.user_id)
        if summary is None:
            summary = ContributorSummary(user_id=contribution.user_id, display_name=contribution.user_display_name)
            summaries_by_user[contribution.user_id] = summary
            latest_contribution_date_by_user[contribution.user_id] = contribution.created_at

        if contribution.created_at >= latest_contribution_date_by_user[contribution.user_id]:
            summary.display_name = contribution.user_display_name
            latest_contribution_date_by_user[contribution.user_id] = contribution.created_at

        summary.total_quantity += contribution.quantity
        summary.contribution_count += 1
        previous_material_quantity: int = summary.quantity_by_material.get(contribution.material_name, 0)
        summary.quantity_by_material[contribution.material_name] = previous_material_quantity + contribution.quantity

    return sorted(summaries_by_user.values(), key=get_contributor_ranking_key)
