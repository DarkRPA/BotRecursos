"""Pruebas de aportaciones, deshacer/anular e informes de participación."""

from dataclasses import dataclass
from datetime import timedelta

import pytest

from guild_resources_bot.domain.errors import ConflictError, NotFoundError, ValidationError
from guild_resources_bot.domain.models import ContributorSummary, Goal, GoalMaterial, GoalStatus
from guild_resources_bot.services.contribution_service import ContributionResult, VoidResult
from tests.conftest import ALICE_ID, BOB_ID, GUILD_ID, MANAGER_ID, OTHER_GUILD_ID, ServiceSet


@dataclass
class GoalFixture:
    goal: Goal
    wood: GoalMaterial
    stone: GoalMaterial


async def create_goal_with_materials(services: ServiceSet) -> GoalFixture:
    goal: Goal = await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID)
    wood: GoalMaterial = await services.goals.add_material(GUILD_ID, goal.id, "Madera", 100, MANAGER_ID)
    stone: GoalMaterial = await services.goals.add_material(GUILD_ID, goal.id, "Piedra", 50, MANAGER_ID)
    return GoalFixture(goal=goal, wood=wood, stone=stone)


async def test_contribution_updates_progress(services: ServiceSet) -> None:
    fixture: GoalFixture = await create_goal_with_materials(services)

    result: ContributionResult = await services.contributions.contribute(
        GUILD_ID, fixture.goal.id, fixture.wood.id, ALICE_ID, "Alice", 40
    )

    assert result.contribution.quantity == 40
    assert result.contribution.material_name == "Madera"
    wood_progress = result.progress_after.materials[0]
    assert wood_progress.contributed_quantity == 40
    assert wood_progress.missing_quantity == 60
    assert result.progress_after.overall_ratio == pytest.approx(40 / 150)
    assert not result.material_just_completed
    assert not result.goal_just_completed


async def test_completion_flags_fire_only_on_transition(services: ServiceSet) -> None:
    fixture: GoalFixture = await create_goal_with_materials(services)
    goal_id: int = fixture.goal.id

    wood_done: ContributionResult = await services.contributions.contribute(
        GUILD_ID, goal_id, fixture.wood.id, ALICE_ID, "Alice", 100
    )
    assert wood_done.material_just_completed and not wood_done.goal_just_completed

    goal_done: ContributionResult = await services.contributions.contribute(
        GUILD_ID, goal_id, fixture.stone.id, BOB_ID, "Bob", 60
    )
    assert goal_done.material_just_completed and goal_done.goal_just_completed
    assert goal_done.progress_after.materials[1].surplus_quantity == 10
    assert goal_done.progress_after.overall_ratio == pytest.approx(1.0)

    extra: ContributionResult = await services.contributions.contribute(
        GUILD_ID, goal_id, fixture.stone.id, BOB_ID, "Bob", 5
    )
    assert not extra.material_just_completed and not extra.goal_just_completed


@pytest.mark.parametrize("invalid_quantity", [0, -1])
async def test_invalid_contribution_quantity_is_rejected(services: ServiceSet, invalid_quantity: int) -> None:
    fixture: GoalFixture = await create_goal_with_materials(services)
    with pytest.raises(ValidationError):
        await services.contributions.contribute(
            GUILD_ID, fixture.goal.id, fixture.wood.id, ALICE_ID, "Alice", invalid_quantity
        )


async def test_cannot_contribute_to_closed_goal_or_removed_material(services: ServiceSet) -> None:
    fixture: GoalFixture = await create_goal_with_materials(services)
    await services.goals.remove_material(GUILD_ID, fixture.goal.id, fixture.stone.id, MANAGER_ID)
    with pytest.raises(NotFoundError):
        await services.contributions.contribute(GUILD_ID, fixture.goal.id, fixture.stone.id, ALICE_ID, "Alice", 1)

    await services.goals.close_goal(GUILD_ID, fixture.goal.id, GoalStatus.COMPLETED, MANAGER_ID)
    with pytest.raises(ConflictError):
        await services.contributions.contribute(GUILD_ID, fixture.goal.id, fixture.wood.id, ALICE_ID, "Alice", 1)


