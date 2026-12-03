"""Pruebas del plan de migración: orden, checksums, copia previa y atomicidad."""

import sqlite3
from pathlib import Path

import pytest

from guild_resources_bot.database.backup_service import BackupService
from guild_resources_bot.database.connection import Database
from guild_resources_bot.database.migration_runner import (
    MigrationError,
    MigrationRunner,
    MigrationScript,
    load_migrations_from_directory,
    load_packaged_migrations,
)
from guild_resources_bot.domain.models import AUTOMATIC_MATERIAL_COLOR_SEQUENCE

TABLE_A_MIGRATION: str = "CREATE TABLE item (id INTEGER PRIMARY KEY, name TEXT NOT NULL);"
ADD_COLUMN_MIGRATION: str = "ALTER TABLE item ADD COLUMN amount INTEGER NOT NULL DEFAULT 0;"


def write_migration(directory: Path, file_name: str, sql: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / file_name).write_text(sql, encoding="utf-8")


def list_table_names(database_path: Path) -> set[str]:
    connection: sqlite3.Connection = sqlite3.connect(database_path)
    try:
        rows: list[tuple[str]] = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    finally:
        connection.close()
    return {row[0] for row in rows}


async def run_migrations(
    database_path: Path, backup_service: BackupService, scripts: list[MigrationScript]
) -> list[int]:
    database: Database = Database(database_path)
    await database.connect()
    try:
        return await MigrationRunner(database, backup_service, scripts).apply_pending_migrations()
    finally:
        await database.close()


def test_packaged_migrations_are_loaded_in_order() -> None:
    scripts: list[MigrationScript] = load_packaged_migrations()
    assert [(script.version, script.name) for script in scripts] == [
        (1, "esquema_inicial"),
        (2, "color_barra_progreso"),
        (3, "color_por_material"),
    ]


async def test_fresh_database_gets_full_schema(database_path: Path, backup_service: BackupService) -> None:
    applied_versions: list[int] = await run_migrations(database_path, backup_service, load_packaged_migrations())

    assert applied_versions == [1, 2, 3]
    assert {"goals", "goal_materials", "contributions", "audit_log", "guild_settings"} <= list_table_names(
        database_path
    )
    # Base de datos nueva y vacía: no hace falta copia previa.
    assert not backup_service.backup_directory.exists()


async def test_second_run_applies_nothing(database_path: Path, backup_service: BackupService) -> None:
    await run_migrations(database_path, backup_service, load_packaged_migrations())
    assert await run_migrations(database_path, backup_service, load_packaged_migrations()) == []


async def test_backup_is_created_before_migrating_existing_data(
    database_path: Path, backup_service: BackupService, tmp_path: Path
) -> None:
    migrations_directory: Path = tmp_path / "migrations"
    write_migration(migrations_directory, "0001_tabla.sql", TABLE_A_MIGRATION)
    await run_migrations(database_path, backup_service, load_migrations_from_directory(migrations_directory))

    connection: sqlite3.Connection = sqlite3.connect(database_path)
    connection.execute("INSERT INTO item (name) VALUES ('dato valioso')")
    connection.commit()
    connection.close()

    write_migration(migrations_directory, "0002_columna.sql", ADD_COLUMN_MIGRATION)
    applied_versions: list[int] = await run_migrations(
        database_path, backup_service, load_migrations_from_directory(migrations_directory)
    )

    assert applied_versions == [2]
    backup_files: list[Path] = list(backup_service.backup_directory.glob("*_pre_v0002.db"))
    assert len(backup_files) == 1
    backup_connection: sqlite3.Connection = sqlite3.connect(backup_files[0])
    assert backup_connection.execute("SELECT name FROM item").fetchall() == [("dato valioso",)]
    backup_connection.close()


