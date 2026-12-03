"""Asistente interactivo para crear y configurar objetivos con botones, menús y formularios.

El asistente es un mensaje privado (solo lo ve el gestor) que muestra la vista previa del panel y
cambia de "pantalla" según la acción: añadir materiales, cambiar cantidades, quitar, elegir color,
publicar o cerrar. Todos los componentes son `DynamicItem`: el objetivo va en el `custom_id`, así
que siguen funcionando aunque el bot se reinicie.
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Self

import discord

from guild_resources_bot.discord_ui.embeds import build_goal_panel_embed
from guild_resources_bot.discord_ui.formatting import (
    COLOR_STYLES,
    format_quantity,
    get_color_preview,
    truncate_text,
)
from guild_resources_bot.discord_ui.interaction_helpers import (
    GuildInvocation,
    report_interaction_error,
    require_guild_invocation,
    require_manager,
    send_ephemeral,
)
from guild_resources_bot.domain.errors import DomainError, NotFoundError, ValidationError
from guild_resources_bot.domain.models import (
    DEFAULT_PROGRESS_BAR_COLOR,
    GOAL_STATUS_LABELS,
    PROGRESS_BAR_COLOR_LABELS,
    Goal,
    GoalMaterial,
    GoalProgress,
    GoalStatus,
    MaterialProgress,
    ProgressBarColor,
)
from guild_resources_bot.services.material_list_parser import MaterialDraft, parse_material_list
from guild_resources_bot.services.validation import (
    GOAL_DESCRIPTION_MAX_LENGTH,
    GOAL_NAME_MAX_LENGTH,
    MATERIAL_NAME_MAX_LENGTH,
    MAX_MATERIALS_PER_GOAL,
    parse_quantity_text,
)

SETUP_VIEW_TIMEOUT_SECONDS: float = 900.0
# En la elección de color, el valor 0 representa la barra total del objetivo (no un material).
GENERAL_COLOR_TARGET_ID: int = 0
MODAL_TIMEOUT_SECONDS: float = 900.0
MESSAGE_CONTENT_LIMIT: int = 2000
MODAL_TITLE_LIMIT: int = 45
SELECT_LABEL_LIMIT: int = 100
MATERIAL_LIST_MAX_LENGTH: int = 2000
MATERIAL_LIST_PLACEHOLDER: str = "Madera: 5000\nPiedra: 2000\nLingote T4: 300"

type SetupButtonItem = discord.ui.Button[discord.ui.View]
type SetupSelectItem = discord.ui.Select[discord.ui.View]
type SetupChannelSelectItem = discord.ui.ChannelSelect[discord.ui.View]


class SetupMode(StrEnum):
    """Pantallas del asistente."""

    MAIN = "main"
    EDIT_PICK = "edit_pick"
    REMOVE_PICK = "remove_pick"
    REMOVE_CONFIRM = "remove_confirm"
    COLOR_TARGET_PICK = "color_target_pick"
    COLOR_PICK = "color_pick"
    PUBLISH_PICK = "publish_pick"
    CLOSE_CONFIRM = "close_confirm"


class SetupAction(StrEnum):
    """Acciones de los botones del asistente."""

    ADD = "add"
    BULK = "bulk"
    EDIT = "edit"
    REMOVE = "remove"
    COLOR = "color"
    PUBLISH = "publish"
    REFRESH = "refresh"
    CLOSE = "close"
    BACK = "back"
    CONFIRM_REMOVE = "confirm_remove"
    CLOSE_COMPLETED = "close_completed"
    CLOSE_CANCELLED = "close_cancelled"


class MaterialPickPurpose(StrEnum):
    """Para qué se elige un material en la lista desplegable."""

    EDIT = "edit"
    REMOVE = "remove"
    COLOR = "color"


@dataclass(frozen=True, slots=True)
class ButtonPresentation:
    """Aspecto de un botón del asistente."""

    label: str
    emoji: str
    style: discord.ButtonStyle


BUTTON_PRESENTATIONS: dict[SetupAction, ButtonPresentation] = {
    SetupAction.ADD: ButtonPresentation("Añadir material", "➕", discord.ButtonStyle.success),
    SetupAction.BULK: ButtonPresentation("Añadir varios", "📋", discord.ButtonStyle.success),
    SetupAction.EDIT: ButtonPresentation("Cambiar cantidad", "✏️", discord.ButtonStyle.secondary),
    SetupAction.REMOVE: ButtonPresentation("Quitar material", "🗑️", discord.ButtonStyle.secondary),
    SetupAction.COLOR: ButtonPresentation("Color", "🎨", discord.ButtonStyle.secondary),
    SetupAction.PUBLISH: ButtonPresentation("Publicar panel", "📌", discord.ButtonStyle.primary),
    SetupAction.REFRESH: ButtonPresentation("Actualizar", "🔄", discord.ButtonStyle.secondary),
    SetupAction.CLOSE: ButtonPresentation("Cerrar objetivo", "🔒", discord.ButtonStyle.danger),
    SetupAction.BACK: ButtonPresentation("Volver", "⬅️", discord.ButtonStyle.secondary),
    SetupAction.CONFIRM_REMOVE: ButtonPresentation("Sí, quitarlo", "🗑️", discord.ButtonStyle.danger),
    SetupAction.CLOSE_COMPLETED: ButtonPresentation("Completado", "✅", discord.ButtonStyle.success),
    SetupAction.CLOSE_CANCELLED: ButtonPresentation("Cancelado", "❌", discord.ButtonStyle.danger),
}

MODE_INSTRUCTIONS: dict[SetupMode, str] = {
    SetupMode.MAIN: "Usa los botones para configurar el objetivo. La vista previa de abajo es el panel.",
    SetupMode.EDIT_PICK: "✏️ Elige el material cuya cantidad quieres cambiar.",
    SetupMode.REMOVE_PICK: "🗑️ Elige el material que quieres quitar.",
    SetupMode.REMOVE_CONFIRM: "",
    SetupMode.COLOR_TARGET_PICK: "🎨 Elige qué barra quieres cambiar de color: la total o la de un material.",
    SetupMode.COLOR_PICK: "",
    SetupMode.PUBLISH_PICK: "📌 Elige el canal donde publicar el panel. Si ya estaba publicado, se moverá.",
    SetupMode.CLOSE_CONFIRM: "🔒 ¿Cómo quieres cerrar el objetivo? Después no admitirá más aportaciones.",
}


# Pantallas permitidas en un objetivo cerrado: solo cambios estéticos.
CLOSED_GOAL_MODES: frozenset[SetupMode] = frozenset({SetupMode.MAIN, SetupMode.COLOR_TARGET_PICK, SetupMode.COLOR_PICK})


@dataclass(frozen=True, slots=True)
class SetupScreen:
    """Contenido completo de una pantalla del asistente."""

    content: str
    embed: discord.Embed
    view: discord.ui.View


# --------------------------------------------------------------------------------------------------
# Construcción de pantallas (funciones puras, sin red)
# --------------------------------------------------------------------------------------------------


def find_material_progress(progress: GoalProgress, material_id: int | None) -> MaterialProgress | None:
    """Busca el progreso de un material activo del objetivo por su ID."""
    if material_id is None:
        return None
    for material_progress in progress.materials:
        if material_progress.material.id == material_id:
            return material_progress
    return None


def describe_panel_location(goal: Goal) -> str:
    """Indica si el panel está publicado y dónde."""
    if goal.panel_channel_id is None:
        return "⚠️ El panel aún no está publicado. Pulsa **📌 Publicar panel** cuando termines."
    return f"📌 Panel publicado en <#{goal.panel_channel_id}>."


def describe_removal(material_progress: MaterialProgress) -> str:
    """Texto de confirmación para quitar un material."""
    material_name: str = material_progress.material.material_name
    if material_progress.contributed_quantity == 0:
        return f"🗑️ ¿Quitar **{material_name}**? Todavía no tiene aportaciones."
    return (
        f"🗑️ ¿Quitar **{material_name}**? Tiene **{format_quantity(material_progress.contributed_quantity)}** "
        "unidades aportadas: se conservan en el historial y en la exportación, pero dejarán de contar en el panel."
    )


def build_setup_content(
    progress: GoalProgress, mode: SetupMode, notice: str | None, selected_material: MaterialProgress | None
) -> str:
    """Texto superior del asistente: título, aviso de la última acción, estado del panel e instrucciones."""
    goal: Goal = progress.goal
    content_lines: list[str] = [f"🛠️ **Asistente · {goal.name}** · solo tú ves este mensaje"]
    if notice is not None:
        content_lines.append(notice)
    if not goal.is_open:
        content_lines.append(
            f"🔒 Objetivo **{GOAL_STATUS_LABELS[goal.status].lower()}**: solo se puede cambiar el color."
        )
    content_lines.append(describe_panel_location(goal))
    if mode == SetupMode.REMOVE_CONFIRM and selected_material is not None:
        content_lines.append(describe_removal(selected_material))
    elif mode == SetupMode.COLOR_PICK:
        content_lines.append(f"🎨 Elige el color para {describe_color_target(selected_material)}.")
    elif mode != SetupMode.MAIN or goal.is_open:
        content_lines.append(MODE_INSTRUCTIONS[mode])
    return truncate_text("\n".join(content_lines), MESSAGE_CONTENT_LIMIT)


def build_material_options(progress: GoalProgress) -> list[discord.SelectOption]:
    """Opciones de la lista de materiales con su cantidad requerida."""
    material_options: list[discord.SelectOption] = []
    for material_progress in progress.materials:
        material: GoalMaterial = material_progress.material
        material_options.append(
            discord.SelectOption(
                label=truncate_text(material.material_name, SELECT_LABEL_LIMIT),
                value=str(material.id),
                emoji=COLOR_STYLES[material.progress_bar_color].filled_square,
                description=(
                    f"Necesarios: {format_quantity(material.required_quantity)} · "
                    f"aportados: {format_quantity(material_progress.contributed_quantity)}"
                ),
            )
        )
    return material_options


def describe_color_target(selected_material: MaterialProgress | None) -> str:
    """Nombre de la barra que se va a recolorear."""
    if selected_material is None:
        return "la **barra total** (y la franja lateral del panel)"
    return f"la barra de **{selected_material.material.material_name}**"


def build_color_target_options(progress: GoalProgress) -> list[discord.SelectOption]:
    """Opciones para elegir qué barra recolorear: la total (valor 0) o la de cada material."""
    target_options: list[discord.SelectOption] = [
        discord.SelectOption(
            label="Barra total y franja del panel",
            value=str(GENERAL_COLOR_TARGET_ID),
            emoji=COLOR_STYLES[progress.goal.progress_bar_color].filled_square,
            description="Color general del objetivo",
        )
    ]
    for material_progress in progress.materials:
        material: GoalMaterial = material_progress.material
        target_options.append(
            discord.SelectOption(
                label=truncate_text(material.material_name, SELECT_LABEL_LIMIT),
                value=str(material.id),
                emoji=COLOR_STYLES[material.progress_bar_color].filled_square,
                description=f"Ahora: {PROGRESS_BAR_COLOR_LABELS[material.progress_bar_color].lower()}",
            )
        )
    return target_options


def build_color_options(selected_color: ProgressBarColor) -> list[discord.SelectOption]:
    """Opciones de color con una muestra visual."""
    color_options: list[discord.SelectOption] = []
    for color in ProgressBarColor:
        color_options.append(
            discord.SelectOption(
                label=PROGRESS_BAR_COLOR_LABELS[color],
                value=color.value,
                emoji=COLOR_STYLES[color].filled_square,
                description=get_color_preview(color),
                default=color == selected_color,
            )
        )
    return color_options


def add_main_buttons(setup_view: discord.ui.View, progress: GoalProgress) -> None:
    """Botones de la pantalla principal, desactivando los que no tienen sentido en el estado actual."""
    goal_id: int = progress.goal.id
    if not progress.goal.is_open:
        setup_view.add_item(SetupButton(goal_id, SetupAction.COLOR, row=0))
        setup_view.add_item(SetupButton(goal_id, SetupAction.REFRESH, row=0))
        return
    has_materials: bool = len(progress.materials) > 0
    is_full: bool = len(progress.materials) >= MAX_MATERIALS_PER_GOAL
    setup_view.add_item(SetupButton(goal_id, SetupAction.ADD, disabled=is_full, row=0))
    setup_view.add_item(SetupButton(goal_id, SetupAction.BULK, disabled=is_full, row=0))
    setup_view.add_item(SetupButton(goal_id, SetupAction.EDIT, disabled=not has_materials, row=0))
    setup_view.add_item(SetupButton(goal_id, SetupAction.REMOVE, disabled=not has_materials, row=0))
    setup_view.add_item(SetupButton(goal_id, SetupAction.COLOR, row=1))
    setup_view.add_item(SetupButton(goal_id, SetupAction.PUBLISH, disabled=not has_materials, row=1))
    setup_view.add_item(SetupButton(goal_id, SetupAction.REFRESH, row=1))
    setup_view.add_item(SetupButton(goal_id, SetupAction.CLOSE, row=1))


def build_setup_view(
    progress: GoalProgress, mode: SetupMode, selected_material: MaterialProgress | None
) -> discord.ui.View:
    """Componentes de la pantalla indicada."""
    goal_id: int = progress.goal.id
    setup_view: discord.ui.View = discord.ui.View(timeout=SETUP_VIEW_TIMEOUT_SECONDS)
    match mode:
        case SetupMode.MAIN:
            add_main_buttons(setup_view, progress)
            return setup_view
        case SetupMode.EDIT_PICK:
            setup_view.add_item(
                SetupMaterialSelect(goal_id, MaterialPickPurpose.EDIT, build_material_options(progress))
            )
        case SetupMode.REMOVE_PICK:
            setup_view.add_item(
                SetupMaterialSelect(goal_id, MaterialPickPurpose.REMOVE, build_material_options(progress))
            )
        case SetupMode.REMOVE_CONFIRM:
            if selected_material is not None:
                setup_view.add_item(
                    SetupButton(goal_id, SetupAction.CONFIRM_REMOVE, material_id=selected_material.material.id, row=0)
                )
        case SetupMode.COLOR_TARGET_PICK:
            setup_view.add_item(
                SetupMaterialSelect(goal_id, MaterialPickPurpose.COLOR, build_color_target_options(progress))
            )
        case SetupMode.COLOR_PICK:
            target_id: int = GENERAL_COLOR_TARGET_ID
            current_color: ProgressBarColor = progress.goal.progress_bar_color
            if selected_material is not None:
                target_id = selected_material.material.id
                current_color = selected_material.material.progress_bar_color
            setup_view.add_item(SetupColorSelect(goal_id, target_id, build_color_options(current_color)))
        case SetupMode.PUBLISH_PICK:
            setup_view.add_item(SetupChannelSelect(goal_id))
        case SetupMode.CLOSE_CONFIRM:
            setup_view.add_item(SetupButton(goal_id, SetupAction.CLOSE_COMPLETED, row=0))
            setup_view.add_item(SetupButton(goal_id, SetupAction.CLOSE_CANCELLED, row=0))
    setup_view.add_item(SetupButton(goal_id, SetupAction.BACK, row=1))
    return setup_view


def build_setup_screen(
    progress: GoalProgress,
    mode: SetupMode = SetupMode.MAIN,
    notice: str | None = None,
    selected_material_id: int | None = None,
) -> SetupScreen:
    """Construye una pantalla completa del asistente.

    Si la pantalla necesita materiales y no hay (o el material elegido ya no existe), vuelve a la principal.
    """
    selected_material: MaterialProgress | None = find_material_progress(progress, selected_material_id)
    effective_mode: SetupMode = mode
    needs_materials: bool = mode in (SetupMode.EDIT_PICK, SetupMode.REMOVE_PICK)
    material_target_missing: bool = (
        mode == SetupMode.COLOR_PICK
        and selected_material_id not in (None, GENERAL_COLOR_TARGET_ID)
        and selected_material is None
    )
    if (
        (needs_materials and len(progress.materials) == 0)
        or (mode == SetupMode.REMOVE_CONFIRM and selected_material is None)
        or material_target_missing
    ):
        effective_mode = SetupMode.MAIN
    if not progress.goal.is_open and effective_mode not in CLOSED_GOAL_MODES:
        effective_mode = SetupMode.MAIN
    return SetupScreen(
        content=build_setup_content(progress, effective_mode, notice, selected_material),
        embed=build_goal_panel_embed(progress),
        view=build_setup_view(progress, effective_mode, selected_material),
    )


def build_error_with_typed_text(error_message: str, typed_text: str) -> str:
    """Mensaje de error que devuelve al usuario lo que escribió, para que no tenga que repetirlo."""
    if typed_text.strip() == "":
        return truncate_text(error_message, MESSAGE_CONTENT_LIMIT)
    safe_text: str = typed_text.replace("```", "'''")
    message: str = (
        f"{error_message}\n\nLo que escribiste, para que puedas copiarlo y corregirlo:\n```\n{safe_text}\n```"
    )
    if len(message) <= MESSAGE_CONTENT_LIMIT:
        return message
    return truncate_text(error_message, MESSAGE_CONTENT_LIMIT)


def read_selected_values(interaction: discord.Interaction) -> list[str]:
    """Valores elegidos en una lista desplegable, leídos directamente de los datos de la interacción."""
    interaction_data: object = interaction.data
    if not isinstance(interaction_data, dict):
        return []
    raw_values: object = interaction_data.get("values")
    if not isinstance(raw_values, list):
        return []
    return [str(raw_value) for raw_value in raw_values]


def read_single_selected_id(interaction: discord.Interaction) -> int:
    """Lee el único valor numérico elegido en una lista desplegable.

    Raises:
        ValidationError: Si no se ha elegido nada.
    """
    selected_values: list[str] = read_selected_values(interaction)
    if len(selected_values) != 1 or not selected_values[0].isdigit():
        raise ValidationError("Elige una opción de la lista.")
    return int(selected_values[0])


# --------------------------------------------------------------------------------------------------
# Envío y actualización del mensaje del asistente
# --------------------------------------------------------------------------------------------------


async def load_manager_invocation(interaction: discord.Interaction) -> GuildInvocation:
    """Todas las acciones del asistente exigen ser gestor."""
    invocation: GuildInvocation = require_guild_invocation(interaction)
    await require_manager(invocation)
    return invocation


async def send_new_setup_message(
    interaction: discord.Interaction, invocation: GuildInvocation, goal_id: int, notice: str | None = None
) -> None:
    """Abre el asistente en un mensaje privado nuevo."""
    progress: GoalProgress = await invocation.app_context.goals.get_goal_progress(invocation.guild_id, goal_id)
    screen: SetupScreen = build_setup_screen(progress, SetupMode.MAIN, notice)
    await send_ephemeral(interaction, content=screen.content, embed=screen.embed, view=screen.view)


async def show_setup_screen(
    interaction: discord.Interaction,
    invocation: GuildInvocation,
    goal_id: int,
    mode: SetupMode = SetupMode.MAIN,
    notice: str | None = None,
    selected_material_id: int | None = None,
) -> None:
    """Sustituye el contenido del mensaje del asistente por la pantalla indicada."""
    progress: GoalProgress = await invocation.app_context.goals.get_goal_progress(invocation.guild_id, goal_id)
    screen: SetupScreen = build_setup_screen(progress, mode, notice, selected_material_id)
    if interaction.response.is_done():
        await interaction.edit_original_response(content=screen.content, embed=screen.embed, view=screen.view)
        return
    await interaction.response.edit_message(content=screen.content, embed=screen.embed, view=screen.view)


async def show_main_screen_and_refresh_panel(
    interaction: discord.Interaction, invocation: GuildInvocation, goal_id: int, notice: str
) -> None:
    """Tras un cambio guardado: vuelve a la pantalla principal y actualiza el panel publicado."""
    await show_setup_screen(interaction, invocation, goal_id, SetupMode.MAIN, notice)
    await invocation.app_context.panel_manager.refresh_panel(invocation.guild_id, goal_id)


# --------------------------------------------------------------------------------------------------
# Componentes persistentes
# --------------------------------------------------------------------------------------------------


class SetupButton(
    discord.ui.DynamicItem[SetupButtonItem],
    template=r"setup:(?P<goal_id>[0-9]+):(?P<action>[a-z_]+)(?::(?P<material_id>[0-9]+))?",
):
    """Botón del asistente. La acción (y el material, si aplica) van en el `custom_id`."""

    def __init__(
        self,
        goal_id: int,
        action: SetupAction,
        material_id: int | None = None,
        disabled: bool = False,
        row: int | None = None,
    ) -> None:
        presentation: ButtonPresentation = BUTTON_PRESENTATIONS[action]
        custom_id: str = f"setup:{goal_id}:{action.value}"
        if material_id is not None:
            custom_id += f":{material_id}"
        super().__init__(
            discord.ui.Button(
                label=presentation.label,
                emoji=presentation.emoji,
                style=presentation.style,
                custom_id=custom_id,
                disabled=disabled,
                row=row,
            )
        )
        self.goal_id: int = goal_id
        self.action: SetupAction = action
        self.material_id: int | None = material_id

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[discord.ui.View], match: re.Match[str], /
    ) -> Self:
        """Reconstruye el botón a partir del `custom_id` (también tras un reinicio)."""
        raw_material_id: str | None = match["material_id"]
        material_id: int | None = int(raw_material_id) if raw_material_id is not None else None
        return cls(int(match["goal_id"]), SetupAction(match["action"]), material_id=material_id)

    async def callback(self, interaction: discord.Interaction) -> None:
        """Comprueba permisos y ejecuta la acción del botón."""
        try:
            invocation: GuildInvocation = await load_manager_invocation(interaction)
            await self.run_action(interaction, invocation)
        except Exception as error:
            await report_interaction_error(interaction, error)

    async def run_action(self, interaction: discord.Interaction, invocation: GuildInvocation) -> None:
        """Ejecuta la acción concreta del botón."""
        match self.action:
            case SetupAction.ADD:
                await interaction.response.send_modal(AddMaterialModal(self.goal_id))
            case SetupAction.BULK:
                await interaction.response.send_modal(BulkMaterialsModal(self.goal_id))
            case SetupAction.EDIT:
                await show_setup_screen(interaction, invocation, self.goal_id, SetupMode.EDIT_PICK)
            case SetupAction.REMOVE:
                await show_setup_screen(interaction, invocation, self.goal_id, SetupMode.REMOVE_PICK)
            case SetupAction.COLOR:
                await show_setup_screen(interaction, invocation, self.goal_id, SetupMode.COLOR_TARGET_PICK)
            case SetupAction.PUBLISH:
                await show_setup_screen(interaction, invocation, self.goal_id, SetupMode.PUBLISH_PICK)
            case SetupAction.CLOSE:
                await show_setup_screen(interaction, invocation, self.goal_id, SetupMode.CLOSE_CONFIRM)
            case SetupAction.REFRESH | SetupAction.BACK:
                await show_setup_screen(interaction, invocation, self.goal_id, SetupMode.MAIN)
            case SetupAction.CONFIRM_REMOVE:
                await self.remove_selected_material(interaction, invocation)
            case SetupAction.CLOSE_COMPLETED:
                await self.close_goal(interaction, invocation, GoalStatus.COMPLETED)
            case SetupAction.CLOSE_CANCELLED:
                await self.close_goal(interaction, invocation, GoalStatus.CANCELLED)

    async def remove_selected_material(self, interaction: discord.Interaction, invocation: GuildInvocation) -> None:
        """Retira el material confirmado (borrado lógico: sus aportaciones se conservan)."""
        if self.material_id is None:
            raise NotFoundError("No se ha indicado qué material quitar.")
        removed_material: GoalMaterial = await invocation.app_context.goals.remove_material(
            invocation.guild_id, self.goal_id, self.material_id, invocation.member.id
        )
        await show_main_screen_and_refresh_panel(
            interaction, invocation, self.goal_id, f"🗑️ Quitado **{removed_material.material_name}**."
        )

    async def close_goal(
        self, interaction: discord.Interaction, invocation: GuildInvocation, final_status: GoalStatus
    ) -> None:
        """Cierra el objetivo con el estado elegido."""
        closed_goal: Goal = await invocation.app_context.goals.close_goal(
            invocation.guild_id, self.goal_id, final_status, invocation.member.id
        )
        await show_main_screen_and_refresh_panel(
            interaction,
            invocation,
            self.goal_id,
            f"🔒 Objetivo cerrado como **{GOAL_STATUS_LABELS[closed_goal.status].lower()}**.",
        )


class SetupMaterialSelect(
    discord.ui.DynamicItem[SetupSelectItem], template=r"setupmat:(?P<goal_id>[0-9]+):(?P<purpose>edit|remove|color)"
):
    """Lista de materiales del asistente, para cambiar su cantidad o quitarlos."""

    def __init__(
        self, goal_id: int, purpose: MaterialPickPurpose, options: list[discord.SelectOption] | None = None
    ) -> None:
        # Al reconstruirse tras un clic no hacen falta las opciones reales: el valor elegido viene en la interacción.
        select_options: list[discord.SelectOption] = (
            options if options else [discord.SelectOption(label="-", value="0")]
        )
        super().__init__(
            discord.ui.Select(
                custom_id=f"setupmat:{goal_id}:{purpose.value}",
                placeholder="Elige qué barra" if purpose == MaterialPickPurpose.COLOR else "Elige un material",
                options=select_options,
                min_values=1,
                max_values=1,
                row=0,
            )
        )
        self.goal_id: int = goal_id
        self.purpose: MaterialPickPurpose = purpose

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[discord.ui.View], match: re.Match[str], /
    ) -> Self:
        """Reconstruye la lista a partir del `custom_id`."""
        return cls(int(match["goal_id"]), MaterialPickPurpose(match["purpose"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        """Abre el formulario de cantidad o la confirmación de borrado del material elegido."""
        try:
            invocation: GuildInvocation = await load_manager_invocation(interaction)
            material_id: int = read_single_selected_id(interaction)
            if self.purpose == MaterialPickPurpose.COLOR:
                await show_setup_screen(
                    interaction, invocation, self.goal_id, SetupMode.COLOR_PICK, selected_material_id=material_id
                )
                return
            if self.purpose == MaterialPickPurpose.REMOVE:
                await show_setup_screen(
                    interaction, invocation, self.goal_id, SetupMode.REMOVE_CONFIRM, selected_material_id=material_id
                )
                return
            materials: list[GoalMaterial] = await invocation.app_context.goals.list_active_materials(
                invocation.guild_id, self.goal_id
            )
            for material in materials:
                if material.id == material_id:
                    await interaction.response.send_modal(ChangeQuantityModal(self.goal_id, material))
                    return
            raise NotFoundError("Ese material ya no forma parte del objetivo.")
        except Exception as error:
            await report_interaction_error(interaction, error)


class SetupColorSelect(
    discord.ui.DynamicItem[SetupSelectItem], template=r"setupcolor:(?P<goal_id>[0-9]+):(?P<target_id>[0-9]+)"
):
    """Lista de colores. El destino es la barra total (0) o la de un material (su ID)."""

    def __init__(self, goal_id: int, target_id: int, options: list[discord.SelectOption] | None = None) -> None:
        select_options: list[discord.SelectOption] = (
            options if options else build_color_options(DEFAULT_PROGRESS_BAR_COLOR)
        )
        super().__init__(
            discord.ui.Select(
                custom_id=f"setupcolor:{goal_id}:{target_id}",
                placeholder="Elige un color",
                options=select_options,
                min_values=1,
                max_values=1,
                row=0,
            )
        )
        self.goal_id: int = goal_id
        self.target_id: int = target_id

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[discord.ui.View], match: re.Match[str], /
    ) -> Self:
        """Reconstruye la lista a partir del `custom_id`."""
        return cls(int(match["goal_id"]), int(match["target_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        """Guarda el color elegido y actualiza la vista previa y el panel."""
        try:
            invocation: GuildInvocation = await load_manager_invocation(interaction)
            selected_values: list[str] = read_selected_values(interaction)
            valid_color_values: set[str] = {color.value for color in ProgressBarColor}
            if len(selected_values) != 1 or selected_values[0] not in valid_color_values:
                raise ValidationError("Elige un color de la lista.")
            selected_color: ProgressBarColor = ProgressBarColor(selected_values[0])
            target_description: str = await self.save_color(invocation, selected_color)
            await show_main_screen_and_refresh_panel(
                interaction,
                invocation,
                self.goal_id,
                f"🎨 {target_description}: **{PROGRESS_BAR_COLOR_LABELS[selected_color].lower()}** "
                f"{get_color_preview(selected_color)}",
            )
        except Exception as error:
            await report_interaction_error(interaction, error)

    async def save_color(self, invocation: GuildInvocation, selected_color: ProgressBarColor) -> str:
        """Guarda el color en el objetivo o en el material y devuelve el nombre de la barra cambiada."""
        if self.target_id == GENERAL_COLOR_TARGET_ID:
            await invocation.app_context.goals.change_progress_bar_color(
                invocation.guild_id, self.goal_id, selected_color, invocation.member.id
            )
            return "Barra total"
        updated_material: GoalMaterial = await invocation.app_context.goals.change_material_color(
            invocation.guild_id, self.goal_id, self.target_id, selected_color, invocation.member.id
        )
        return f"Barra de {updated_material.material_name}"


class SetupChannelSelect(discord.ui.DynamicItem[SetupChannelSelectItem], template=r"setupchan:(?P<goal_id>[0-9]+)"):
    """Selector del canal donde publicar el panel."""

    def __init__(self, goal_id: int) -> None:
        super().__init__(
            discord.ui.ChannelSelect(
                custom_id=f"setupchan:{goal_id}",
                placeholder="Elige el canal del panel",
                channel_types=[discord.ChannelType.text, discord.ChannelType.news, discord.ChannelType.public_thread],
                min_values=1,
                max_values=1,
                row=0,
            )
        )
        self.goal_id: int = goal_id

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[discord.ui.View], match: re.Match[str], /
    ) -> Self:
        """Reconstruye el selector a partir del `custom_id`."""
        return cls(int(match["goal_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        """Publica el panel en el canal elegido."""
        try:
            invocation: GuildInvocation = await load_manager_invocation(interaction)
            channel_id: int = read_single_selected_id(interaction)
            guild: discord.Guild | None = interaction.guild
            target_channel: object = guild.get_channel_or_thread(channel_id) if guild is not None else None
            if not isinstance(target_channel, discord.TextChannel | discord.Thread):
                raise DomainError("No encuentro ese canal. Elige un canal de texto o un hilo público.")
            # Publicar implica varias llamadas a Discord: confirmamos ya la interacción para no superar los 3 s.
            await interaction.response.defer()
            panel_message: discord.Message = await invocation.app_context.panel_manager.publish_panel(
                invocation.guild_id, self.goal_id, target_channel, invocation.member.id
            )
            await show_setup_screen(
                interaction, invocation, self.goal_id, SetupMode.MAIN, f"✅ Panel publicado: {panel_message.jump_url}"
            )
        except Exception as error:
            await report_interaction_error(interaction, error)


# --------------------------------------------------------------------------------------------------
# Formularios
# --------------------------------------------------------------------------------------------------


def build_quantity_input(default_quantity: int | None = None) -> discord.ui.TextInput[discord.ui.View]:
    """Campo de cantidad común a los formularios."""
    return discord.ui.TextInput(
        placeholder="Ej. 5000",
        default=str(default_quantity) if default_quantity is not None else None,
        min_length=1,
        max_length=15,
    )


def build_material_list_input(required: bool) -> discord.ui.TextInput[discord.ui.View]:
    """Campo de texto largo para pegar una lista de materiales, uno por línea."""
    return discord.ui.TextInput(
        style=discord.TextStyle.paragraph,
        placeholder=MATERIAL_LIST_PLACEHOLDER,
        required=required,
        max_length=MATERIAL_LIST_MAX_LENGTH,
    )


class CreateGoalModal(discord.ui.Modal):
    """Formulario de creación: nombre, descripción, materiales iniciales y color."""

    def __init__(self) -> None:
        super().__init__(title="Nuevo objetivo de mejora", timeout=MODAL_TIMEOUT_SECONDS)
        self.name_input: discord.ui.TextInput[discord.ui.View] = discord.ui.TextInput(
            placeholder="Ej. Sede nivel 3", max_length=GOAL_NAME_MAX_LENGTH
        )
        self.description_input: discord.ui.TextInput[discord.ui.View] = discord.ui.TextInput(
            style=discord.TextStyle.paragraph, required=False, max_length=GOAL_DESCRIPTION_MAX_LENGTH
        )
        self.materials_input: discord.ui.TextInput[discord.ui.View] = build_material_list_input(required=False)
        self.color_select: discord.ui.Select[discord.ui.View] = discord.ui.Select(
            options=build_color_options(DEFAULT_PROGRESS_BAR_COLOR), required=False, min_values=0, max_values=1
        )
        self.add_item(discord.ui.Label(text="Nombre del objetivo", component=self.name_input))
        self.add_item(discord.ui.Label(text="Descripción (opcional)", component=self.description_input))
        self.add_item(
            discord.ui.Label(
                text="Materiales (opcional)",
                description="Uno por línea, «Nombre: cantidad». Podrás añadir más después.",
                component=self.materials_input,
            )
        )
        self.add_item(discord.ui.Label(text="Color de la barra total", component=self.color_select))

    def get_selected_color(self) -> ProgressBarColor:
        """Color elegido, o el predeterminado si no se eligió ninguno."""
        valid_color_values: set[str] = {color.value for color in ProgressBarColor}
        if len(self.color_select.values) == 1 and self.color_select.values[0] in valid_color_values:
            return ProgressBarColor(self.color_select.values[0])
        return DEFAULT_PROGRESS_BAR_COLOR

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Crea el objetivo con sus materiales en una sola operación y abre el asistente."""
        typed_materials: str = self.materials_input.value
        try:
            invocation: GuildInvocation = await load_manager_invocation(interaction)
            material_drafts: list[MaterialDraft] = parse_material_list(typed_materials)
            goal: Goal = await invocation.app_context.goals.create_goal(
                invocation.guild_id,
                self.name_input.value,
                self.description_input.value,
                invocation.member.id,
                material_drafts=material_drafts,
                progress_bar_color=self.get_selected_color(),
            )
            await send_new_setup_message(
                interaction,
                invocation,
                goal.id,
                f"✅ Objetivo creado con {len(material_drafts)} materiales.",
            )
        except DomainError as domain_error:
            await send_ephemeral(interaction, build_error_with_typed_text(domain_error.user_message, typed_materials))
        except Exception as error:
            await report_interaction_error(interaction, error)


