"""Comandos `/informe ...`: participación, ranking y exportación."""

import io

import discord
from discord import app_commands
from discord.ext import commands

from guild_resources_bot.discord_ui.autocomplete import autocomplete_any_goal, autocomplete_goal_material
from guild_resources_bot.discord_ui.embeds import build_participation_embed
from guild_resources_bot.discord_ui.interaction_helpers import (
    GuildInvocation,
    require_guild_invocation,
    require_manager,
    send_ephemeral,
)
from guild_resources_bot.domain.models import ContributorSummary
from guild_resources_bot.time_utils import utc_now


def build_csv_file_name(goal_id: int) -> str:
    """Nombre del fichero exportado: objetivo_<id>_<fecha>.csv"""
    return f"objetivo_{goal_id}_aportaciones_{utc_now().strftime('%Y%m%d_%H%M')}.csv"


@app_commands.guild_only()
class ReportCog(commands.GroupCog, group_name="informe", group_description="Informes de participación del gremio"):
    """Listados de quién ha aportado qué y cuánto."""

    @app_commands.command(name="participacion", description="Quién ha aportado qué y cuánto en un objetivo.")
    @app_commands.describe(objetivo="Objetivo", publico="Mostrarlo en el canal para todos (por defecto, solo a ti)")
    @app_commands.autocomplete(objetivo=autocomplete_any_goal)
    async def goal_participation(self, interaction: discord.Interaction, objetivo: int, publico: bool = False) -> None:
        """Participación por miembro con desglose por material."""
        invocation: GuildInvocation = require_guild_invocation(interaction)
        goal, summaries = await invocation.app_context.reports.build_goal_participation(invocation.guild_id, objetivo)
        embed: discord.Embed = build_participation_embed(f"📊 Participación · {goal.name}", summaries, True)
        await self.send_report(interaction, embed, publico)

    @app_commands.command(name="material", description="Quién ha aportado un material concreto.")
    @app_commands.describe(objetivo="Objetivo", material="Material", publico="Mostrarlo en el canal para todos")
    @app_commands.autocomplete(objetivo=autocomplete_any_goal, material=autocomplete_goal_material)
    async def material_participation(
        self, interaction: discord.Interaction, objetivo: int, material: int, publico: bool = False
    ) -> None:
        """Participación por miembro en un único material."""
        invocation: GuildInvocation = require_guild_invocation(interaction)
        goal, goal_material, summaries = await invocation.app_context.reports.build_material_participation(
            invocation.guild_id, objetivo, material
        )
        embed: discord.Embed = build_participation_embed(
            f"📦 {goal_material.material_name} · {goal.name}", summaries, include_breakdown=False
        )
        await self.send_report(interaction, embed, publico)

    @app_commands.command(name="ranking", description="Ranking histórico de participación (todos los objetivos).")
    @app_commands.describe(publico="Mostrarlo en el canal para todos")
    async def guild_ranking(self, interaction: discord.Interaction, publico: bool = False) -> None:
        """Ranking acumulado de todos los objetivos del servidor."""
        invocation: GuildInvocation = require_guild_invocation(interaction)
        summaries: list[ContributorSummary] = await invocation.app_context.reports.build_guild_ranking(
            invocation.guild_id
        )
        embed: discord.Embed = build_participation_embed("🏆 Ranking histórico del gremio", summaries, False)
        await self.send_report(interaction, embed, publico)

    @app_commands.command(
        name="exportar", description="[Gestores] Descarga en CSV todas las aportaciones del objetivo."
    )
    @app_commands.describe(objetivo="Objetivo")
    @app_commands.autocomplete(objetivo=autocomplete_any_goal)
    async def export_csv(self, interaction: discord.Interaction, objetivo: int) -> None:
        """Exporta todas las aportaciones (incluidas las anuladas) a un fichero CSV."""
        invocation: GuildInvocation = require_guild_invocation(interaction)
        await require_manager(invocation)
        goal, csv_text = await invocation.app_context.reports.export_goal_contributions_csv(
            invocation.guild_id, objetivo
        )
        # utf-8-sig: el BOM hace que Excel muestre bien tildes y eñes.
        csv_file: discord.File = discord.File(
            io.BytesIO(csv_text.encode("utf-8-sig")), filename=build_csv_file_name(goal.id)
        )
        await send_ephemeral(interaction, content=f"📄 Aportaciones de **{goal.name}**:", file=csv_file)

    async def send_report(self, interaction: discord.Interaction, embed: discord.Embed, is_public: bool) -> None:
        """Envía el informe en privado o en el canal, sin notificar a los miembros mencionados."""
        if is_public:
            await interaction.response.send_message(embed=embed, allowed_mentions=discord.AllowedMentions.none())
            return
        await send_ephemeral(interaction, embed=embed)


async def setup(bot: commands.Bot) -> None:
    """Registra el módulo de informes."""
    await bot.add_cog(ReportCog())
