"""Aplica las migraciones pendientes sin arrancar el bot, verificando que no se pierde ninguna fila.

Usa exactamente el mismo `MigrationRunner` que el bot (copia previa, transacción por migración y
comprobaciones de integridad) y, además, compara el número de filas de cada tabla antes y después.

Uso (con el bot PARADO):
    python scripts/apply_migrations.py

Códigos de salida: 0 correcto · 1 configuración · 2 fallo de migración o pérdida de filas detectada.
"""

import asyncio
import sys
from pathlib import Path

import aiosqlite

from guild_resources_bot.database.backup_service import BackupService
from guild_resources_bot.database.connection import Database
from guild_resources_bot.database.migration_runner import MigrationError, MigrationRunner, load_packaged_migrations
from guild_resources_bot.logging_setup import configure_logging
from guild_resources_bot.settings import Settings, SettingsError, load_settings

EXIT_OK: int = 0
EXIT_SETTINGS_ERROR: int = 1
EXIT_DATA_ERROR: int = 2


async def count_rows_per_table(connection: aiosqlite.Connection) -> dict[str, int]:
    """Cuenta las filas de cada tabla de usuario (excluye las internas de SQLite)."""
    table_names: list[str] = []
    async with connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ) as cursor:
        async for row in cursor:
            table_names.append(str(row["name"]))

    row_counts: dict[str, int] = {}
    for table_name in table_names:
        # El nombre viene de sqlite_master, no del usuario; se entrecomilla igualmente.
        async with connection.execute(f'SELECT COUNT(*) AS row_count FROM "{table_name}"') as cursor:
            count_row: aiosqlite.Row | None = await cursor.fetchone()
        row_counts[table_name] = int(count_row["row_count"]) if count_row is not None else 0
    return row_counts


def find_lost_rows(rows_before: dict[str, int], rows_after: dict[str, int]) -> list[str]:
    """Lista las tablas que han perdido filas o han desaparecido tras migrar."""
    problems: list[str] = []
    for table_name, count_before in rows_before.items():
        count_after: int | None = rows_after.get(table_name)
        if count_after is None:
            problems.append(f"la tabla {table_name} ha desaparecido")
        elif count_after < count_before:
            problems.append(f"{table_name}: {count_before} -> {count_after} filas")
    return problems


async def apply_migrations_with_verification(settings: Settings) -> int:
    """Aplica las migraciones y compara el recuento de filas antes y después."""
    database_path: Path = settings.database_path
    print(f"Base de datos: {database_path.resolve()}")
    database: Database = Database(database_path)
    await database.connect()
    try:
        connection: aiosqlite.Connection = database.get_raw_connection()
        rows_before: dict[str, int] = await count_rows_per_table(connection)
        print(f"Filas antes:   {rows_before}")

        backup_service: BackupService = BackupService(
            database_path, settings.backup_directory, settings.backup_retention_count
        )
        runner: MigrationRunner = MigrationRunner(database, backup_service, load_packaged_migrations())
        try:
            applied_versions: list[int] = await runner.apply_pending_migrations()
        except MigrationError as migration_error:
            print(f"ERROR · {migration_error}", file=sys.stderr)
            return EXIT_DATA_ERROR

        rows_after: dict[str, int] = await count_rows_per_table(connection)
        print(f"Filas después: {rows_after}")
        lost_rows: list[str] = find_lost_rows(rows_before, rows_after)
        if len(lost_rows) > 0:
            print(f"ERROR · Pérdida de filas detectada: {lost_rows}. Restaura la copia pre_v*.", file=sys.stderr)
            return EXIT_DATA_ERROR

        if len(applied_versions) == 0:
            print("OK · No había migraciones pendientes.")
        else:
            print(f"OK · Migraciones aplicadas: {applied_versions}. Ninguna tabla ha perdido filas.")
        return EXIT_OK
    finally:
        await database.close()


def main() -> int:
    """Punto de entrada del script."""
    try:
        settings: Settings = load_settings()
    except SettingsError as settings_error:
        print(f"Error de configuración: {settings_error}", file=sys.stderr)
        return EXIT_SETTINGS_ERROR
    configure_logging(settings.get_log_level_number())
    return asyncio.run(apply_migrations_with_verification(settings))


if __name__ == "__main__":
    sys.exit(main())
