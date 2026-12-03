"""Copias de seguridad automáticas diarias y bajo demanda."""

import logging
from datetime import UTC, time
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands, tasks

from guild_resources_bot.database.backup_service import BackupService
from guild_resources_bot.discord_ui.interaction_helpers import (
    AppContextProvider,
    GuildInvocation,
    require_guild_invocation,
    require_manager,
    send_ephemeral,
)

LOGGER: logging.Logger = logging.getLogger(__name__)

DAILY_BACKUP_TIME: time = time(hour=4, minute=0, tzinfo=UTC)


class MaintenanceCog(commands.Cog):
    """Tareas de mantenimiento de los datos."""

    def __init__(self, backup_service: BackupService) -> None:
        self.backup_service: BackupService = backup_service

    async def cog_load(self) -> None:
        """Arranca la copia diaria al cargar el módulo."""
        self.daily_backup.start()

    async def cog_unload(self) -> None:
        """Detiene la copia diaria al descargar el módulo."""
        self.daily_backup.cancel()

    @tasks.loop(time=DAILY_BACKUP_TIME)
    async def daily_backup(self) -> None:
        """Copia de seguridad diaria a las 04:00 UTC. Un fallo se registra pero no detiene el bot."""
        try:
            backup_path: Path = await self.backup_service.create_periodic_backup()
            LOGGER.info("Copia diaria completada: %s", backup_path)
        except Exception:
            LOGGER.exception("Ha fallado la copia de seguridad diaria")

    @app_commands.command(name="backup", description="[Gestores] Crea ahora una copia de seguridad de los datos.")
    @app_commands.guild_only()
    async def manual_backup(self, interaction: discord.Interaction) -> None:
        """Crea una copia manual en el servidor donde se ejecuta el bot (nunca se elimina automáticamente)."""
        invocation: GuildInvocation = require_guild_invocation(interaction)
        await require_manager(invocation)
        backup_path: Path = await self.backup_service.create_backup("manual")
        await send_ephemeral(interaction, f"💾 Copia de seguridad creada y verificada: `{backup_path.name}`")


async def setup(bot: commands.Bot) -> None:
    """Registra el módulo de mantenimiento."""
    if not isinstance(bot, AppContextProvider):
        raise RuntimeError("El módulo de mantenimiento necesita el bot de la aplicación.")
    await bot.add_cog(MaintenanceCog(bot.app_context.backup_service))