class AddMaterialModal(discord.ui.Modal):
    """Formulario para añadir un material."""

    def __init__(self, goal_id: int) -> None:
        super().__init__(title="Añadir material", timeout=MODAL_TIMEOUT_SECONDS)
        self.goal_id: int = goal_id
        self.name_input: discord.ui.TextInput[discord.ui.View] = discord.ui.TextInput(
            placeholder="Ej. Madera", max_length=MATERIAL_NAME_MAX_LENGTH
        )
        self.quantity_input: discord.ui.TextInput[discord.ui.View] = build_quantity_input()
        self.add_item(discord.ui.Label(text="Material", component=self.name_input))
        self.add_item(discord.ui.Label(text="Cantidad necesaria", component=self.quantity_input))

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Guarda el material y vuelve a la pantalla principal."""
        try:
            invocation: GuildInvocation = await load_manager_invocation(interaction)
            added_material: GoalMaterial = await invocation.app_context.goals.add_material(
                invocation.guild_id,
                self.goal_id,
                self.name_input.value,
                parse_quantity_text(self.quantity_input.value),
                invocation.member.id,
            )
            await show_main_screen_and_refresh_panel(
                interaction,
                invocation,
                self.goal_id,
                f"✅ Añadido **{added_material.material_name}** ({format_quantity(added_material.required_quantity)}).",
            )
        except Exception as error:
            await report_interaction_error(interaction, error)


class BulkMaterialsModal(discord.ui.Modal):
    """Formulario para añadir varios materiales de golpe: se guardan todos o ninguno."""

    def __init__(self, goal_id: int) -> None:
        super().__init__(title="Añadir varios materiales", timeout=MODAL_TIMEOUT_SECONDS)
        self.goal_id: int = goal_id
        self.materials_input: discord.ui.TextInput[discord.ui.View] = build_material_list_input(required=True)
        self.add_item(
            discord.ui.Label(
                text="Materiales",
                description="Uno por línea: «Nombre: cantidad». También vale «5000 Madera».",
                component=self.materials_input,
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Interpreta la lista y guarda todos los materiales en una sola transacción."""
        typed_materials: str = self.materials_input.value
        try:
            invocation: GuildInvocation = await load_manager_invocation(interaction)
            material_drafts: list[MaterialDraft] = parse_material_list(typed_materials)
            added_materials: list[GoalMaterial] = await invocation.app_context.goals.add_materials(
                invocation.guild_id, self.goal_id, material_drafts, invocation.member.id
            )
            await show_main_screen_and_refresh_panel(
                interaction, invocation, self.goal_id, f"✅ Añadidos {len(added_materials)} materiales."
            )
        except DomainError as domain_error:
            await send_ephemeral(interaction, build_error_with_typed_text(domain_error.user_message, typed_materials))
        except Exception as error:
            await report_interaction_error(interaction, error)


