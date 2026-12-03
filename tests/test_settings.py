"""Pruebas de carga y validación de la configuración."""

from pathlib import Path

import pytest

from guild_resources_bot.settings import (
    DEFAULT_BACKUP_DIRECTORY,
    DEFAULT_DATABASE_PATH,
    Settings,
    SettingsError,
    build_settings_from_environment,
)

FAKE_TOKEN: str = "token-de-prueba"


def test_minimal_environment_uses_defaults() -> None:
    settings: Settings = build_settings_from_environment({"DISCORD_TOKEN": FAKE_TOKEN})

    assert settings.discord_token == FAKE_TOKEN
    assert settings.dev_guild_id is None
    assert settings.database_path == Path(DEFAULT_DATABASE_PATH)
    assert settings.backup_directory == Path(DEFAULT_BACKUP_DIRECTORY)
    assert settings.log_level == "INFO"


def test_full_environment_is_parsed() -> None:
    environment: dict[str, str] = {
        "DISCORD_TOKEN": FAKE_TOKEN,
        "DEV_GUILD_ID": "123456789012345678",
        "DATABASE_PATH": "/var/lib/bot/data.db",
        "BACKUP_DIRECTORY": "/var/lib/bot/backups",
        "LOG_LEVEL": "debug",
    }

    settings: Settings = build_settings_from_environment(environment)

    assert settings.dev_guild_id == 123456789012345678
    assert settings.database_path == Path("/var/lib/bot/data.db")
    assert settings.backup_directory == Path("/var/lib/bot/backups")
    assert settings.log_level == "DEBUG"


@pytest.mark.parametrize("token_value", ["", "   "])
def test_missing_token_is_rejected(token_value: str) -> None:
    with pytest.raises(SettingsError, match="DISCORD_TOKEN"):
        build_settings_from_environment({"DISCORD_TOKEN": token_value})


@pytest.mark.parametrize("guild_id_value", ["abc", "-5", "12.5", "0"])
def test_invalid_guild_id_is_rejected(guild_id_value: str) -> None:
    with pytest.raises(SettingsError, match="DEV_GUILD_ID"):
        build_settings_from_environment({"DISCORD_TOKEN": FAKE_TOKEN, "DEV_GUILD_ID": guild_id_value})


def test_invalid_log_level_is_rejected() -> None:
    with pytest.raises(SettingsError, match="LOG_LEVEL"):
        build_settings_from_environment({"DISCORD_TOKEN": FAKE_TOKEN, "LOG_LEVEL": "VERBOSE"})


def test_optional_numeric_settings() -> None:
    default_settings: Settings = build_settings_from_environment({"DISCORD_TOKEN": FAKE_TOKEN})
    assert default_settings.undo_window_minutes == 15
    assert default_settings.backup_retention_count == 0

    custom_settings: Settings = build_settings_from_environment(
        {"DISCORD_TOKEN": FAKE_TOKEN, "UNDO_WINDOW_MINUTES": "30", "BACKUP_RETENTION_COUNT": "60"}
    )
    assert custom_settings.undo_window_minutes == 30
    assert custom_settings.backup_retention_count == 60


@pytest.mark.parametrize("variable_name", ["UNDO_WINDOW_MINUTES", "BACKUP_RETENTION_COUNT"])
def test_invalid_numeric_settings_are_rejected(variable_name: str) -> None:
    with pytest.raises(SettingsError, match=variable_name):
        build_settings_from_environment({"DISCORD_TOKEN": FAKE_TOKEN, variable_name: "-1"})


def test_token_is_never_shown_in_representation() -> None:
    settings: Settings = build_settings_from_environment({"DISCORD_TOKEN": FAKE_TOKEN})

    assert FAKE_TOKEN not in repr(settings)
    assert FAKE_TOKEN not in str(settings)
