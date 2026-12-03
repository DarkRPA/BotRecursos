"""Carga y validación de la configuración del bot a partir de variables de entorno / fichero `.env`."""

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

DEFAULT_DATABASE_PATH: str = "data/guild_resources.db"
DEFAULT_BACKUP_DIRECTORY: str = "backups"
DEFAULT_LOG_LEVEL: str = "INFO"
DEFAULT_UNDO_WINDOW_MINUTES: int = 15
DEFAULT_BACKUP_RETENTION_COUNT: int = 0
VALID_LOG_LEVELS: frozenset[str] = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})


class SettingsError(Exception):
    """Error lanzado cuando la configuración es inválida o incompleta."""


@dataclass(frozen=True, slots=True)
class Settings:
    """Configuración inmutable del bot.

    Attributes:
        discord_token: Token secreto del bot de Discord.
        dev_guild_id: ID del servidor de desarrollo; si existe, los comandos se sincronizan solo ahí.
        database_path: Ruta del fichero SQLite.
        backup_directory: Directorio donde se guardan las copias de seguridad.
        log_level: Nivel de log en formato texto (INFO, DEBUG...).
        undo_window_minutes: Minutos durante los que un miembro puede deshacer su última aportación.
        backup_retention_count: Copias diarias a conservar; 0 = conservar todas.
    """

    discord_token: str
    dev_guild_id: int | None
    database_path: Path
    backup_directory: Path
    log_level: str
    undo_window_minutes: int = DEFAULT_UNDO_WINDOW_MINUTES
    backup_retention_count: int = DEFAULT_BACKUP_RETENTION_COUNT

    def __repr__(self) -> str:
        """Representación segura que nunca muestra el token en logs o trazas."""
        return (
            f"Settings(discord_token='***', dev_guild_id={self.dev_guild_id}, "
            f"database_path='{self.database_path}', backup_directory='{self.backup_directory}', "
            f"log_level='{self.log_level}', undo_window_minutes={self.undo_window_minutes}, "
            f"backup_retention_count={self.backup_retention_count})"
        )

    def get_log_level_number(self) -> int:
        """Devuelve el nivel de log como el entero que entiende el módulo `logging`."""
        return logging.getLevelNamesMapping()[self.log_level]


def load_settings(env_file: Path | None = None) -> Settings:
    """Carga el fichero `.env` (si existe) en el entorno del proceso y construye la configuración.

    Las variables ya definidas en el entorno tienen prioridad sobre las del fichero `.env`.

    Args:
        env_file: Ruta del fichero `.env`. Si es None se busca `.env` en el directorio actual.

    Returns:
        Un objeto {@link Settings} validado.

    Raises:
        SettingsError: Si falta alguna variable obligatoria o tiene un valor inválido.
    """
    load_dotenv(dotenv_path=env_file, override=False)
    return build_settings_from_environment(os.environ)


def build_settings_from_environment(environment: Mapping[str, str]) -> Settings:
    """Construye y valida la configuración a partir de un diccionario de variables.

    Separado de {@link load_settings} para poder probarlo sin tocar el entorno real del proceso.

    Args:
        environment: Variables de entorno disponibles.

    Returns:
        Un objeto {@link Settings} validado.

    Raises:
        SettingsError: Si falta alguna variable obligatoria o tiene un valor inválido.
    """
    discord_token: str = environment.get("DISCORD_TOKEN", "").strip()
    if discord_token == "":
        raise SettingsError("Falta DISCORD_TOKEN. Copia `.env.example` a `.env` y añade el token del bot.")

    dev_guild_id: int | None = parse_optional_guild_id(environment.get("DEV_GUILD_ID", ""))

    database_path_text: str = environment.get("DATABASE_PATH", "").strip() or DEFAULT_DATABASE_PATH
    backup_directory_text: str = environment.get("BACKUP_DIRECTORY", "").strip() or DEFAULT_BACKUP_DIRECTORY

    log_level: str = (environment.get("LOG_LEVEL", "").strip() or DEFAULT_LOG_LEVEL).upper()
    if log_level not in VALID_LOG_LEVELS:
        raise SettingsError(f"LOG_LEVEL='{log_level}' no es válido. Valores permitidos: {sorted(VALID_LOG_LEVELS)}.")

    undo_window_minutes: int = parse_non_negative_integer(
        environment.get("UNDO_WINDOW_MINUTES", ""), "UNDO_WINDOW_MINUTES", DEFAULT_UNDO_WINDOW_MINUTES
    )
    backup_retention_count: int = parse_non_negative_integer(
        environment.get("BACKUP_RETENTION_COUNT", ""), "BACKUP_RETENTION_COUNT", DEFAULT_BACKUP_RETENTION_COUNT
    )

    return Settings(
        discord_token=discord_token,
        dev_guild_id=dev_guild_id,
        database_path=Path(database_path_text),
        backup_directory=Path(backup_directory_text),
        log_level=log_level,
        undo_window_minutes=undo_window_minutes,
        backup_retention_count=backup_retention_count,
    )


def parse_non_negative_integer(raw_value: str, variable_name: str, default_value: int) -> int:
    """Convierte una variable numérica opcional. Si está vacía se usa el valor por defecto.

    Raises:
        SettingsError: Si no es un entero mayor o igual que 0.
    """
    trimmed_value: str = raw_value.strip()
    if trimmed_value == "":
        return default_value
    if not trimmed_value.isdigit():
        raise SettingsError(f"{variable_name}='{trimmed_value}' debe ser un número entero mayor o igual que 0.")
    return int(trimmed_value)


def parse_optional_guild_id(raw_value: str) -> int | None:
    """Convierte el texto de DEV_GUILD_ID en un entero, o None si está vacío.

    Args:
        raw_value: Valor leído del entorno.

    Returns:
        El ID del servidor o None si no se ha configurado.

    Raises:
        SettingsError: Si el valor no es un número entero positivo.
    """
    trimmed_value: str = raw_value.strip()
    if trimmed_value == "":
        return None
    if not trimmed_value.isdigit():
        raise SettingsError(f"DEV_GUILD_ID='{trimmed_value}' debe ser un número entero (ID de servidor).")
    guild_id: int = int(trimmed_value)
    if guild_id <= 0:
        raise SettingsError("DEV_GUILD_ID debe ser un número positivo.")
    return guild_id
