"""Pruebas de las pantallas y componentes del asistente de objetivos (sin conexión a Discord)."""

import re
from dataclasses import replace
from datetime import UTC, datetime

from guild_resources_bot.discord_ui.goal_setup import (
    AddMaterialModal,
    BulkMaterialsModal,
    ChangeQuantityModal,
    CreateGoalModal,
    SetupAction,
    SetupButton,
    SetupChannelSelect,
    SetupColorSelect,
    SetupMaterialSelect,
    SetupMode,
    SetupScreen,
    build_error_with_typed_text,
    build_setup_screen,
)
from guild_resources_bot.domain.models import (
    Goal,
    GoalMaterial,
    GoalProgress,
    GoalStatus,
    MaterialProgress,
    ProgressBarColor,
)
from guild_resources_bot.services.validation import MAX_MATERIALS_PER_GOAL

GOAL_ID: int = 7


def build_goal(status: GoalStatus = GoalStatus.OPEN, panel_channel_id: int | None = None) -> Goal:
    return Goal(
        id=GOAL_ID,
        guild_id=1,
        name="Sede nivel 3",
        description="",
        status=status,
        panel_channel_id=panel_channel_id,
        panel_message_id=None if panel_channel_id is None else 99,
        created_by_user_id=1,
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
        closed_by_user_id=None,
        closed_at=None,
        progress_bar_color=ProgressBarColor.BLUE,
    )


def build_material_progress(material_id: int, name: str, contributed: int = 0) -> MaterialProgress:
    material: GoalMaterial = GoalMaterial(
        id=material_id, goal_id=GOAL_ID, material_name=name, required_quantity=100, is_removed=False
    )
    return MaterialProgress(material=material, contributed_quantity=contributed)


def build_progress(material_count: int = 2, status: GoalStatus = GoalStatus.OPEN) -> GoalProgress:
    materials: list[MaterialProgress] = []
    for index in range(material_count):
        materials.append(build_material_progress(index + 1, f"Material {index + 1}", contributed=index * 30))
    return GoalProgress(goal=build_goal(status), materials=materials)


def collect_custom_ids(screen: SetupScreen) -> list[str]:
    custom_ids: list[str] = []
    for child in screen.view.children:
        assert isinstance(child, SetupButton | SetupMaterialSelect | SetupColorSelect | SetupChannelSelect)
        custom_ids.append(child.custom_id)
    return custom_ids


def find_button(screen: SetupScreen, action: SetupAction) -> SetupButton:
    for child in screen.view.children:
        if isinstance(child, SetupButton) and child.action == action:
            return child
    raise AssertionError(f"No está el botón {action}")


async def test_main_screen_shows_all_actions_and_preview() -> None:
    screen: SetupScreen = build_setup_screen(build_progress())

    assert collect_custom_ids(screen) == [
        "setup:7:add",
        "setup:7:bulk",
        "setup:7:edit",
        "setup:7:remove",
        "setup:7:color",
        "setup:7:publish",
        "setup:7:refresh",
        "setup:7:close",
    ]
    assert "solo tú ves este mensaje" in screen.content
    assert "aún no está publicado" in screen.content
    assert screen.embed.title == "🏗️ Sede nivel 3"
    assert "🟦" in str(screen.embed.description)


async def test_main_screen_disables_actions_that_need_materials() -> None:
    screen: SetupScreen = build_setup_screen(build_progress(material_count=0))

    assert find_button(screen, SetupAction.EDIT).item.disabled
    assert find_button(screen, SetupAction.REMOVE).item.disabled
    assert find_button(screen, SetupAction.PUBLISH).item.disabled
    assert not find_button(screen, SetupAction.ADD).item.disabled


async def test_full_goal_disables_adding() -> None:
    screen: SetupScreen = build_setup_screen(build_progress(material_count=MAX_MATERIALS_PER_GOAL))
    assert find_button(screen, SetupAction.ADD).item.disabled
    assert find_button(screen, SetupAction.BULK).item.disabled


