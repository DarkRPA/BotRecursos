"""Punto de entrada: `python -m guild_resources_bot`."""

import logging
import sys

from guild_resources_bot.bot import GuildResourcesBot
from guild_resources_bot.database.backup_service import BackupError
from guild_resources_bot.database.migration_runner import MigrationError
from guild_resources_bot.logging_setup import configure_logging
from guild_resources_bot.settings import Settings, SettingsError, load_settings

LOGGER: logging.Logger = logging.getLogger(__name__)

EXIT_OK: int = 0
EXIT_SETTINGS_ERROR: int = 1
EXIT_DATA_ERROR: int = 2


def main() -> int:
    """Carga la configuración, configura los logs y arranca el bot.

    Returns:
        Código de salida: 0 correcto, 1 configuración inválida, 2 problema con la base de datos.
    """
    try:
        settings: Settings = load_settings()
    except SettingsError as settings_error:
        print(f"Error de configuración: {settings_error}", file=sys.stderr)
        return EXIT_SETTINGS_ERROR

    configure_logging(settings.get_log_level_number())
    bot: GuildResourcesBot = GuildResourcesBot(settings)
    try:
        # log_handler=None: usamos nuestra propia configuración de logging en lugar de la de discord.py.
        bot.run(settings.discord_token, log_handler=None)
    except (MigrationError, BackupError) as data_error:
        LOGGER.critical("El bot no arranca para proteger los datos: %s", data_error)
        return EXIT_DATA_ERROR
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
