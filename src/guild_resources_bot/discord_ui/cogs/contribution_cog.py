"""Comandos de aportación: `/aportar` y `/aportacion ...` (deshacer, anular, historial)."""

import discord
from discord import app_commands
from discord.ext import commands

from guild_resources_bot.discord_ui.autocomplete import (
    autocomplete_any_goal,
    autocomplete_goal_material,
    autocomplete_open_goal,
)
from guild_resources_bot.discord_ui.contribution_flow import register_contribution
from guild_resources_bot.discord_ui.embeds import build_contribution_history_embed
from guild_resources_bot.discord_ui.formatting import format_quantity
from guild_resources_bot.discord_ui.interaction_helpers import (
    GuildInvocation,
    require_guild_invocation,
    require_manager,
    send_ephemeral,
)
from guild_resources_bot.discord_ui.panel_components import ContributeButton, ManageButton, ParticipationButton
from guild_resources_bot.domain.models import Contribution, Goal
from guild_resources_bot.services.contribution_service import VoidResult
from guild_resources_bot.services.validation import MAX_QUANTITY

QuantityParameter = app_commands.Range[int, 1, MAX_QUANTITY]
ContributionIdParameter = app_commands.Range[int, 1]


class ContributionCog(commands.Cog):
    """Registro de aportaciones por comando y gestión de correcciones."""

    contribution_group: app_commands.Group = app_commands.Group(
        name="aportacion", description="Corregir y consultar aportaciones", guild_only=True
    )

    @app_commands.command(name="aportar", description="Registra los materiales que has metido en el gremio.")
    @app_commands.describe(objetivo="Objetivo", material="Material entregado", cantidad="Cantidad entregada")
    @app_commands.autocomplete(objetivo=autocomplete_open_goal, material=autocomplete_goal_material)
    @app_commands.guild_only()
    async def contribute(
        self, interaction: discord.Interaction, objetivo: int, material: int, cantidad: QuantityParameter
    ) -> None:
        """Alternativa al botón del panel para registrar una aportación."""
        invocation: GuildInvocation = require_guild_invocation(interaction)
        await register_contribution(interaction, invocation, objetivo, material, cantidad)

    @contribution_group.command(name="deshacer", description="Deshace tu última aportación (si fue hace poco).")
    async def undo_last(self, interaction: discord.Interaction) -> None:
        """Anula la última aportación propia dentro del margen configurado."""
        invocation: GuildInvocation = require_guild_invocation(interaction)
        result: VoidResult = await invocation.app_context.contributions.undo_last_contribution(
            invocation.guild_id, invocation.member.id
        )
        voided: Contribution = result.contribution
        await send_ephemeral(
            interaction,
            f"↩️ Deshecha tu aportación `#{voided.id}`: {format_quantity(voided.quantity)} × {voided.material_name}.",
        )
        await invocation.app_context.panel_manager.refresh_panel(invocation.guild_id, voided.goal_id)

    @contribution_group.command(
        name="anular", description="[Gestores] Anula una aportación errónea indicando el motivo."
    )
    @app_commands.describe(aportacion="Número de la aportación (#)", motivo="Motivo de la anulación")
    async def void_contribution(
        self, interaction: discord.Interaction, aportacion: ContributionIdParameter, motivo: str
    ) -> None:
        """Anula una aportación de cualquier miembro. Queda registrada como anulada, nunca se borra."""
        invocation: GuildInvocation = require_guild_invocation(interaction)
        await require_manager(invocation)
        result: VoidResult = await invocation.app_context.contributions.void_contribution(
            invocation.guild_id, aportacion, invocation.member.id, motivo
        )
        voided: Contribution = result.contribution
        await send_ephemeral(
            interaction,
            f"🚫 Anulada la aportación `#{voided.id}` de <@{voided.user_id}>: "
            f"{format_quantity(voided.quantity)} × {voided.material_name}. Motivo: {voided.void_reason}",
        )
        await invocation.app_context.panel_manager.refresh_panel(invocation.guild_id, voided.goal_id)

    @contribution_group.command(name="historial", description="Lista las aportaciones de un objetivo con su número.")
    @app_commands.describe(objetivo="Objetivo", miembro="Filtrar por un miembro", incluir_anuladas="Mostrar anuladas")
    @app_commands.autocomplete(objetivo=autocomplete_any_goal)
    async def history(
        self,
        interaction: discord.Interaction,
        objetivo: int,
        miembro: discord.Member | None = None,
        incluir_anuladas: bool = True,
    ) -> None:
        """Muestra el historial más reciente del objetivo, opcionalmente de un solo miembro."""
        invocation: GuildInvocation = require_guild_invocation(interaction)
        goal: Goal = await invocation.app_context.goals.get_goal(invocation.guild_id, objetivo)
        contributions: list[Contribution] = await invocation.app_context.contributions.list_goal_contributions(
            invocation.guild_id, objetivo, include_voided=incluir_anuladas
        )
        if miembro is not None:
            member_contributions: list[Contribution] = []
            for contribution in contributions:
                if contribution.user_id == miembro.id:
                    member_contributions.append(contribution)
            contributions = member_contributions
        await send_ephemeral(interaction, embed=build_contribution_history_embed(goal, contributions))


async def setup(bot: commands.Bot) -> None:
    """Registra el módulo de aportaciones y los botones persistentes del panel."""
    bot.add_dynamic_items(ContributeButton, ParticipationButton, ManageButton)
    await bot.add_cog(ContributionCog())