async def test_published_goal_shows_channel() -> None:
    progress: GoalProgress = replace(build_progress(), goal=build_goal(panel_channel_id=555))
    screen: SetupScreen = build_setup_screen(progress)
    assert "<#555>" in screen.content


async def test_closed_goal_only_allows_color_and_refresh() -> None:
    screen: SetupScreen = build_setup_screen(build_progress(status=GoalStatus.COMPLETED))
    assert collect_custom_ids(screen) == ["setup:7:color", "setup:7:refresh"]
    assert "solo se puede cambiar el color" in screen.content

    forced_screen: SetupScreen = build_setup_screen(build_progress(status=GoalStatus.COMPLETED), SetupMode.EDIT_PICK)
    assert collect_custom_ids(forced_screen) == ["setup:7:color", "setup:7:refresh"]


async def test_pick_screens_offer_select_and_back() -> None:
    edit_screen: SetupScreen = build_setup_screen(build_progress(), SetupMode.EDIT_PICK)
    remove_screen: SetupScreen = build_setup_screen(build_progress(), SetupMode.REMOVE_PICK)
    color_screen: SetupScreen = build_setup_screen(build_progress(), SetupMode.COLOR_PICK)
    publish_screen: SetupScreen = build_setup_screen(build_progress(), SetupMode.PUBLISH_PICK)

    assert collect_custom_ids(edit_screen) == ["setupmat:7:edit", "setup:7:back"]
    assert collect_custom_ids(remove_screen) == ["setupmat:7:remove", "setup:7:back"]
    assert collect_custom_ids(color_screen) == ["setupcolor:7:0", "setup:7:back"]
    assert collect_custom_ids(publish_screen) == ["setupchan:7", "setup:7:back"]

    material_select = edit_screen.view.children[0]
    assert isinstance(material_select, SetupMaterialSelect)
    assert [option.value for option in material_select.item.options] == ["1", "2"]

    color_select = color_screen.view.children[0]
    assert isinstance(color_select, SetupColorSelect)
    default_options: list[str] = [option.value for option in color_select.item.options if option.default]
    assert default_options == ["BLUE"]
    assert len(color_select.item.options) == len(ProgressBarColor)


async def test_pick_screen_without_materials_falls_back_to_main() -> None:
    screen: SetupScreen = build_setup_screen(build_progress(material_count=0), SetupMode.REMOVE_PICK)
    assert "setup:7:add" in collect_custom_ids(screen)


async def test_remove_confirmation_warns_about_contributions() -> None:
    screen: SetupScreen = build_setup_screen(build_progress(), SetupMode.REMOVE_CONFIRM, selected_material_id=2)

    assert collect_custom_ids(screen) == ["setup:7:confirm_remove:2", "setup:7:back"]
    assert "**30** unidades aportadas" in screen.content
    assert "se conservan en el historial" in screen.content

    missing_material_screen: SetupScreen = build_setup_screen(
        build_progress(), SetupMode.REMOVE_CONFIRM, selected_material_id=999
    )
    assert "setup:7:add" in collect_custom_ids(missing_material_screen)


async def test_close_confirmation_offers_both_outcomes() -> None:
    screen: SetupScreen = build_setup_screen(build_progress(), SetupMode.CLOSE_CONFIRM)
    assert collect_custom_ids(screen) == ["setup:7:close_completed", "setup:7:close_cancelled", "setup:7:back"]


