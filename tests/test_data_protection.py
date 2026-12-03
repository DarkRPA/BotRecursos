"""Pruebas de las protecciones del esquema y de las copias de seguridad."""

import sqlite3
from pathlib import Path

import pytest

from guild_resources_bot.database.backup_service import BackupError, BackupService
from guild_resources_bot.database.connection import Database
from tests.conftest import ALICE_ID, GUILD_ID, MANAGER_ID, ServiceSet


async def create_one_contribution(services: ServiceSet) -> int:
    goal_id: int = (await services.goals.create_goal(GUILD_ID, "Sede", None, MANAGER_ID)).id
    material_id: int = (await services.goals.add_material(GUILD_ID, goal_id, "Madera", 100, MANAGER_ID)).id
    result = await services.contributions.contribute(GUILD_ID, goal_id, material_id, ALICE_ID, "Alice", 10)
    return result.contribution.id


@pytest.mark.parametrize(
    "forbidden_statement",
    [
        "DELETE FROM contributions",
        "DELETE FROM goals",
        "DELETE FROM goal_materials",
        "DELETE FROM audit_log",
        "UPDATE contributions SET quantity = 999",
        "UPDATE contributions SET user_id = 1",
        "UPDATE audit_log SET action = 'x'",
    ],
)
async def test_destructive_statements_are_blocked(services: ServiceSet, forbidden_statement: str) -> None:
    await create_one_contribution(services)
    with pytest.raises(sqlite3.IntegrityError):
        async with services.database.transaction() as connection:
            await connection.execute(forbidden_statement)


async def test_voided_contribution_cannot_be_reactivated(services: ServiceSet) -> None:
    contribution_id: int = await create_one_contribution(services)
    await services.contributions.void_contribution(GUILD_ID, contribution_id, MANAGER_ID, "error")

    with pytest.raises(sqlite3.IntegrityError):
        async with services.database.transaction() as connection:
            await connection.execute("UPDATE contributions SET is_voided = 0 WHERE id = ?", (contribution_id,))


async def test_failed_transaction_rolls_back_everything(services: ServiceSet) -> None:
    with pytest.raises(RuntimeError):
        async with services.database.transaction() as connection:
            await connection.execute(
                "INSERT INTO goals (guild_id, name, created_by_user_id, created_at) VALUES (1, 'x', 1, '2026')"
            )
            raise RuntimeError("fallo simulado a mitad de transacción")

    assert await services.goals.list_goals(1, only_open=False) == []


async def test_backup_contains_current_data(services: ServiceSet, tmp_path: Path) -> None:
    await create_one_contribution(services)
    backup_service: BackupService = BackupService(services.database.database_path, tmp_path / "copias", 0)

    backup_path: Path = await backup_service.create_backup("manual")

    connection: sqlite3.Connection = sqlite3.connect(backup_path)
    contribution_rows: list[tuple[int]] = connection.execute("SELECT quantity FROM contributions").fetchall()
    connection.close()
    assert contribution_rows == [(10,)]


async def test_backups_never_overwrite_each_other(migrated_database: Database, tmp_path: Path) -> None:
    backup_service: BackupService = BackupService(migrated_database.database_path, tmp_path / "copias", 0)
    first_backup: Path = await backup_service.create_backup("manual")
    second_backup: Path = await backup_service.create_backup("manual")
    assert first_backup != second_backup
    assert first_backup.exists() and second_backup.exists()


async def test_periodic_retention_only_removes_old_daily_backups(migrated_database: Database, tmp_path: Path) -> None:
    backup_service: BackupService = BackupService(migrated_database.database_path, tmp_path / "copias", 2)
    manual_backup: Path = await backup_service.create_backup("manual")
    for _ in range(4):
        await backup_service.create_periodic_backup()

    assert len(backup_service.list_periodic_backups()) == 2
    assert manual_backup.exists()


async def test_retention_zero_keeps_every_backup(migrated_database: Database, tmp_path: Path) -> None:
    backup_service: BackupService = BackupService(migrated_database.database_path, tmp_path / "copias", 0)
    for _ in range(3):
        await backup_service.create_periodic_backup()
    assert len(backup_service.list_periodic_backups()) == 3


async def test_invalid_backup_label_is_rejected(migrated_database: Database, tmp_path: Path) -> None:
    backup_service: BackupService = BackupService(migrated_database.database_path, tmp_path / "copias", 0)
    with pytest.raises(BackupError):
        await backup_service.create_backup("../fuera")
