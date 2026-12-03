"""Construcción de los mensajes enriquecidos (embeds) del bot. Funciones puras, sin red."""

import discord

from guild_resources_bot.discord_ui.formatting import (
    COLOR_STYLES,
    MATERIAL_PROGRESS_BAR_WIDTH,
    TOTAL_PROGRESS_BAR_WIDTH,
    format_progress_line,
    format_quantity,
    join_lines_within_limit,
    truncate_text,
)
from guild_resources_bot.domain.models import (
    GOAL_STATUS_LABELS,
    Contribution,
    ContributorSummary,
    Goal,
    GoalMaterial,
    GoalProgress,
    GoalStatus,
    GuildSettings,
    MaterialProgress,
    ProgressBarColor,
)

EMBED_TITLE_LIMIT: int = 256
EMBED_DESCRIPTION_LIMIT: int = 4096
EMBED_FIELD_NAME_LIMIT: int = 256
EMBED_FIELD_VALUE_LIMIT: int = 1024
MEDALS: tuple[str, ...] = ("🥇", "🥈", "🥉")

COLOR_CLOSED: discord.Colour = discord.Colour.dark_grey()
COLOR_INFO: discord.Colour = discord.Colour.gold()


def get_goal_color(progress: GoalProgress) -> discord.Colour:
    """Color de la franja del panel: el elegido para las barras, o gris si el objetivo se canceló."""
    if progress.goal.status == GoalStatus.CANCELLED:
        return COLOR_CLOSED
    return discord.Colour(COLOR_STYLES[progress.goal.progress_bar_color].embed_colour_value)


def build_material_field_value(material_progress: MaterialProgress, color: ProgressBarColor) -> str:
    """Texto de un material en el panel: barra, cantidades, excedente y lo que falta."""
    value_lines: list[str] = [
        format_progress_line(material_progress.completion_ratio, color, MATERIAL_PROGRESS_BAR_WIDTH),
        f"**{format_quantity(material_progress.contributed_quantity)}"
        f" / {format_quantity(material_progress.material.required_quantity)}**",
    ]
    if material_progress.surplus_quantity > 0:
        value_lines.append(f"➕ {format_quantity(material_progress.surplus_quantity)} de excedente")
    if material_progress.missing_quantity > 0:
        value_lines.append(f"Faltan {format_quantity(material_progress.missing_quantity)}")
    return "\n".join(value_lines)


def build_goal_panel_embed(progress: GoalProgress) -> discord.Embed:
    """Panel tipo checklist de un objetivo: un campo por material con su progreso."""
    goal: Goal = progress.goal
    description_parts: list[str] = []
    if goal.description != "":
        description_parts.append(goal.description)
    description_parts.append(
        "**Progreso total:**\n"
        + format_progress_line(progress.overall_ratio, goal.progress_bar_color, TOTAL_PROGRESS_BAR_WIDTH)
    )
    if goal.is_open:
        description_parts.append("Pulsa **📦 Aportar** para registrar los materiales que has entregado.")
    else:
        description_parts.append(
            f"🔒 Objetivo **{GOAL_STATUS_LABELS[goal.status].lower()}**. Ya no admite aportaciones."
        )

    embed: discord.Embed = discord.Embed(
        title=truncate_text(f"🏗️ {goal.name}", EMBED_TITLE_LIMIT),
        description=truncate_text("\n\n".join(description_parts), EMBED_DESCRIPTION_LIMIT),
        colour=get_goal_color(progress),
    )

    if len(progress.materials) == 0:
        embed.add_field(
            name="Sin materiales todavía",
            value="Un gestor puede añadirlos con **⚙️ Gestionar** o `/objetivo gestionar`.",
            inline=False,
        )
    for material_progress in progress.materials:
        status_icon: str = "✅" if material_progress.is_completed else "⬜"
        embed.add_field(
            name=truncate_text(f"{status_icon} {material_progress.material.material_name}", EMBED_FIELD_NAME_LIMIT),
            value=truncate_text(
                build_material_field_value(material_progress, material_progress.material.progress_bar_color),
                EMBED_FIELD_VALUE_LIMIT,
            ),
            inline=True,
        )

    embed.set_footer(text=f"Objetivo #{goal.id} · {GOAL_STATUS_LABELS[goal.status]}")
    return embed