class ChangeQuantityModal(discord.ui.Modal):
    """Formulario para cambiar la cantidad necesaria de un material."""

    def __init__(self, goal_id: int, material: GoalMaterial) -> None:
        super().__init__(
            title=truncate_text(f"Cantidad · {material.material_name}", MODAL_TITLE_LIMIT),
            timeout=MODAL_TIMEOUT_SECONDS,
        )
        self.goal_id: int = goal_id
        self.material_id: int = material.id
        self.quantity_input: discord.ui.TextInput[discord.ui.View] = build_quantity_input(material.required_quantity)
        self.add_item(
            discord.ui.Label(
                text="Nueva cantidad necesaria",
                description=f"Actual: {format_quantity(material.required_quantity)}",
                component=self.quantity_input,
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Guarda la nueva cantidad y vuelve a la pantalla principal."""
        try:
            invocation: GuildInvocation = await load_manager_invocation(interaction)
            updated_material: GoalMaterial = await invocation.app_context.goals.change_material_quantity(
                invocation.guild_id,
                self.goal_id,
                self.material_id,
                parse_quantity_text(self.quantity_input.value),
                invocation.member.id,
            )
            await show_main_screen_and_refresh_panel(
                interaction,
                invocation,
                self.goal_id,
                f"✏️ **{updated_material.material_name}**: ahora se necesitan "
                f"{format_quantity(updated_material.required_quantity)}.",
            )
        except Exception as error:
            await report_interaction_error(interaction, error)
