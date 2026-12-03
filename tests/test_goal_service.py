"""Pruebas de la gestión de objetivos y materiales."""

import pytest

from guild_resources_bot.domain.errors import ConflictError, NotFoundError, ValidationError
from guild_resources_bot.domain.models import Goal, GoalMaterial, GoalProgress, GoalStatus, ProgressBarColor
from guild_resources_bot.services.material_list_parser import MaterialDraft
from guild_resources_bot.services.validation import MAX_MATERIALS_PER_GOAL
from tests.conftest import GUILD_ID, MANAGER_ID, OTHER_GUILD_ID, ServiceSet


async def test_create_goal_normalizes_name(services: ServiceSet) -> None:
    goal: Goal = await services.goals.create_goal(GUILD_ID, "  Sede   nivel 3 ", "Mejora", MANAGER_ID)

    assert goal.name == "Sede nivel 3"
    assert goal.description == "Mejora"
    assert goal.status == GoalStatus.OPEN
    assert goal.created_by_user_id == MANAGER_ID


async def test_duplicate_open_goal_name_is_rejected_case_insensitive(services: ServiceSet) -> None:
    await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID)
    with pytest.raises(ConflictError):
        await services.goals.create_goal(GUILD_ID, "SEDE", None, MANAGER_ID)


async def test_same_goal_name_allowed_after_closing_or_in_other_guild(services: ServiceSet) -> None:
    first_goal: Goal = await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID)
    await services.goals.create_goal(OTHER_GUILD_ID, "Sede", None, MANAGER_ID)
    await services.goals.close_goal(GUILD_ID, first_goal.id, GoalStatus.COMPLETED, MANAGER_ID)

    reopened_goal: Goal = await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID)
    assert reopened_goal.id != first_goal.id


@pytest.mark.parametrize("invalid_name", ["", "   ", "x" * 81])
async def test_invalid_goal_name_is_rejected(services: ServiceSet, invalid_name: str) -> None:
    with pytest.raises(ValidationError):
        await services.goals.create_goal(GUILD_ID, invalid_name, None, MANAGER_ID)


async def test_materials_lifecycle(services: ServiceSet) -> None:
    goal: Goal = await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID)
    wood: GoalMaterial = await services.goals.add_material(GUILD_ID, goal.id, "Madera", 500, MANAGER_ID)
    stone: GoalMaterial = await services.goals.add_material(GUILD_ID, goal.id, "Piedra", 300, MANAGER_ID)

    await services.goals.change_material_quantity(GUILD_ID, goal.id, wood.id, 800, MANAGER_ID)
    await services.goals.remove_material(GUILD_ID, goal.id, stone.id, MANAGER_ID)

    materials: list[GoalMaterial] = await services.goals.list_active_materials(GUILD_ID, goal.id)
    assert [(material.material_name, material.required_quantity) for material in materials] == [("Madera", 800)]


async def test_duplicate_material_is_rejected(services: ServiceSet) -> None:
    goal: Goal = await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID)
    await services.goals.add_material(GUILD_ID, goal.id, "Madera", 500, MANAGER_ID)
    with pytest.raises(ConflictError):
        await services.goals.add_material(GUILD_ID, goal.id, "madera", 10, MANAGER_ID)


async def test_removed_material_name_can_be_added_again(services: ServiceSet) -> None:
    goal: Goal = await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID)
    wood: GoalMaterial = await services.goals.add_material(GUILD_ID, goal.id, "Madera", 500, MANAGER_ID)
    await services.goals.remove_material(GUILD_ID, goal.id, wood.id, MANAGER_ID)

    new_wood: GoalMaterial = await services.goals.add_material(GUILD_ID, goal.id, "Madera", 50, MANAGER_ID)
    assert new_wood.id != wood.id


@pytest.mark.parametrize("invalid_quantity", [0, -5, 1_000_000_001])
async def test_invalid_required_quantity_is_rejected(services: ServiceSet, invalid_quantity: int) -> None:
    goal: Goal = await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID)
    with pytest.raises(ValidationError):
        await services.goals.add_material(GUILD_ID, goal.id, "Madera", invalid_quantity, MANAGER_ID)


async def test_material_limit_is_enforced(services: ServiceSet) -> None:
    goal: Goal = await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID)
    for material_number in range(MAX_MATERIALS_PER_GOAL):
        await services.goals.add_material(GUILD_ID, goal.id, f"Material {material_number}", 1, MANAGER_ID)
    with pytest.raises(ValidationError):
        await services.goals.add_material(GUILD_ID, goal.id, "Uno más", 1, MANAGER_ID)


async def test_closed_goal_cannot_be_modified(services: ServiceSet) -> None:
    goal: Goal = await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID)
    closed_goal: Goal = await services.goals.close_goal(GUILD_ID, goal.id, GoalStatus.CANCELLED, MANAGER_ID)

    assert closed_goal.status == GoalStatus.CANCELLED
    assert closed_goal.closed_by_user_id == MANAGER_ID
    with pytest.raises(ConflictError):
        await services.goals.add_material(GUILD_ID, goal.id, "Madera", 1, MANAGER_ID)
    with pytest.raises(ConflictError):
        await services.goals.close_goal(GUILD_ID, goal.id, GoalStatus.COMPLETED, MANAGER_ID)


