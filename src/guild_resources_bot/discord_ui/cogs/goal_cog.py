"""Comandos `/objetivo ...`. La configuración se hace con el asistente interactivo."""

import discord
from discord import app_commands
from discord.ext import commands

from guild_resources_bot.discord_ui.autocomplete import autocomplete_any_goal
from guild_resources_bot.discord_ui.embeds import build_goal_list_embed, build_goal_panel_embed
from guild_resources_bot.discord_ui.goal_setup import (
    CreateGoalModal,
    SetupButton,
    SetupChannelSelect,
    SetupColorSelect,
    SetupMaterialSelect,
    load_manager_invocation,
    send_new_setup_message,
)
from guild_resources_bot.discord_ui.interaction_helpers import (
    GuildInvocation,
    require_guild_invocation,
    send_ephemeral,
)
from guild_resources_bot.domain.models import Goal, GoalProgress


@app_commands.guild_only()
class GoalCog(commands.GroupCog, group_name="objetivo", group_description="Objetivos de mejora del gremio"):
    """Creación, gestión y consulta de objetivos."""

    @app_commands.command(name="crear", description="Crea un objetivo con un formulario y abre el asistente.")
    async def create_goal(self, interaction: discord.Interaction) -> None:
        """Muestra el formulario de creación (nombre, descripción, materiales y color)."""
        await load_manager_invocation(interaction)
        await interaction.response.send_modal(CreateGoalModal())

    @app_commands.command(name="gestionar", description="Abre el asistente para configurar un objetivo existente.")
    @app_commands.describe(objetivo="Objetivo")
    @app_commands.autocomplete(objetivo=autocomplete_any_goal)
    async def manage_goal(self, interaction: discord.Interaction, objetivo: int) -> None:
        """Abre el asistente: materiales, color, publicación y cierre."""
        invocation: GuildInvocation = await load_manager_invocation(interaction)
        await send_new_setup_message(interaction, invocation, objetivo)

    @app_commands.command(name="lista", description="Muestra los objetivos del servidor.")
    @app_commands.describe(incluir_cerrados="Mostrar también los completados y cancelados")
    async def list_goals(self, interaction: discord.Interaction, incluir_cerrados: bool = False) -> None:
        """Lista los objetivos (por defecto, solo los abiertos)."""
        invocation: GuildInvocation = require_guild_invocation(interaction)
        goals: list[Goal] = await invocation.app_context.goals.list_goals(
            invocation.guild_id, only_open=not incluir_cerrados
        )
        await send_ephemeral(interaction, embed=build_goal_list_embed(goals))

    @app_commands.command(name="ver", description="Muestra en privado el estado actual de un objetivo.")
    @app_commands.describe(objetivo="Objetivo")
    @app_commands.autocomplete(objetivo=autocomplete_any_goal)
    async def show_goal(self, interaction: discord.Interaction, objetivo: int) -> None:
        """Muestra el panel del objetivo solo a quien lo pide."""
        invocation: GuildInvocation = require_guild_invocation(interaction)
        progress: GoalProgress = await invocation.app_context.goals.get_goal_progress(invocation.guild_id, objetivo)
        await send_ephemeral(interaction, embed=build_goal_panel_embed(progress))


async def setup(bot: commands.Bot) -> None:
    """Registra el módulo de objetivos y los componentes persistentes del asistente."""
    bot.add_dynamic_items(SetupButton, SetupMaterialSelect, SetupColorSelect, SetupChannelSelect)
    await bot.add_cog(GoalCog())