def build_ranking_lines(summaries: list[ContributorSummary], include_material_breakdown: bool) -> list[str]:
    """Una línea por miembro con su posición, total y (opcional) el desglose por material."""
    lines: list[str] = []
    for position, summary in enumerate(summaries, start=1):
        position_label: str = MEDALS[position - 1] if position <= len(MEDALS) else f"`{position}.`"
        line: str = (
            f"{position_label} <@{summary.user_id}> — **{format_quantity(summary.total_quantity)}** uds."
            f" ({summary.contribution_count} aport.)"
        )
        if include_material_breakdown and len(summary.quantity_by_material) > 0:
            breakdown_parts: list[str] = []
            for material_name, quantity in summary.quantity_by_material.items():
                breakdown_parts.append(f"{material_name}: {format_quantity(quantity)}")
            line += "\n    ↳ " + ", ".join(breakdown_parts)
        lines.append(line)
    return lines


def build_participation_embed(
    title: str, summaries: list[ContributorSummary], include_breakdown: bool
) -> discord.Embed:
    """Listado de participación (por objetivo, por material o histórico)."""
    if len(summaries) == 0:
        description: str = "Todavía no hay aportaciones registradas."
    else:
        description = join_lines_within_limit(
            build_ranking_lines(summaries, include_breakdown),
            EMBED_DESCRIPTION_LIMIT,
            "… y {hidden_count} miembros más. Usa `/informe exportar` para ver el listado completo.",
        )
    embed: discord.Embed = discord.Embed(
        title=truncate_text(title, EMBED_TITLE_LIMIT), description=description, colour=COLOR_INFO
    )
    total_units: int = 0
    for summary in summaries:
        total_units += summary.total_quantity
    embed.set_footer(text=f"{len(summaries)} participantes · {format_quantity(total_units)} unidades aportadas")
    return embed


def build_goal_list_embed(goals: list[Goal]) -> discord.Embed:
    """Lista de objetivos del servidor."""
    if len(goals) == 0:
        description: str = "No hay objetivos. Crea uno con `/objetivo crear`."
    else:
        goal_lines: list[str] = []
        for goal in goals:
            panel_text: str = ""
            if goal.panel_channel_id is not None:
                panel_text = f" · panel en <#{goal.panel_channel_id}>"
            goal_lines.append(f"**#{goal.id} · {goal.name}** — {GOAL_STATUS_LABELS[goal.status]}{panel_text}")
        description = join_lines_within_limit(goal_lines, EMBED_DESCRIPTION_LIMIT, "… y {hidden_count} más.")
    return discord.Embed(title="📋 Objetivos del gremio", description=description, colour=COLOR_INFO)


def build_contribution_history_embed(goal: Goal, contributions: list[Contribution]) -> discord.Embed:
    """Historial de aportaciones (más recientes primero) con su ID para poder anularlas."""
    if len(contributions) == 0:
        description: str = "No hay aportaciones."
    else:
        history_lines: list[str] = []
        for contribution in reversed(contributions):
            line: str = (
                f"`#{contribution.id}` {discord.utils.format_dt(contribution.created_at, 'f')} · "
                f"<@{contribution.user_id}> · {format_quantity(contribution.quantity)} × {contribution.material_name}"
            )
            if contribution.is_voided:
                line = f"~~{line}~~ *(anulada: {contribution.void_reason or 'sin motivo'})*"
            history_lines.append(line)
        description = join_lines_within_limit(
            history_lines, EMBED_DESCRIPTION_LIMIT, "… y {hidden_count} más antiguas. Usa `/informe exportar`."
        )
    return discord.Embed(
        title=truncate_text(f"🧾 Historial · {goal.name}", EMBED_TITLE_LIMIT),
        description=description,
        colour=COLOR_INFO,
    )


def build_settings_embed(settings: GuildSettings) -> discord.Embed:
    """Resumen de la configuración de roles del servidor."""
    manager_text: str = "Solo «Gestionar servidor»"
    if settings.manager_role_id is not None:
        manager_text = f"<@&{settings.manager_role_id}> y «Gestionar servidor»"
    contributor_text: str = "Cualquier miembro"
    if settings.contributor_role_id is not None:
        contributor_text = f"<@&{settings.contributor_role_id}>"
    embed: discord.Embed = discord.Embed(title="⚙️ Configuración del bot", colour=COLOR_INFO)
    embed.add_field(name="Gestores", value=manager_text, inline=False)
    embed.add_field(name="Pueden aportar", value=contributor_text, inline=False)
    return embed


def build_material_option_description(material_progress: MaterialProgress) -> str:
    """Descripción corta de un material en la lista desplegable del formulario de aportación."""
    if material_progress.is_completed:
        return f"Completo ✅ ({format_quantity(material_progress.contributed_quantity)} aportados)"
    return (
        f"Faltan {format_quantity(material_progress.missing_quantity)} de "
        f"{format_quantity(material_progress.material.required_quantity)}"
    )


def describe_material(material: GoalMaterial) -> str:
    """Texto corto de un material para mensajes de confirmación."""
    return f"**{material.material_name}** ({format_quantity(material.required_quantity)} uds.)"