async def test_failed_migration_leaves_database_untouched(
    database_path: Path, backup_service: BackupService, tmp_path: Path
) -> None:
    migrations_directory: Path = tmp_path / "migrations"
    write_migration(migrations_directory, "0001_tabla.sql", TABLE_A_MIGRATION)
    await run_migrations(database_path, backup_service, load_migrations_from_directory(migrations_directory))

    # La primera sentencia es válida, la segunda falla: no debe quedar nada de la migración.
    write_migration(
        migrations_directory, "0002_rota.sql", "CREATE TABLE nueva (id INTEGER);\nSELECT * FROM tabla_inexistente;"
    )
    with pytest.raises(MigrationError, match="0002"):
        await run_migrations(database_path, backup_service, load_migrations_from_directory(migrations_directory))

    assert "nueva" not in list_table_names(database_path)
    connection: sqlite3.Connection = sqlite3.connect(database_path)
    applied_versions: list[tuple[int]] = connection.execute("SELECT version FROM schema_migrations").fetchall()
    connection.close()
    assert applied_versions == [(1,)]


async def test_modified_applied_migration_is_rejected(
    database_path: Path, backup_service: BackupService, tmp_path: Path
) -> None:
    migrations_directory: Path = tmp_path / "migrations"
    write_migration(migrations_directory, "0001_tabla.sql", TABLE_A_MIGRATION)
    await run_migrations(database_path, backup_service, load_migrations_from_directory(migrations_directory))

    write_migration(migrations_directory, "0001_tabla.sql", TABLE_A_MIGRATION + "\n-- cambio")
    with pytest.raises(MigrationError, match="modificado"):
        await run_migrations(database_path, backup_service, load_migrations_from_directory(migrations_directory))


async def test_database_newer_than_code_is_rejected(
    database_path: Path, backup_service: BackupService, tmp_path: Path
) -> None:
    migrations_directory: Path = tmp_path / "migrations"
    write_migration(migrations_directory, "0001_tabla.sql", TABLE_A_MIGRATION)
    write_migration(migrations_directory, "0002_columna.sql", ADD_COLUMN_MIGRATION)
    await run_migrations(database_path, backup_service, load_migrations_from_directory(migrations_directory))

    only_first_migration: list[MigrationScript] = load_migrations_from_directory(migrations_directory)[:1]
    with pytest.raises(MigrationError, match="no conoce"):
        await run_migrations(database_path, backup_service, only_first_migration)


async def test_upgrade_from_v1_keeps_existing_data_and_defaults_to_green(
    database_path: Path, backup_service: BackupService
) -> None:
    """Simula la base de datos real de un servidor que ya usa la versión 1 y la actualiza a la 2."""
    packaged_scripts: list[MigrationScript] = load_packaged_migrations()
    await run_migrations(database_path, backup_service, packaged_scripts[:1])

    connection: sqlite3.Connection = sqlite3.connect(database_path)
    connection.execute(
        "INSERT INTO goals (guild_id, name, created_by_user_id, created_at) VALUES (1, 'Sede', 9, '2026-12-01')"
    )
    connection.execute(
        "INSERT INTO goal_materials (goal_id, material_name, required_quantity, created_at, updated_at) "
        "VALUES (1, 'Madera', 100, '2026-12-01', '2026-12-01')"
    )
    connection.execute(
        "INSERT INTO contributions (goal_material_id, user_id, user_display_name, quantity, created_at) "
        "VALUES (1, 5, 'Alice', 40, '2026-12-01')"
    )
    connection.commit()
    connection.close()

    applied_versions: list[int] = await run_migrations(database_path, backup_service, packaged_scripts)

    assert applied_versions == [2, 3]
    assert len(list(backup_service.backup_directory.glob("*_pre_v0002.db"))) == 1
    connection = sqlite3.connect(database_path)
    goal_row: tuple[str, str] = connection.execute("SELECT name, progress_bar_color FROM goals").fetchone()
    contribution_row: tuple[int] = connection.execute("SELECT quantity FROM contributions").fetchone()
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("UPDATE goals SET progress_bar_color = 'PINK'")
    connection.close()
    assert goal_row == ("Sede", "GREEN")
    assert contribution_row == (40,)


