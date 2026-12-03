"""Flujo común de registrar una aportación, usado por el formulario del panel y por `/aportar`."""

import discord

from guild_resources_bot.discord_ui.formatting import format_percentage, format_quantity
from guild_resources_bot.discord_ui.interaction_helpers import GuildInvocation, require_contributor, send_ephemeral
from guild_resources_bot.domain.models import Contribution, GoalProgress
from guild_resources_bot.services.contribution_service import ContributionResult


def build_contribution_confirmation(result: ContributionResult, undo_window_minutes: int) -> str:
    """Mensaje privado de confirmación para quien aporta."""
    contribution: Contribution = result.contribution
    progress: GoalProgress = result.progress_after
    return (
        f"✅ Registradas **{format_quantity(contribution.quantity)} × {contribution.material_name}** "
        f"en **{progress.goal.name}** (aportación `#{contribution.id}`).\n"
        f"Progreso total: {format_percentage(progress.overall_ratio)}.\n"
        f"-# ¿Te has equivocado? Usa `/aportacion deshacer` en los próximos {undo_window_minutes} minutos."
    )


async def register_contribution(
    interaction: discord.Interaction, invocation: GuildInvocation, goal_id: int, material_id: int, quantity: int
) -> None:
    """Valida permisos, guarda la aportación, confirma al usuario, actualiza el panel y anuncia hitos.

    El orden importa: primero se guarda (fuente de verdad), después se actualiza la vista de Discord.
    """
    await require_contributor(invocation)
    result: ContributionResult = await invocation.app_context.contributions.contribute(
        guild_id=invocation.guild_id,
        goal_id=goal_id,
        material_id=material_id,
        user_id=invocation.member.id,
        user_display_name=invocation.member.display_name,
        quantity=quantity,
    )
    undo_window_minutes: int = int(invocation.app_context.contributions.undo_window.total_seconds() // 60)
    await send_ephemeral(interaction, build_contribution_confirmation(result, undo_window_minutes))

    panel_manager = invocation.app_context.panel_manager
    await panel_manager.refresh_panel(invocation.guild_id, goal_id)

    goal = result.progress_after.goal
    if result.goal_just_completed:
        await panel_manager.announce_in_panel_channel(
            goal, f"🎉 ¡Objetivo **{goal.name}** completado! Gracias a todos los que habéis aportado."
        )
    elif result.material_just_completed:
        await panel_manager.announce_in_panel_channel(
            goal,
            f"✅ **{result.contribution.material_name}** completado en **{goal.name}**. "
            f"Último aporte de <@{invocation.member.id}>.",
        )