async def test_cannot_contribute_across_guilds(services: ServiceSet) -> None:
    fixture: GoalFixture = await create_goal_with_materials(services)
    with pytest.raises(NotFoundError):
        await services.contributions.contribute(OTHER_GUILD_ID, fixture.goal.id, fixture.wood.id, ALICE_ID, "Alice", 1)


async def test_undo_last_contribution_within_window(services: ServiceSet) -> None:
    fixture: GoalFixture = await create_goal_with_materials(services)
    await services.contributions.contribute(GUILD_ID, fixture.goal.id, fixture.wood.id, ALICE_ID, "Alice", 10)
    services.clock.advance(timedelta(minutes=1))
    await services.contributions.contribute(GUILD_ID, fixture.goal.id, fixture.wood.id, ALICE_ID, "Alice", 25)

    services.clock.advance(timedelta(minutes=5))
    undo_result: VoidResult = await services.contributions.undo_last_contribution(GUILD_ID, ALICE_ID)

    assert undo_result.contribution.quantity == 25
    assert undo_result.contribution.is_voided
    assert undo_result.contribution.voided_by_user_id == ALICE_ID
    assert undo_result.progress_after.materials[0].contributed_quantity == 10


async def test_undo_outside_window_is_rejected(services: ServiceSet) -> None:
    fixture: GoalFixture = await create_goal_with_materials(services)
    await services.contributions.contribute(GUILD_ID, fixture.goal.id, fixture.wood.id, ALICE_ID, "Alice", 10)
    services.clock.advance(timedelta(minutes=16))
    with pytest.raises(ConflictError, match="15 minutos"):
        await services.contributions.undo_last_contribution(GUILD_ID, ALICE_ID)


async def test_undo_without_contributions_is_rejected(services: ServiceSet) -> None:
    with pytest.raises(NotFoundError):
        await services.contributions.undo_last_contribution(GUILD_ID, ALICE_ID)


async def test_manager_void_keeps_history(services: ServiceSet) -> None:
    fixture: GoalFixture = await create_goal_with_materials(services)
    result: ContributionResult = await services.contributions.contribute(
        GUILD_ID, fixture.goal.id, fixture.wood.id, ALICE_ID, "Alice", 999
    )

    void_result: VoidResult = await services.contributions.void_contribution(
        GUILD_ID, result.contribution.id, MANAGER_ID, "Cantidad mal escrita"
    )

    assert void_result.contribution.void_reason == "Cantidad mal escrita"
    assert void_result.progress_after.materials[0].contributed_quantity == 0
    all_contributions = await services.contributions.list_goal_contributions(
        GUILD_ID, fixture.goal.id, include_voided=True
    )
    assert len(all_contributions) == 1 and all_contributions[0].is_voided
    with pytest.raises(ConflictError):
        await services.contributions.void_contribution(GUILD_ID, result.contribution.id, MANAGER_ID, "otra vez")


async def test_void_requires_reason_and_same_guild(services: ServiceSet) -> None:
    fixture: GoalFixture = await create_goal_with_materials(services)
    result: ContributionResult = await services.contributions.contribute(
        GUILD_ID, fixture.goal.id, fixture.wood.id, ALICE_ID, "Alice", 1
    )
    with pytest.raises(ValidationError):
        await services.contributions.void_contribution(GUILD_ID, result.contribution.id, MANAGER_ID, "   ")
    with pytest.raises(NotFoundError):
        await services.contributions.void_contribution(OTHER_GUILD_ID, result.contribution.id, MANAGER_ID, "x")


async def test_goal_participation_report(services: ServiceSet) -> None:
    fixture: GoalFixture = await create_goal_with_materials(services)
    goal_id: int = fixture.goal.id
    await services.contributions.contribute(GUILD_ID, goal_id, fixture.wood.id, ALICE_ID, "Alice", 30)
    await services.contributions.contribute(GUILD_ID, goal_id, fixture.stone.id, ALICE_ID, "Alice", 20)
    await services.contributions.contribute(GUILD_ID, goal_id, fixture.wood.id, BOB_ID, "Bob", 70)
    voided = await services.contributions.contribute(GUILD_ID, goal_id, fixture.wood.id, BOB_ID, "Bob", 500)
    await services.contributions.void_contribution(GUILD_ID, voided.contribution.id, MANAGER_ID, "error")

    _, summaries = await services.reports.build_goal_participation(GUILD_ID, goal_id)

    assert [(summary.display_name, summary.total_quantity) for summary in summaries] == [("Bob", 70), ("Alice", 50)]
    alice_summary: ContributorSummary = summaries[1]
    assert alice_summary.contribution_count == 2
    assert alice_summary.quantity_by_material == {"Madera": 30, "Piedra": 20}


