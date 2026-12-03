"""Configuración centralizada del sistema de logs."""

import logging

LOG_FORMAT: str = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
DATE_FORMAT: str = "%Y-%m-%d %H:%M:%S"


def configure_logging(log_level: int) -> None:
    """Configura el logger raíz con un formato homogéneo para toda la aplicación.

    Args:
        log_level: Nivel mínimo de log (constante del módulo `logging`).
    """
    logging.basicConfig(level=log_level, format=LOG_FORMAT, datefmt=DATE_FORMAT, force=True)
    # discord.py es muy verboso en DEBUG; lo limitamos a INFO salvo que se pida más detalle a propósito.
    logging.getLogger("discord").setLevel(max(log_level, logging.INFO))
