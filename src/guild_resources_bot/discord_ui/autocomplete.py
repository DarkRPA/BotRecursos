"""Autocompletado de objetivos y materiales en los comandos slash."""

import logging

import discord
from discord import app_commands

from guild_resources_bot.discord_ui.formatting import truncate_text
from guild_resources_bot.discord_ui.interaction_helpers import get_app_context
from guild_resources_bot.domain.errors import DomainError
from guild_resources_bot.domain.models import GOAL_STATUS_LABELS, Goal, GoalMaterial

LOGGER: logging.Logger = logging.getLogger(__name__)

MAX_CHOICES: int = 25
CHOICE_NAME_LIMIT: int = 100


def text_matches(candidate: str, typed_text: str) -> bool:
    """Coincidencia sin distinguir mayúsculas de lo que el usuario va escribiendo."""
    return typed_text.casefold() in candidate.casefold()


async def build_goal_choices(
    interaction: discord.Interaction, typed_text: str, only_open: bool
) -> list[app_commands.Choice[int]]:
    """Opciones de objetivos del servidor que coinciden con el texto escrito."""
    if interaction.guild_id is None:
        return []
    goals: list[Goal] = await get_app_context(interaction).goals.list_goals(interaction.guild_id, only_open)
    goal_choices: list[app_commands.Choice[int]] = []
    for goal in goals:
        if not text_matches(goal.name, typed_text):
            continue
        choice_name: str = goal.name if goal.is_open else f"{goal.name} ({GOAL_STATUS_LABELS[goal.status]})"
        goal_choices.append(app_commands.Choice(name=truncate_text(choice_name, CHOICE_NAME_LIMIT), value=goal.id))
        if len(goal_choices) >= MAX_CHOICES:
            break
    return goal_choices


async def autocomplete_open_goal(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[int]]:
    """Autocompletado de objetivos abiertos (para aportar o modificar)."""
    return await build_goal_choices(interaction, current, only_open=True)


async def autocomplete_any_goal(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[int]]:
    """Autocompletado de cualquier objetivo, incluidos los cerrados (para informes)."""
    return await build_goal_choices(interaction, current, only_open=False)


async def autocomplete_goal_material(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[int]]:
    """Autocompletado de los materiales del objetivo elegido en la opción `objetivo` del mismo comando."""
    selected_goal_id: object = getattr(interaction.namespace, "objetivo", None)
    if interaction.guild_id is None or not isinstance(selected_goal_id, int):
        return []
    try:
        materials: list[GoalMaterial] = await get_app_context(interaction).goals.list_active_materials(
            interaction.guild_id, selected_goal_id
        )
    except DomainError:
        return []
    material_choices: list[app_commands.Choice[int]] = []
    for material in materials:
        if text_matches(material.material_name, current):
            material_choices.append(
                app_commands.Choice(name=truncate_text(material.material_name, CHOICE_NAME_LIMIT), value=material.id)
            )
    return material_choices[:MAX_CHOICES]
