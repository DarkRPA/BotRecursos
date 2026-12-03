"""Pruebas de la capa de Discord que no requieren conexión: formato, embeds, permisos y componentes."""

import re
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import discord
from discord import app_commands

from guild_resources_bot.bot import COG_MODULES, GuildResourcesBot
from guild_resources_bot.database.backup_service import BackupService
from guild_resources_bot.database.migration_runner import MigrationRunner, load_packaged_migrations
from guild_resources_bot.discord_ui.embeds import build_goal_panel_embed, build_participation_embed
from guild_resources_bot.discord_ui.formatting import (
    COLOR_STYLES,
    EMPTY_SQUARE,
    build_progress_bar,
    format_percentage,
    format_quantity,
    join_lines_within_limit,
    truncate_text,
)
from guild_resources_bot.discord_ui.interaction_helpers import member_can_contribute, member_is_manager
from guild_resources_bot.discord_ui.panel_components import (
    ContributeButton,
    ContributionModal,
    ManageButton,
    ParticipationButton,
    build_goal_panel_view,
)
from guild_resources_bot.domain.models import (
    ContributorSummary,
    Goal,
    GoalMaterial,
    GoalProgress,
    GoalStatus,
    GuildSettings,
    MaterialProgress,
    ProgressBarColor,
)
from guild_resources_bot.settings import Settings

COMMAND_NAME_PATTERN: re.Pattern[str] = re.compile(r"^[-_\w]{1,32}$")
DESCRIPTION_LIMIT: int = 100


def build_goal(status: GoalStatus = GoalStatus.OPEN, name: str = "Sede nivel 3") -> Goal:
    return Goal(
        id=7,
        guild_id=1,
        name=name,
        description="Mejora de la sede",
        status=status,
        panel_channel_id=None,
        panel_message_id=None,
        created_by_user_id=1,
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
        closed_by_user_id=None,
        closed_at=None,
    )


def build_progress(status: GoalStatus = GoalStatus.OPEN) -> GoalProgress:
    wood: GoalMaterial = GoalMaterial(id=1, goal_id=7, material_name="Madera", required_quantity=1000, is_removed=False)
    stone: GoalMaterial = GoalMaterial(id=2, goal_id=7, material_name="Piedra", required_quantity=200, is_removed=False)
    return GoalProgress(
        goal=build_goal(status),
        materials=[
            MaterialProgress(material=wood, contributed_quantity=250),
            MaterialProgress(material=stone, contributed_quantity=230),
        ],
    )


class FakeRole:
    def __init__(self, role_id: int) -> None:
        self.id: int = role_id


class FakePermissions:
    def __init__(self, manage_guild: bool) -> None:
        self.manage_guild: bool = manage_guild


class FakeMember:
    def __init__(self, role_ids: list[int], manage_guild: bool = False) -> None:
        self.roles: list[FakeRole] = [FakeRole(role_id) for role_id in role_ids]
        self.guild_permissions: FakePermissions = FakePermissions(manage_guild)


def as_member(fake_member: FakeMember) -> discord.Member:
    return cast(discord.Member, fake_member)


# --- Formato -------------------------------------------------------------------------------------


def test_quantity_uses_spanish_thousands_separator() -> None:
    assert format_quantity(1234567) == "1.234.567"
    assert format_quantity(5) == "5"


def test_progress_bar_and_percentage_bounds() -> None:
    assert build_progress_bar(0.0, ProgressBarColor.GREEN, width=4) == "⬛⬛⬛⬛"
    assert build_progress_bar(0.5, ProgressBarColor.BLUE, width=4) == "🟦🟦⬛⬛"
    assert build_progress_bar(1.7, ProgressBarColor.RED, width=4) == "🟥🟥🟥🟥"
    assert format_percentage(0.999) == "99%"


def test_every_color_has_a_distinct_style() -> None:
    filled_squares: set[str] = {COLOR_STYLES[color].filled_square for color in ProgressBarColor}
    assert len(filled_squares) == len(ProgressBarColor)
    assert EMPTY_SQUARE not in filled_squares


def with_material_color(material_progress: MaterialProgress, color: ProgressBarColor) -> MaterialProgress:
    recolored_material: GoalMaterial = replace(material_progress.material, progress_bar_color=color)
    return replace(material_progress, material=recolored_material)


