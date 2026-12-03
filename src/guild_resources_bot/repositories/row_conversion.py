"""Conversión segura de columnas SQLite a tipos de Python."""

from datetime import datetime

import aiosqlite

from guild_resources_bot.time_utils import parse_timestamp


def read_int(row: aiosqlite.Row, column_name: str) -> int:
    """Lee una columna entera obligatoria."""
    return int(row[column_name])


def read_optional_int(row: aiosqlite.Row, column_name: str) -> int | None:
    """Lee una columna entera que puede ser NULL."""
    raw_value: object = row[column_name]
    if raw_value is None:
        return None
    return int(str(raw_value))


def read_text(row: aiosqlite.Row, column_name: str) -> str:
    """Lee una columna de texto obligatoria."""
    return str(row[column_name])


def read_optional_text(row: aiosqlite.Row, column_name: str) -> str | None:
    """Lee una columna de texto que puede ser NULL."""
    raw_value: object = row[column_name]
    if raw_value is None:
        return None
    return str(raw_value)


def read_bool(row: aiosqlite.Row, column_name: str) -> bool:
    """Lee una columna booleana guardada como 0/1."""
    return int(row[column_name]) == 1


def read_datetime(row: aiosqlite.Row, column_name: str) -> datetime:
    """Lee una fecha obligatoria guardada en ISO 8601."""
    return parse_timestamp(str(row[column_name]))


def read_optional_datetime(row: aiosqlite.Row, column_name: str) -> datetime | None:
    """Lee una fecha que puede ser NULL."""
    raw_value: object = row[column_name]
    if raw_value is None:
        return None
    return parse_timestamp(str(raw_value))


def require_last_row_id(row_id: int | None) -> int:
    """Valida el ID devuelto por un INSERT."""
    if row_id is None:
        raise RuntimeError("SQLite no devolvió el ID del registro insertado.")
    return row_id
