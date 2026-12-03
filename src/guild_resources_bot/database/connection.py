"""Conexión única a SQLite con transacciones explícitas y serializadas."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite

LOGGER: logging.Logger = logging.getLogger(__name__)

BUSY_TIMEOUT_MILLISECONDS: int = 5000


class DatabaseNotConnectedError(RuntimeError):
    """Se intenta usar la base de datos antes de llamar a `connect()`."""


class Database:
    """Envoltorio de la conexión SQLite de la aplicación.

    Todas las operaciones pasan por un candado: así dos corrutinas nunca mezclan sentencias dentro
    de la misma transacción. El volumen de un gremio hace que este serializado no suponga un coste.
    """

    def __init__(self, database_path: Path) -> None:
        """
        Args:
            database_path: Ruta del fichero SQLite. Se crea el directorio padre si no existe.
        """
        self.database_path: Path = database_path
        self._connection: aiosqlite.Connection | None = None
        self._operation_lock: asyncio.Lock = asyncio.Lock()

    async def connect(self) -> None:
        """Abre la conexión y aplica la configuración de durabilidad e integridad."""
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        # isolation_level=None: gestionamos BEGIN/COMMIT a mano para controlar cada transacción.
        connection: aiosqlite.Connection = await aiosqlite.connect(self.database_path, isolation_level=None)
        connection.row_factory = aiosqlite.Row
        await connection.execute("PRAGMA foreign_keys = ON")
        await connection.execute("PRAGMA journal_mode = WAL")
        # FULL: cada COMMIT se sincroniza a disco; prioriza no perder datos ante un corte de luz.
        await connection.execute("PRAGMA synchronous = FULL")
        await connection.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MILLISECONDS}")
        self._connection = connection
        LOGGER.info("Base de datos abierta: %s", self.database_path)

    async def close(self) -> None:
        """Cierra la conexión esperando a que termine cualquier operación en curso."""
        if self._connection is None:
            return
        async with self._operation_lock:
            await self._connection.close()
            self._connection = None
        LOGGER.info("Base de datos cerrada.")

    def get_raw_connection(self) -> aiosqlite.Connection:
        """Devuelve la conexión sin candado. Solo para el ejecutor de migraciones durante el arranque.

        Raises:
            DatabaseNotConnectedError: Si la conexión no está abierta.
        """
        if self._connection is None:
            raise DatabaseNotConnectedError("La base de datos no está conectada.")
        return self._connection

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[aiosqlite.Connection]:
        """Abre una transacción de escritura. Hace COMMIT al salir sin errores y ROLLBACK si hay excepción.

        Yields:
            La conexión sobre la que ejecutar las sentencias de la transacción.
        """
        async with self._operation_lock:
            connection: aiosqlite.Connection = self.get_raw_connection()
            await connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
            except BaseException:
                await connection.execute("ROLLBACK")
                raise
            await connection.execute("COMMIT")

    @asynccontextmanager
    async def read(self) -> AsyncIterator[aiosqlite.Connection]:
        """Da acceso de solo lectura, garantizando que no se lee a mitad de otra transacción.

        Yields:
            La conexión sobre la que ejecutar las consultas.
        """
        async with self._operation_lock:
            yield self.get_raw_connection()
