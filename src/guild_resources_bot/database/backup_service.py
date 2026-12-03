"""Copias de seguridad en caliente de la base de datos SQLite."""

import asyncio
import logging
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

LOGGER: logging.Logger = logging.getLogger(__name__)

BACKUP_FILE_PREFIX: str = "guild_resources"
PERIODIC_BACKUP_LABEL: str = "diaria"
VALID_LABEL_PATTERN: re.Pattern[str] = re.compile(r"^[a-z0-9_]+$")


class BackupError(RuntimeError):
    """No se pudo crear o verificar una copia de seguridad."""


class BackupService:
    """Crea copias consistentes del fichero SQLite usando la API de backup de SQLite.

    La API de backup es segura aunque la base de datos esté en uso (no copia ficheros a medio escribir).
    """

    def __init__(self, database_path: Path, backup_directory: Path, periodic_retention_count: int) -> None:
        """
        Args:
            database_path: Fichero SQLite de origen.
            backup_directory: Directorio de destino de las copias.
            periodic_retention_count: Número de copias diarias a conservar. 0 = conservar todas.
                Las copias previas a migraciones o manuales nunca se eliminan.
        """
        self.database_path: Path = database_path
        self.backup_directory: Path = backup_directory
        self.periodic_retention_count: int = periodic_retention_count

    async def create_backup(self, label: str) -> Path:
        """Crea y verifica una copia de seguridad.

        Args:
            label: Etiqueta que identifica el motivo de la copia (ej. `pre_v0002`, `manual`).

        Returns:
            Ruta del fichero de copia creado.

        Raises:
            BackupError: Si la copia falla o no supera la verificación de integridad.
        """
        return await asyncio.to_thread(self.create_backup_blocking, label)

    async def create_periodic_backup(self) -> Path:
        """Crea la copia diaria y aplica la política de retención de copias diarias."""
        backup_path: Path = await self.create_backup(PERIODIC_BACKUP_LABEL)
        await asyncio.to_thread(self.prune_periodic_backups_blocking)
        return backup_path

    def create_backup_blocking(self, label: str) -> Path:
        """Versión síncrona de {@link create_backup}; se ejecuta en un hilo aparte."""
        if VALID_LABEL_PATTERN.match(label) is None:
            raise BackupError(f"Etiqueta de copia inválida: '{label}'.")
        if not self.database_path.exists():
            raise BackupError(f"No existe la base de datos a copiar: {self.database_path}")

        self.backup_directory.mkdir(parents=True, exist_ok=True)
        backup_path: Path = self.build_unique_backup_path(label)

        source_connection: sqlite3.Connection = sqlite3.connect(self.database_path)
        backup_connection: sqlite3.Connection = sqlite3.connect(backup_path)
        try:
            source_connection.backup(backup_connection)
            integrity_result: tuple[str] = backup_connection.execute("PRAGMA integrity_check").fetchone()
        except sqlite3.Error as sqlite_error:
            raise BackupError(f"Error al copiar la base de datos: {sqlite_error}") from sqlite_error
        finally:
            backup_connection.close()
            source_connection.close()

        if integrity_result[0] != "ok":
            raise BackupError(f"La copia {backup_path} no supera la verificación de integridad.")

        LOGGER.info("Copia de seguridad creada: %s", backup_path)
        return backup_path

    def build_unique_backup_path(self, label: str) -> Path:
        """Genera un nombre de fichero con fecha que nunca sobrescribe una copia existente."""
        timestamp: str = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        base_name: str = f"{BACKUP_FILE_PREFIX}_{timestamp}_{label}"
        candidate_path: Path = self.backup_directory / f"{base_name}.db"
        duplicate_counter: int = 1
        while candidate_path.exists():
            candidate_path = self.backup_directory / f"{base_name}_{duplicate_counter}.db"
            duplicate_counter += 1
        return candidate_path

    def list_periodic_backups(self) -> list[Path]:
        """Devuelve las copias diarias ordenadas de la más antigua a la más reciente."""
        if not self.backup_directory.exists():
            return []
        pattern: str = f"{BACKUP_FILE_PREFIX}_*_{PERIODIC_BACKUP_LABEL}*.db"
        return sorted(self.backup_directory.glob(pattern))

    def prune_periodic_backups_blocking(self) -> None:
        """Elimina las copias diarias más antiguas que excedan la retención configurada.

        Solo afecta a copias diarias; nunca a las previas a migraciones ni a las manuales.
        """
        if self.periodic_retention_count <= 0:
            return
        periodic_backups: list[Path] = self.list_periodic_backups()
        excess_count: int = len(periodic_backups) - self.periodic_retention_count
        for index in range(excess_count):
            expired_backup: Path = periodic_backups[index]
            expired_backup.unlink()
            LOGGER.info("Copia diaria antigua eliminada por retención: %s", expired_backup)
