"""Aplicación ordenada, verificada y protegida por copia de seguridad de las migraciones SQL."""

import hashlib
import logging
import re
from dataclasses import dataclass
from importlib import resources
from importlib.resources.abc import Traversable

import aiosqlite

from guild_resources_bot.database.backup_service import BackupService
from guild_resources_bot.database.connection import Database
from guild_resources_bot.time_utils import format_timestamp, utc_now

LOGGER: logging.Logger = logging.getLogger(__name__)

MIGRATIONS_PACKAGE: str = "guild_resources_bot.database.migrations"
MIGRATION_FILE_PATTERN: re.Pattern[str] = re.compile(r"^(?P<version>\d{4})_(?P<name>[a-z0-9_]+)\.sql$")

CREATE_MIGRATIONS_TABLE_SQL: str = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version    INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    checksum   TEXT NOT NULL,
    applied_at TEXT NOT NULL
)
"""


class MigrationError(RuntimeError):
    """Fallo grave en las migraciones. El bot no debe arrancar si se produce."""


@dataclass(frozen=True, slots=True)
class MigrationScript:
    """Un script de migración cargado desde disco."""

    version: int
    name: str
    sql: str

    @property
    def checksum(self) -> str:
        """Huella SHA-256 del contenido; detecta si alguien modifica un script ya aplicado."""
        return hashlib.sha256(self.sql.encode("utf-8")).hexdigest()


def load_packaged_migrations() -> list[MigrationScript]:
    """Lee los scripts `NNNN_nombre.sql` incluidos en el paquete, ordenados por versión."""
    return load_migrations_from_directory(resources.files(MIGRATIONS_PACKAGE))


def load_migrations_from_directory(directory: Traversable) -> list[MigrationScript]:
    """Lee los scripts `NNNN_nombre.sql` de un directorio (del paquete o de disco), ordenados por versión.

    Raises:
        MigrationError: Si hay versiones duplicadas.
    """
    migration_scripts: list[MigrationScript] = []
    for migration_file in directory.iterdir():
        file_match: re.Match[str] | None = MIGRATION_FILE_PATTERN.match(migration_file.name)
        if file_match is None:
            continue
        migration_scripts.append(
            MigrationScript(
                version=int(file_match.group("version")),
                name=file_match.group("name"),
                sql=migration_file.read_text(encoding="utf-8"),
            )
        )
    return sort_and_validate_migrations(migration_scripts)


def get_migration_version(migration_script: MigrationScript) -> int:
    """Clave de ordenación de migraciones."""
    return migration_script.version


def sort_and_validate_migrations(migration_scripts: list[MigrationScript]) -> list[MigrationScript]:
    """Ordena por versión y rechaza versiones repetidas."""
    sorted_scripts: list[MigrationScript] = sorted(migration_scripts, key=get_migration_version)
    seen_versions: set[int] = set()
    for migration_script in sorted_scripts:
        if migration_script.version in seen_versions:
            raise MigrationError(f"Versión de migración duplicada: {migration_script.version:04d}")
        seen_versions.add(migration_script.version)
    return sorted_scripts


class MigrationRunner:
    """Aplica las migraciones pendientes siguiendo el plan de protección de datos.

    1. Verifica que los scripts ya aplicados no han cambiado (checksum).
    2. Si hay migraciones pendientes y la base de datos ya contiene datos, crea una copia de seguridad.
       Si la copia falla, no se migra.
    3. Aplica cada migración en su propia transacción (todo o nada).
    4. Comprueba la integridad y las claves foráneas al terminar.
    """

    def __init__(
        self, database: Database, backup_service: BackupService, migration_scripts: list[MigrationScript]
    ) -> None:
        self.database: Database = database
        self.backup_service: BackupService = backup_service
        self.migration_scripts: list[MigrationScript] = migration_scripts

    async def apply_pending_migrations(self) -> list[int]:
        """Lleva el esquema a la última versión.

        Returns:
            Las versiones aplicadas en esta ejecución (vacía si ya estaba al día).

        Raises:
            MigrationError: Si algo no cuadra. La base de datos queda como estaba antes de la migración fallida.
        """
        connection: aiosqlite.Connection = self.database.get_raw_connection()
        await connection.execute(CREATE_MIGRATIONS_TABLE_SQL)

        applied_checksums: dict[int, str] = await self.read_applied_checksums(connection)
        self.verify_applied_migrations(applied_checksums)

        pending_scripts: list[MigrationScript] = []
        for migration_script in self.migration_scripts:
            if migration_script.version not in applied_checksums:
                pending_scripts.append(migration_script)

        if len(pending_scripts) == 0:
            LOGGER.info("Esquema de base de datos al día (versión %s).", self.describe_latest(applied_checksums))
            return []

        if await self.database_contains_data(connection):
            backup_label: str = f"pre_v{pending_scripts[0].version:04d}"
            try:
                await self.backup_service.create_backup(backup_label)
            except Exception as backup_error:
                raise MigrationError(
                    f"No se pudo crear la copia previa a la migración; no se migra. Detalle: {backup_error}"
                ) from backup_error

        applied_versions: list[int] = []
        for migration_script in pending_scripts:
            await self.apply_single_migration(connection, migration_script)
            applied_versions.append(migration_script.version)

        await self.verify_database_integrity(connection)
        return applied_versions

    async def read_applied_checksums(self, connection: aiosqlite.Connection) -> dict[int, str]:
        """Lee de `schema_migrations` las versiones aplicadas y su checksum."""
        applied_checksums: dict[int, str] = {}
        async with connection.execute("SELECT version, checksum FROM schema_migrations") as cursor:
            async for row in cursor:
                applied_checksums[int(row["version"])] = str(row["checksum"])
        return applied_checksums

    def verify_applied_migrations(self, applied_checksums: dict[int, str]) -> None:
        """Comprueba que el código conoce todas las migraciones aplicadas y que no han sido modificadas."""
        known_scripts: dict[int, MigrationScript] = {}
        for migration_script in self.migration_scripts:
            known_scripts[migration_script.version] = migration_script

        for applied_version, applied_checksum in applied_checksums.items():
            known_script: MigrationScript | None = known_scripts.get(applied_version)
            if known_script is None:
                raise MigrationError(
                    f"La base de datos tiene la migración {applied_version:04d}, que este código no conoce. "
                    "¿Se está ejecutando una versión antigua del bot sobre una base de datos más nueva?"
                )
            if known_script.checksum != applied_checksum:
                raise MigrationError(
                    f"El script de la migración {applied_version:04d} ha sido modificado después de aplicarse. "
                    "Los scripts aplicados no se pueden cambiar: crea una migración nueva."
                )

    async def database_contains_data(self, connection: aiosqlite.Connection) -> bool:
        """Indica si existen tablas de negocio (y por tanto datos que proteger con una copia)."""
        query: str = (
            "SELECT COUNT(*) AS table_count FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' AND name != 'schema_migrations'"
        )
        async with connection.execute(query) as cursor:
            row: aiosqlite.Row | None = await cursor.fetchone()
        return row is not None and int(row["table_count"]) > 0

    async def apply_single_migration(self, connection: aiosqlite.Connection, migration_script: MigrationScript) -> None:
        """Aplica un script y lo registra en la misma transacción: o se aplica todo o nada."""
        applied_at: str = format_timestamp(utc_now())
        # Los valores interpolados vienen del nombre de fichero validado por regex y de un hash hexadecimal.
        full_script: str = (
            "BEGIN IMMEDIATE;\n"
            f"{migration_script.sql}\n;\n"
            "INSERT INTO schema_migrations (version, name, checksum, applied_at) VALUES "
            f"({migration_script.version}, '{migration_script.name}', "
            f"'{migration_script.checksum}', '{applied_at}');\n"
            "COMMIT;"
        )
        try:
            await connection.executescript(full_script)
        except Exception as migration_error:
            if connection.in_transaction:
                await connection.execute("ROLLBACK")
            raise MigrationError(
                f"Falló la migración {migration_script.version:04d}_{migration_script.name}; "
                f"no se ha aplicado ningún cambio de esta migración. Detalle: {migration_error}"
            ) from migration_error
        LOGGER.info("Migración aplicada: %04d_%s", migration_script.version, migration_script.name)

    async def verify_database_integrity(self, connection: aiosqlite.Connection) -> None:
        """Ejecuta `integrity_check` y `foreign_key_check` tras migrar."""
        async with connection.execute("PRAGMA integrity_check") as cursor:
            integrity_row: aiosqlite.Row | None = await cursor.fetchone()
        if integrity_row is None or str(integrity_row[0]) != "ok":
            raise MigrationError(
                "La base de datos no supera integrity_check tras migrar. Restaura la copia previa (pre_v*)."
            )
        async with connection.execute("PRAGMA foreign_key_check") as cursor:
            foreign_key_violations: list[aiosqlite.Row] = list(await cursor.fetchall())
        if len(foreign_key_violations) > 0:
            raise MigrationError(
                f"Hay {len(foreign_key_violations)} violaciones de clave foránea tras migrar. "
                "Restaura la copia previa (pre_v*)."
            )

    def describe_latest(self, applied_checksums: dict[int, str]) -> str:
        """Texto con la última versión aplicada, para los logs."""
        if len(applied_checksums) == 0:
            return "ninguna"
        return f"{max(applied_checksums):04d}"