async def test_every_custom_id_matches_its_template_after_restart() -> None:
    all_screens: list[SetupScreen] = [
        build_setup_screen(build_progress()),
        build_setup_screen(build_progress(), SetupMode.EDIT_PICK),
        build_setup_screen(build_progress(), SetupMode.REMOVE_CONFIRM, selected_material_id=1),
        build_setup_screen(build_progress(), SetupMode.COLOR_PICK),
        build_setup_screen(build_progress(), SetupMode.PUBLISH_PICK),
        build_setup_screen(build_progress(), SetupMode.CLOSE_CONFIRM),
    ]
    for screen in all_screens:
        for child in screen.view.children:
            assert isinstance(child, SetupButton | SetupMaterialSelect | SetupColorSelect | SetupChannelSelect)
            template: re.Pattern[str] = type(child).__discord_ui_compiled_template__
            assert template.fullmatch(child.custom_id) is not None, child.custom_id
            assert len(child.custom_id) <= 100


async def test_setup_screens_serialize_within_discord_limits() -> None:
    long_notice: str = "x" * 5000
    screen: SetupScreen = build_setup_screen(build_progress(material_count=MAX_MATERIALS_PER_GOAL), notice=long_notice)
    assert len(screen.content) <= 2000
    assert len(screen.view.to_components()) <= 5


async def test_modals_build_valid_components() -> None:
    material: GoalMaterial = GoalMaterial(
        id=3,
        goal_id=GOAL_ID,
        material_name="Un material con nombre larguísimo de verdad",
        required_quantity=1500,
        is_removed=False,
    )
    create_modal: CreateGoalModal = CreateGoalModal()
    quantity_modal: ChangeQuantityModal = ChangeQuantityModal(GOAL_ID, material)

    assert len(create_modal.to_components()) == 4
    assert create_modal.get_selected_color() == ProgressBarColor.GREEN
    assert len(AddMaterialModal(GOAL_ID).to_components()) == 2
    assert len(BulkMaterialsModal(GOAL_ID).to_components()) == 1
    assert len(quantity_modal.title) <= 45
    assert quantity_modal.quantity_input.default == "1500"


def test_error_message_returns_typed_text_when_it_fits() -> None:
    message: str = build_error_with_typed_text("Error en línea 2", "Madera: 5\nPiedra")
    assert "Madera: 5\nPiedra" in message

    huge_message: str = build_error_with_typed_text("Error", "x" * 3000)
    assert huge_message == "Error"


async def test_color_flow_lets_choose_total_bar_or_each_material() -> None:
    progress: GoalProgress = build_progress()
    target_screen: SetupScreen = build_setup_screen(progress, SetupMode.COLOR_TARGET_PICK)

    assert collect_custom_ids(target_screen) == ["setupmat:7:color", "setup:7:back"]
    target_select = target_screen.view.children[0]
    assert isinstance(target_select, SetupMaterialSelect)
    assert [option.value for option in target_select.item.options] == ["0", "1", "2"]

    material_color_screen: SetupScreen = build_setup_screen(progress, SetupMode.COLOR_PICK, selected_material_id=2)
    assert collect_custom_ids(material_color_screen) == ["setupcolor:7:2", "setup:7:back"]
    assert "Material 2" in material_color_screen.content

    total_color_screen: SetupScreen = build_setup_screen(progress, SetupMode.COLOR_PICK, selected_material_id=0)
    assert collect_custom_ids(total_color_screen) == ["setupcolor:7:0", "setup:7:back"]
    assert "barra total" in total_color_screen.content

    missing_target_screen: SetupScreen = build_setup_screen(progress, SetupMode.COLOR_PICK, selected_material_id=999)
    assert "setup:7:add" in collect_custom_ids(missing_target_screen)


async def test_closed_goal_still_allows_recoloring_materials() -> None:
    closed_progress: GoalProgress = build_progress(status=GoalStatus.COMPLETED)
    target_screen: SetupScreen = build_setup_screen(closed_progress, SetupMode.COLOR_TARGET_PICK)
    color_screen: SetupScreen = build_setup_screen(closed_progress, SetupMode.COLOR_PICK, selected_material_id=1)

    assert collect_custom_ids(target_screen) == ["setupmat:7:color", "setup:7:back"]
    assert collect_custom_ids(color_screen) == ["setupcolor:7:1", "setup:7:back"]