async def test_goal_from_other_guild_is_not_visible(services: ServiceSet) -> None:
    goal: Goal = await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID)
    with pytest.raises(NotFoundError):
        await services.goals.get_goal(OTHER_GUILD_ID, goal.id)
    with pytest.raises(NotFoundError):
        await services.goals.add_material(OTHER_GUILD_ID, goal.id, "Madera", 1, MANAGER_ID)


async def test_material_from_other_goal_is_rejected(services: ServiceSet) -> None:
    first_goal: Goal = await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID)
    second_goal: Goal = await services.goals.create_goal(GUILD_ID, "Muralla", None, MANAGER_ID)
    wood: GoalMaterial = await services.goals.add_material(GUILD_ID, first_goal.id, "Madera", 5, MANAGER_ID)

    with pytest.raises(NotFoundError):
        await services.goals.change_material_quantity(GUILD_ID, second_goal.id, wood.id, 10, MANAGER_ID)


async def test_list_goals_filters_open(services: ServiceSet) -> None:
    open_goal: Goal = await services.goals.create_goal(GUILD_ID, "Abierto", None, MANAGER_ID)
    closed_goal: Goal = await services.goals.create_goal(GUILD_ID, "Cerrado", None, MANAGER_ID)
    await services.goals.close_goal(GUILD_ID, closed_goal.id, GoalStatus.COMPLETED, MANAGER_ID)

    open_goals: list[Goal] = await services.goals.list_goals(GUILD_ID, only_open=True)
    all_goals: list[Goal] = await services.goals.list_goals(GUILD_ID, only_open=False)

    assert [goal.id for goal in open_goals] == [open_goal.id]
    assert len(all_goals) == 2


async def test_panel_location_is_stored(services: ServiceSet) -> None:
    goal: Goal = await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID)
    await services.goals.register_panel_location(GUILD_ID, goal.id, 555, 777, MANAGER_ID)

    progress: GoalProgress = await services.goals.get_goal_progress(GUILD_ID, goal.id)
    assert progress.goal.panel_channel_id == 555
    assert progress.goal.panel_message_id == 777


async def test_every_change_is_audited(services: ServiceSet) -> None:
    goal: Goal = await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID)
    wood: GoalMaterial = await services.goals.add_material(GUILD_ID, goal.id, "Madera", 5, MANAGER_ID)
    await services.goals.change_material_quantity(GUILD_ID, goal.id, wood.id, 6, MANAGER_ID)
    await services.goals.close_goal(GUILD_ID, goal.id, GoalStatus.COMPLETED, MANAGER_ID)

    async with (
        services.database.read() as connection,
        connection.execute("SELECT action FROM audit_log ORDER BY id") as cursor,
    ):
        actions: list[str] = [str(row["action"]) async for row in cursor]
    assert actions == ["GOAL_CREATED", "MATERIAL_ADDED", "MATERIAL_QUANTITY_CHANGED", "GOAL_CLOSED"]


# --- Altas en lote y color ------------------------------------------------------------------------


async def test_create_goal_with_materials_and_color(services: ServiceSet) -> None:
    drafts: list[MaterialDraft] = [MaterialDraft("Madera", 5000), MaterialDraft("Piedra", 2000)]
    goal: Goal = await services.goals.create_goal(
        GUILD_ID, "Sede", None, MANAGER_ID, material_drafts=drafts, progress_bar_color=ProgressBarColor.ORANGE
    )

    assert goal.progress_bar_color == ProgressBarColor.ORANGE
    materials: list[GoalMaterial] = await services.goals.list_active_materials(GUILD_ID, goal.id)
    assert [(material.material_name, material.required_quantity) for material in materials] == [
        ("Madera", 5000),
        ("Piedra", 2000),
    ]


async def test_create_goal_is_all_or_nothing(services: ServiceSet) -> None:
    invalid_drafts: list[MaterialDraft] = [MaterialDraft("Madera", 5000), MaterialDraft("Piedra", 0)]
    with pytest.raises(ValidationError):
        await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID, material_drafts=invalid_drafts)

    assert await services.goals.list_goals(GUILD_ID, only_open=False) == []


async def test_add_materials_batch_is_all_or_nothing(services: ServiceSet) -> None:
    goal: Goal = await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID)
    await services.goals.add_material(GUILD_ID, goal.id, "Madera", 10, MANAGER_ID)

    batch_with_duplicate: list[MaterialDraft] = [MaterialDraft("Hierro", 5), MaterialDraft("MADERA", 3)]
    with pytest.raises(ConflictError):
        await services.goals.add_materials(GUILD_ID, goal.id, batch_with_duplicate, MANAGER_ID)

    materials: list[GoalMaterial] = await services.goals.list_active_materials(GUILD_ID, goal.id)
    assert [material.material_name for material in materials] == ["Madera"]