async def test_material_participation_report(services: ServiceSet) -> None:
    fixture: GoalFixture = await create_goal_with_materials(services)
    await services.contributions.contribute(GUILD_ID, fixture.goal.id, fixture.wood.id, ALICE_ID, "Alice", 30)
    await services.contributions.contribute(GUILD_ID, fixture.goal.id, fixture.stone.id, BOB_ID, "Bob", 20)

    _, material, summaries = await services.reports.build_material_participation(
        GUILD_ID, fixture.goal.id, fixture.stone.id
    )

    assert material.material_name == "Piedra"
    assert [(summary.display_name, summary.total_quantity) for summary in summaries] == [("Bob", 20)]


async def test_guild_ranking_spans_goals_and_uses_latest_name(services: ServiceSet) -> None:
    first: GoalFixture = await create_goal_with_materials(services)
    await services.contributions.contribute(GUILD_ID, first.goal.id, first.wood.id, ALICE_ID, "Alice", 10)
    await services.goals.close_goal(GUILD_ID, first.goal.id, GoalStatus.COMPLETED, MANAGER_ID)

    second_goal: Goal = await services.goals.create_goal(GUILD_ID, "Muralla", None, MANAGER_ID)
    iron: GoalMaterial = await services.goals.add_material(GUILD_ID, second_goal.id, "Hierro", 10, MANAGER_ID)
    services.clock.advance(timedelta(days=1))
    await services.contributions.contribute(GUILD_ID, second_goal.id, iron.id, ALICE_ID, "Alice la Herrera", 5)

    ranking: list[ContributorSummary] = await services.reports.build_guild_ranking(GUILD_ID)

    assert len(ranking) == 1
    assert ranking[0].display_name == "Alice la Herrera"
    assert ranking[0].total_quantity == 15
    assert await services.reports.build_guild_ranking(OTHER_GUILD_ID) == []


async def test_csv_export_includes_voided_rows(services: ServiceSet) -> None:
    fixture: GoalFixture = await create_goal_with_materials(services)
    kept = await services.contributions.contribute(GUILD_ID, fixture.goal.id, fixture.wood.id, ALICE_ID, "Ana; B", 3)
    voided = await services.contributions.contribute(GUILD_ID, fixture.goal.id, fixture.wood.id, BOB_ID, "Bob", 9)
    await services.contributions.void_contribution(GUILD_ID, voided.contribution.id, MANAGER_ID, "duplicada")

    _, csv_text = await services.reports.export_goal_contributions_csv(GUILD_ID, fixture.goal.id)
    csv_lines: list[str] = csv_text.strip().split("\n")

    assert csv_lines[0].startswith("aportacion_id;fecha_utc;usuario_id")
    assert len(csv_lines) == 3
    assert csv_lines[1].startswith(f"{kept.contribution.id};")
    assert '"Ana; B"' in csv_lines[1]
    assert csv_lines[2].endswith(";si;10;2026-12-01T12:00:00+00:00;duplicada")


async def test_guild_settings_roles(services: ServiceSet) -> None:
    initial_settings = await services.guild_settings.get_settings(GUILD_ID)
    assert initial_settings.manager_role_id is None

    await services.guild_settings.set_manager_role(GUILD_ID, 111, MANAGER_ID)
    updated_settings = await services.guild_settings.set_contributor_role(GUILD_ID, 222, MANAGER_ID)

    assert updated_settings.manager_role_id == 111
    assert updated_settings.contributor_role_id == 222
    cleared_settings = await services.guild_settings.set_contributor_role(GUILD_ID, None, MANAGER_ID)
    assert cleared_settings.contributor_role_id is None
    assert cleared_settings.manager_role_id == 111
