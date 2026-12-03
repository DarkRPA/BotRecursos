"""Fixtures compartidas: base de datos temporal migrada, reloj controlable y servicios."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from guild_resources_bot.database.backup_service import BackupService
from guild_resources_bot.database.connection import Database
from guild_resources_bot.database.migration_runner import MigrationRunner, load_packaged_migrations
from guild_resources_bot.services.contribution_service import ContributionService
from guild_resources_bot.services.goal_service import GoalService
from guild_resources_bot.services.guild_settings_service import GuildSettingsService
from guild_resources_bot.services.report_service import ReportService
from guild_resources_bot.services.repository_bundle import RepositoryBundle

GUILD_ID: int = 1000
OTHER_GUILD_ID: int = 2000
MANAGER_ID: int = 10
ALICE_ID: int = 11
BOB_ID: int = 12
UNDO_WINDOW: timedelta = timedelta(minutes=15)


class FixedClock:
    """Reloj de pruebas que solo avanza cuando el test lo pide."""

    def __init__(self) -> None:
        self.current_moment: datetime = datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC)

    def now(self) -> datetime:
        return self.current_moment

    def advance(self, elapsed: timedelta) -> None:
        self.current_moment = self.current_moment + elapsed


@dataclass
class ServiceSet:
    """Servicios listos para usar sobre una base de datos temporal."""

    database: Database
    clock: FixedClock
    goals: GoalService
    contributions: ContributionService
    reports: ReportService
    guild_settings: GuildSettingsService


@pytest.fixture
def database_path(tmp_path: Path) -> Path:
    return tmp_path / "data" / "test.db"


@pytest.fixture
def backup_service(database_path: Path, tmp_path: Path) -> BackupService:
    return BackupService(database_path, tmp_path / "backups", periodic_retention_count=0)


@pytest.fixture
async def migrated_database(database_path: Path, backup_service: BackupService) -> AsyncIterator[Database]:
    database: Database = Database(database_path)
    await database.connect()
    await MigrationRunner(database, backup_service, load_packaged_migrations()).apply_pending_migrations()
    yield database
    await database.close()


@pytest.fixture
def services(migrated_database: Database) -> ServiceSet:
    clock: FixedClock = FixedClock()
    repositories: RepositoryBundle = RepositoryBundle()
    return ServiceSet(
        database=migrated_database,
        clock=clock,
        goals=GoalService(migrated_database, repositories, clock),
        contributions=ContributionService(migrated_database, repositories, clock, UNDO_WINDOW),
        reports=ReportService(migrated_database, repositories),
        guild_settings=GuildSettingsService(migrated_database, repositories, clock),
    )