async def test_add_materials_batch_respects_limit(services: ServiceSet) -> None:
    goal: Goal = await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID)
    first_batch: list[MaterialDraft] = [MaterialDraft(f"M{index}", 1) for index in range(MAX_MATERIALS_PER_GOAL - 1)]
    await services.goals.add_materials(GUILD_ID, goal.id, first_batch, MANAGER_ID)

    with pytest.raises(ValidationError, match="quedan 1 huecos"):
        await services.goals.add_materials(
            GUILD_ID, goal.id, [MaterialDraft("A", 1), MaterialDraft("B", 1)], MANAGER_ID
        )


async def test_empty_batch_is_rejected(services: ServiceSet) -> None:
    goal: Goal = await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID)
    with pytest.raises(ValidationError):
        await services.goals.add_materials(GUILD_ID, goal.id, [], MANAGER_ID)


async def test_color_change_is_saved_audited_and_allowed_on_closed_goals(services: ServiceSet) -> None:
    goal: Goal = await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID)
    assert goal.progress_bar_color == ProgressBarColor.GREEN
    await services.goals.close_goal(GUILD_ID, goal.id, GoalStatus.COMPLETED, MANAGER_ID)

    recolored_goal: Goal = await services.goals.change_progress_bar_color(
        GUILD_ID, goal.id, ProgressBarColor.BLUE, MANAGER_ID
    )

    assert recolored_goal.progress_bar_color == ProgressBarColor.BLUE
    async with (
        services.database.read() as connection,
        connection.execute("SELECT payload_json FROM audit_log WHERE action = 'GOAL_COLOR_CHANGED'") as cursor,
    ):
        payloads: list[str] = [str(row["payload_json"]) async for row in cursor]
    assert len(payloads) == 1 and '"new_color": "BLUE"' in payloads[0] and '"previous_color": "GREEN"' in payloads[0]


async def test_new_materials_get_distinct_colors_automatically(services: ServiceSet) -> None:
    drafts: list[MaterialDraft] = [MaterialDraft("Madera", 1), MaterialDraft("Piedra", 1), MaterialDraft("Hierro", 1)]
    goal: Goal = await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID, material_drafts=drafts)
    single_material: GoalMaterial = await services.goals.add_material(GUILD_ID, goal.id, "Tela", 1, MANAGER_ID)

    materials: list[GoalMaterial] = await services.goals.list_active_materials(GUILD_ID, goal.id)
    assigned_colors: list[ProgressBarColor] = [material.progress_bar_color for material in materials]
    assert assigned_colors == [
        ProgressBarColor.GREEN,
        ProgressBarColor.BLUE,
        ProgressBarColor.ORANGE,
        ProgressBarColor.PURPLE,
    ]
    assert single_material.progress_bar_color == ProgressBarColor.PURPLE


async def test_freed_color_is_reused_and_manual_colors_are_respected(services: ServiceSet) -> None:
    goal: Goal = await services.goals.create_goal(
        GUILD_ID, "Sede", None, MANAGER_ID, material_drafts=[MaterialDraft("Madera", 1), MaterialDraft("Piedra", 1)]
    )
    materials: list[GoalMaterial] = await services.goals.list_active_materials(GUILD_ID, goal.id)
    await services.goals.remove_material(GUILD_ID, goal.id, materials[0].id, MANAGER_ID)
    recolored: GoalMaterial = await services.goals.change_material_color(
        GUILD_ID, goal.id, materials[1].id, ProgressBarColor.RED, MANAGER_ID
    )

    new_material: GoalMaterial = await services.goals.add_material(GUILD_ID, goal.id, "Hierro", 1, MANAGER_ID)

    assert recolored.progress_bar_color == ProgressBarColor.RED
    assert new_material.progress_bar_color == ProgressBarColor.GREEN


async def test_material_color_change_is_audited_and_scoped(services: ServiceSet) -> None:
    goal: Goal = await services.goals.create_goal(
        GUILD_ID, "Sede", None, MANAGER_ID, material_drafts=[MaterialDraft("Madera", 1)]
    )
    other_goal: Goal = await services.goals.create_goal(GUILD_ID, "Muralla", None, MANAGER_ID)
    wood: GoalMaterial = (await services.goals.list_active_materials(GUILD_ID, goal.id))[0]

    with pytest.raises(NotFoundError):
        await services.goals.change_material_color(GUILD_ID, other_goal.id, wood.id, ProgressBarColor.RED, MANAGER_ID)
    with pytest.raises(NotFoundError):
        await services.goals.change_material_color(OTHER_GUILD_ID, goal.id, wood.id, ProgressBarColor.RED, MANAGER_ID)

    await services.goals.close_goal(GUILD_ID, goal.id, GoalStatus.COMPLETED, MANAGER_ID)
    await services.goals.change_material_color(GUILD_ID, goal.id, wood.id, ProgressBarColor.YELLOW, MANAGER_ID)
    async with (
        services.database.read() as connection,
        connection.execute("SELECT payload_json FROM audit_log WHERE action = 'MATERIAL_COLOR_CHANGED'") as cursor,
    ):
        payloads: list[str] = [str(row["payload_json"]) async for row in cursor]
    assert len(payloads) == 1 and '"new_color": "YELLOW"' in payloads[0]
