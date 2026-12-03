"""Contrato del reloj que usan los servicios."""

from datetime import datetime
from typing import Protocol


class Clock(Protocol):
    """Fuente de la fecha actual. En producción es `SystemClock`; en tests, un reloj fijo."""

    def now(self) -> datetime:
        """Devuelve la fecha y hora actual en UTC."""
        ...
