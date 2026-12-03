"""Botones persistentes del panel y formulario de aportación.

Los botones usan `DynamicItem`: el ID del objetivo va dentro del `custom_id`, por lo que siguen
funcionando después de reiniciar el bot sin tener que volver a registrar cada panel.
"""

import re
from typing import Self

import discord

from guild_resources_bot.discord_ui.contribution_flow import register_contribution
from guild_resources_bot.discord_ui.embeds import build_material_option_description, build_participation_embed
from guild_resources_bot.discord_ui.formatting import COLOR_STYLES, truncate_text
from guild_resources_bot.discord_ui.goal_setup import load_manager_invocation, send_new_setup_message
from guild_resources_bot.discord_ui.interaction_helpers import (
    GuildInvocation,
    report_interaction_error,
    require_contributor,
    require_guild_invocation,
    send_ephemeral,
)
from guild_resources_bot.domain.errors import ConflictError, ValidationError
from guild_resources_bot.domain.models import GoalProgress
from guild_resources_bot.services.validation import parse_quantity_text

MODAL_TITLE_LIMIT: int = 45
SELECT_OPTION_LABEL_LIMIT: int = 100
SELECT_OPTION_DESCRIPTION_LIMIT: int = 100
MODAL_TIMEOUT_SECONDS: float = 600.0

type PanelButton = discord.ui.Button[discord.ui.View]


def build_goal_panel_view(goal_id: int, goal_is_open: bool) -> discord.ui.View:
    """Vista con los botones del panel. Si el objetivo está cerrado, el botón de aportar se desactiva."""
    panel_view: discord.ui.View = discord.ui.View(timeout=None)
    panel_view.add_item(ContributeButton(goal_id, disabled=not goal_is_open))
    panel_view.add_item(ParticipationButton(goal_id))
    panel_view.add_item(ManageButton(goal_id))
    return panel_view


class ManageButton(discord.ui.DynamicItem[PanelButton], template=r"goal:(?P<goal_id>[0-9]+):manage"):
    """Botón «Gestionar»: abre el asistente del objetivo (solo para gestores)."""

    def __init__(self, goal_id: int) -> None:
        super().__init__(
            discord.ui.Button(
                label="Gestionar",
                emoji="⚙️",
                style=discord.ButtonStyle.secondary,
                custom_id=f"goal:{goal_id}:manage",
            )
        )
        self.goal_id: int = goal_id

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[discord.ui.View], match: re.Match[str], /
    ) -> Self:
        """Reconstruye el botón a partir del `custom_id` tras un reinicio."""
        return cls(int(match["goal_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        """Abre el asistente en un mensaje privado."""
        try:
            invocation: GuildInvocation = await load_manager_invocation(interaction)
            await send_new_setup_message(interaction, invocation, self.goal_id)
        except Exception as error:
            await report_interaction_error(interaction, error)


class ContributeButton(discord.ui.DynamicItem[PanelButton], template=r"goal:(?P<goal_id>[0-9]+):contribute"):
    """Botón «Aportar»: abre el formulario de aportación del objetivo."""

    def __init__(self, goal_id: int, disabled: bool = False) -> None:
        super().__init__(
            discord.ui.Button(
                label="Aportar",
                emoji="📦",
                style=discord.ButtonStyle.success,
                custom_id=f"goal:{goal_id}:contribute",
                disabled=disabled,
            )
        )
        self.goal_id: int = goal_id

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[discord.ui.View], match: re.Match[str], /
    ) -> Self:
        """Reconstruye el botón a partir del `custom_id` tras un reinicio."""
        return cls(int(match["goal_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        """Comprueba permisos y estado, y muestra el formulario."""
        try:
            invocation: GuildInvocation = require_guild_invocation(interaction)
            await require_contributor(invocation)
            progress: GoalProgress = await invocation.app_context.goals.get_goal_progress(
                invocation.guild_id, self.goal_id
            )
            if not progress.goal.is_open:
                raise ConflictError(f"El objetivo **{progress.goal.name}** está cerrado.")
            if len(progress.materials) == 0:
                raise ConflictError("Este objetivo todavía no tiene materiales definidos.")
            await interaction.response.send_modal(ContributionModal(progress))
        except Exception as error:
            await report_interaction_error(interaction, error)


class ParticipationButton(discord.ui.DynamicItem[PanelButton], template=r"goal:(?P<goal_id>[0-9]+):participation"):
    """Botón «Participación»: muestra en privado quién ha aportado qué."""

    def __init__(self, goal_id: int) -> None:
        super().__init__(
            discord.ui.Button(
                label="Participación",
                emoji="📊",
                style=discord.ButtonStyle.secondary,
                custom_id=f"goal:{goal_id}:participation",
            )
        )
        self.goal_id: int = goal_id

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[discord.ui.View], match: re.Match[str], /
    ) -> Self:
        """Reconstruye el botón a partir del `custom_id` tras un reinicio."""
        return cls(int(match["goal_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        """Envía el listado de participación del objetivo de forma privada."""
        try:
            invocation: GuildInvocation = require_guild_invocation(interaction)
            goal, summaries = await invocation.app_context.reports.build_goal_participation(
                invocation.guild_id, self.goal_id
            )
            embed: discord.Embed = build_participation_embed(
                f"📊 Participación · {goal.name}", summaries, include_breakdown=True
            )
            await send_ephemeral(interaction, embed=embed)
        except Exception as error:
            await report_interaction_error(interaction, error)


class ContributionModal(discord.ui.Modal):
    """Formulario con la lista de materiales del objetivo y la cantidad aportada."""

    def __init__(self, progress: GoalProgress) -> None:
        super().__init__(
            title=truncate_text(f"Aportar · {progress.goal.name}", MODAL_TITLE_LIMIT), timeout=MODAL_TIMEOUT_SECONDS
        )
        self.goal_id: int = progress.goal.id

        material_options: list[discord.SelectOption] = []
        for material_progress in progress.materials:
            material_options.append(
                discord.SelectOption(
                    label=truncate_text(material_progress.material.material_name, SELECT_OPTION_LABEL_LIMIT),
                    value=str(material_progress.material.id),
                    emoji=COLOR_STYLES[material_progress.material.progress_bar_color].filled_square,
                    description=truncate_text(
                        build_material_option_description(material_progress), SELECT_OPTION_DESCRIPTION_LIMIT
                    ),
                )
            )
        self.material_select: discord.ui.Select[discord.ui.View] = discord.ui.Select(
            placeholder="Elige el material", options=material_options, min_values=1, max_values=1
        )
        self.quantity_input: discord.ui.TextInput[discord.ui.View] = discord.ui.TextInput(
            placeholder="Ej. 250", min_length=1, max_length=15
        )
        self.add_item(discord.ui.Label(text="Material", component=self.material_select))
        self.add_item(
            discord.ui.Label(
                text="Cantidad entregada",
                description="Unidades que has metido en el gremio",
                component=self.quantity_input,
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Valida los datos del formulario y registra la aportación."""
        try:
            invocation: GuildInvocation = require_guild_invocation(interaction)
            if len(self.material_select.values) != 1:
                raise ValidationError("Elige un material de la lista.")
            material_id: int = int(self.material_select.values[0])
            quantity: int = parse_quantity_text(self.quantity_input.value)
            await register_contribution(interaction, invocation, self.goal_id, material_id, quantity)
        except Exception as error:
            await report_interaction_error(interaction, error)