async def test_upgrade_from_v2_assigns_distinct_colors_per_goal_without_touching_other_data(
    database_path: Path, backup_service: BackupService
) -> None:
    """Simula la base de datos de desarrollo actual (v2) y la lleva a v3."""
    packaged_scripts: list[MigrationScript] = load_packaged_migrations()
    await run_migrations(database_path, backup_service, packaged_scripts[:2])

    connection: sqlite3.Connection = sqlite3.connect(database_path)
    connection.execute("INSERT INTO goals (guild_id, name, created_by_user_id, created_at) VALUES (1, 'A', 9, 'x')")
    connection.execute("INSERT INTO goals (guild_id, name, created_by_user_id, created_at) VALUES (1, 'B', 9, 'x')")
    material_rows: list[tuple[int, str]] = [(1, "Madera"), (2, "Hierro"), (1, "Piedra"), (1, "Tela"), (2, "Oro")]
    for goal_id, material_name in material_rows:
        connection.execute(
            "INSERT INTO goal_materials (goal_id, material_name, required_quantity, created_at, updated_at) "
            "VALUES (?, ?, 100, 'x', 'x')",
            (goal_id, material_name),
        )
    connection.execute(
        "INSERT INTO contributions (goal_material_id, user_id, user_display_name, quantity, created_at) "
        "VALUES (1, 5, 'Alice', 40, 'x')"
    )
    connection.commit()
    snapshot_query: str = "SELECT id, goal_id, material_name, required_quantity, is_removed FROM goal_materials"
    materials_before: list[tuple[object, ...]] = connection.execute(snapshot_query).fetchall()
    connection.close()

    applied_versions: list[int] = await run_migrations(database_path, backup_service, packaged_scripts)

    assert applied_versions == [3]
    assert len(list(backup_service.backup_directory.glob("*_pre_v0003.db"))) == 1
    connection = sqlite3.connect(database_path)
    colors_by_material: list[tuple[str, str]] = connection.execute(
        "SELECT material_name, progress_bar_color FROM goal_materials ORDER BY id"
    ).fetchall()
    materials_after: list[tuple[object, ...]] = connection.execute(snapshot_query).fetchall()
    contribution_row: tuple[int] = connection.execute("SELECT quantity FROM contributions").fetchone()
    connection.close()

    # Cada objetivo reparte la secuencia desde el principio, según el orden de creación de sus materiales.
    assert colors_by_material == [
        ("Madera", "GREEN"),
        ("Hierro", "GREEN"),
        ("Piedra", "BLUE"),
        ("Tela", "ORANGE"),
        ("Oro", "BLUE"),
    ]
    assert materials_after == materials_before
    assert contribution_row == (40,)


async def test_migration_color_sequence_matches_code_sequence(
    database_path: Path, backup_service: BackupService
) -> None:
    """El CASE de la migración 0003 debe repartir los colores en el mismo orden que el código."""
    packaged_scripts: list[MigrationScript] = load_packaged_migrations()
    await run_migrations(database_path, backup_service, packaged_scripts[:2])
    connection: sqlite3.Connection = sqlite3.connect(database_path)
    connection.execute("INSERT INTO goals (guild_id, name, created_by_user_id, created_at) VALUES (1, 'A', 9, 'x')")
    for material_number in range(10):
        connection.execute(
            "INSERT INTO goal_materials (goal_id, material_name, required_quantity, created_at, updated_at) "
            "VALUES (1, ?, 1, 'x', 'x')",
            (f"M{material_number}",),
        )
    connection.commit()
    connection.close()

    await run_migrations(database_path, backup_service, packaged_scripts)

    connection = sqlite3.connect(database_path)
    assigned_colors: list[str] = [
        row[0] for row in connection.execute("SELECT progress_bar_color FROM goal_materials ORDER BY id").fetchall()
    ]
    connection.close()
    expected_colors: list[str] = []
    for material_number in range(10):
        sequence_position: int = material_number % len(AUTOMATIC_MATERIAL_COLOR_SEQUENCE)
        expected_colors.append(AUTOMATIC_MATERIAL_COLOR_SEQUENCE[sequence_position].value)
    assert assigned_colors == expected_colors