def test_panel_uses_each_material_color_and_goal_color_for_total() -> None:
    progress: GoalProgress = build_progress()
    colored_materials: list[MaterialProgress] = [
        with_material_color(progress.materials[0], ProgressBarColor.BLUE),
        with_material_color(progress.materials[1], ProgressBarColor.ORANGE),
    ]
    purple_progress: GoalProgress = GoalProgress(
        goal=replace(build_goal(), progress_bar_color=ProgressBarColor.PURPLE), materials=colored_materials
    )
    embed: discord.Embed = build_goal_panel_embed(purple_progress)

    assert embed.description is not None and "🟪" in embed.description
    assert "🟦" in str(embed.fields[0].value) and "🟪" not in str(embed.fields[0].value)
    assert "🟧" in str(embed.fields[1].value)
    assert embed.colour is not None and embed.colour.value == COLOR_STYLES[ProgressBarColor.PURPLE].embed_colour_value


def test_truncate_and_join_respect_limits() -> None:
    assert truncate_text("abcdef", 4) == "abc…"
    assert truncate_text("abc", 4) == "abc"
    joined: str = join_lines_within_limit(["x" * 30] * 10, 100, "+{hidden_count}")
    assert len(joined) <= 100
    assert joined.endswith("+8") or joined.endswith("+9") or joined.endswith("+7")


# --- Embeds --------------------------------------------------------------------------------------


def test_goal_panel_embed_shows_every_material() -> None:
    embed: discord.Embed = build_goal_panel_embed(build_progress())

    assert embed.title == "🏗️ Sede nivel 3"
    assert embed.description is not None and "Aportar" in embed.description
    field_names: list[str] = [str(field.name) for field in embed.fields]
    assert field_names == ["⬜ Madera", "✅ Piedra"]
    assert "250 / 1.000" in str(embed.fields[0].value)
    assert "Faltan 750" in str(embed.fields[0].value)
    assert "30 de excedente" in str(embed.fields[1].value)
    assert embed.footer.text == "Objetivo #7 · Abierto"


def test_closed_goal_panel_says_no_more_contributions() -> None:
    embed: discord.Embed = build_goal_panel_embed(build_progress(GoalStatus.CANCELLED))
    assert embed.description is not None and "Ya no admite aportaciones" in embed.description


def test_participation_embed_stays_within_discord_limits() -> None:
    summaries: list[ContributorSummary] = []
    for user_number in range(400):
        summaries.append(
            ContributorSummary(
                user_id=100000000000000000 + user_number,
                display_name=f"Miembro {user_number}",
                total_quantity=1000 - user_number,
                contribution_count=3,
                quantity_by_material={"Madera": 500, "Piedra": 500 - user_number},
            )
        )
    embed: discord.Embed = build_participation_embed("Participación", summaries, include_breakdown=True)

    assert embed.description is not None
    assert len(embed.description) <= 4096
    assert "/informe exportar" in embed.description
    assert embed.description.startswith("🥇")


def test_empty_participation_embed() -> None:
    embed: discord.Embed = build_participation_embed("Participación", [], include_breakdown=False)
    assert embed.description == "Todavía no hay aportaciones registradas."


# --- Permisos ------------------------------------------------------------------------------------


def test_manager_permissions() -> None:
    settings: GuildSettings = GuildSettings(guild_id=1, manager_role_id=50, contributor_role_id=None)
    assert member_is_manager(as_member(FakeMember([], manage_guild=True)), settings)
    assert member_is_manager(as_member(FakeMember([50])), settings)
    assert not member_is_manager(as_member(FakeMember([60])), settings)

    no_role_settings: GuildSettings = GuildSettings(guild_id=1, manager_role_id=None, contributor_role_id=None)
    assert not member_is_manager(as_member(FakeMember([50])), no_role_settings)


def test_contributor_permissions() -> None:
    open_settings: GuildSettings = GuildSettings(guild_id=1, manager_role_id=50, contributor_role_id=None)
    assert member_can_contribute(as_member(FakeMember([])), open_settings)

    restricted_settings: GuildSettings = GuildSettings(guild_id=1, manager_role_id=50, contributor_role_id=70)
    assert member_can_contribute(as_member(FakeMember([70])), restricted_settings)
    assert member_can_contribute(as_member(FakeMember([50])), restricted_settings)
    assert not member_can_contribute(as_member(FakeMember([60])), restricted_settings)


