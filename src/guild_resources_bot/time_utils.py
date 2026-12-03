"""Utilidades de fecha y hora. Todas las fechas se guardan en UTC y formato ISO 8601."""

from datetime import UTC, datetime


def utc_now() -> datetime:
    """Devuelve la fecha y hora actual en UTC, sin microsegundos."""
    return datetime.now(UTC).replace(microsecond=0)


def format_timestamp(moment: datetime) -> str:
    """Convierte una fecha a texto ISO 8601 en UTC para guardarla en base de datos."""
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def parse_timestamp(stored_text: str) -> datetime:
    """Convierte el texto guardado en base de datos de nuevo a fecha con zona horaria."""
    return datetime.fromisoformat(stored_text)


class SystemClock:
    """Reloj real. Se inyecta en los servicios para poder sustituirlo por uno fijo en los tests."""

    def now(self) -> datetime:
        """Devuelve la fecha y hora actual en UTC."""
        return utc_now()