# --- Componentes ---------------------------------------------------------------------------------


async def test_panel_buttons_survive_restart_through_custom_id() -> None:
    panel_view: discord.ui.View = build_goal_panel_view(goal_id=42, goal_is_open=True)
    custom_ids: list[str] = []
    for child in panel_view.children:
        assert isinstance(child, ContributeButton | ParticipationButton | ManageButton)
        custom_ids.append(child.custom_id)

    assert custom_ids == ["goal:42:contribute", "goal:42:participation", "goal:42:manage"]
    manage_match = ManageButton.__discord_ui_compiled_template__.fullmatch(custom_ids[2])
    assert manage_match is not None and manage_match["goal_id"] == "42"
    contribute_match = ContributeButton.__discord_ui_compiled_template__.fullmatch(custom_ids[0])
    participation_match = ParticipationButton.__discord_ui_compiled_template__.fullmatch(custom_ids[1])
    assert contribute_match is not None and contribute_match["goal_id"] == "42"
    assert participation_match is not None and participation_match["goal_id"] == "42"


async def test_closed_goal_disables_contribute_button() -> None:
    panel_view: discord.ui.View = build_goal_panel_view(goal_id=42, goal_is_open=False)
    contribute_button = panel_view.children[0]
    assert isinstance(contribute_button, ContributeButton)
    assert contribute_button.item.disabled


async def test_contribution_modal_lists_materials_and_fits_limits() -> None:
    long_name_progress: GoalProgress = GoalProgress(
        goal=build_goal(name="Un nombre de objetivo larguísimo que supera el límite de Discord"),
        materials=build_progress().materials,
    )
    modal: ContributionModal = ContributionModal(long_name_progress)

    assert len(modal.title) <= 45
    option_values: list[str] = [option.value for option in modal.material_select.options]
    assert option_values == ["1", "2"]
    assert modal.material_select.options[1].description is not None
    assert "Completo" in modal.material_select.options[1].description
    serialized_components: list[dict[str, object]] = modal.to_components()
    assert len(serialized_components) == 2


# --- Registro de comandos ------------------------------------------------------------------------


def collect_commands(
    command_list: list[app_commands.Command[object, ..., object] | app_commands.Group],
) -> list[app_commands.Command[object, ..., object] | app_commands.Group]:
    collected: list[app_commands.Command[object, ..., object] | app_commands.Group] = []
    for command in command_list:
        collected.append(command)
        if isinstance(command, app_commands.Group):
            collected.extend(collect_commands(list(command.commands)))
    return collected


async def test_all_cogs_load_and_commands_are_valid(tmp_path: Path) -> None:
    settings: Settings = Settings(
        discord_token="token-de-prueba",
        dev_guild_id=None,
        database_path=tmp_path / "bot.db",
        backup_directory=tmp_path / "backups",
        log_level="INFO",
    )
    bot: GuildResourcesBot = GuildResourcesBot(settings)
    await bot.database.connect()
    try:
        backup_service: BackupService = BackupService(settings.database_path, settings.backup_directory, 0)
        await MigrationRunner(bot.database, backup_service, load_packaged_migrations()).apply_pending_migrations()
        bot.app_context = bot.build_app_context(backup_service)
        for cog_module in COG_MODULES:
            await bot.load_extension(cog_module)

        top_level_names: set[str] = {command.name for command in bot.tree.get_commands()}
        assert top_level_names == {"ping", "config", "objetivo", "aportar", "aportacion", "informe", "backup"}

        all_commands = collect_commands(list(bot.tree.get_commands()))  # type: ignore[arg-type]
        for command in all_commands:
            assert COMMAND_NAME_PATTERN.match(command.name), command.name
            assert len(command.description) <= DESCRIPTION_LIMIT, command.name
            if isinstance(command, app_commands.Command):
                for parameter in command.parameters:
                    assert COMMAND_NAME_PATTERN.match(parameter.name), parameter.name
                    assert len(parameter.description) <= DESCRIPTION_LIMIT, parameter.name
                # Construye el payload exacto que se enviaría a Discord.
                command.to_dict(bot.tree)
    finally:
        for cog_name in list(bot.cogs):
            await bot.remove_cog(cog_name)
        await bot.database.close()
