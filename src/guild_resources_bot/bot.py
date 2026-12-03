"""Construcción del cliente de Discord, preparación de la base de datos y carga de los módulos de comandos."""

import logging
from datetime import timedelta

import discord
from discord.ext import commands

from guild_resources_bot.app_context import AppContext
from guild_resources_bot.database.backup_service import BackupService
from guild_resources_bot.database.connection import Database
from guild_resources_bot.database.migration_runner import MigrationRunner, load_packaged_migrations
from guild_resources_bot.discord_ui.command_tree import GuildResourcesCommandTree
from guild_resources_bot.discord_ui.interaction_helpers import AppContextProvider
from guild_resources_bot.discord_ui.panel_manager import PanelManager
from guild_resources_bot.services.contribution_service import ContributionService
from guild_resources_bot.services.goal_service import GoalService
from guild_resources_bot.services.guild_settings_service import GuildSettingsService
from guild_resources_bot.services.report_service import ReportService
from guild_resources_bot.services.repository_bundle import RepositoryBundle
from guild_resources_bot.settings import Settings
from guild_resources_bot.time_utils import SystemClock

LOGGER: logging.Logger = logging.getLogger(__name__)

COG_MODULES: tuple[str, ...] = (
    "guild_resources_bot.discord_ui.cogs.health_cog",
    "guild_resources_bot.discord_ui.cogs.config_cog",
    "guild_resources_bot.discord_ui.cogs.goal_cog",
    "guild_resources_bot.discord_ui.cogs.contribution_cog",
    "guild_resources_bot.discord_ui.cogs.report_cog",
    "guild_resources_bot.discord_ui.cogs.maintenance_cog",
)


class GuildResourcesBot(commands.Bot, AppContextProvider):
    """Bot principal. Solo usa comandos slash e interacciones, por lo que no necesita leer mensajes."""

    def __init__(self, settings: Settings) -> None:
        """Crea el bot con los intents mínimos necesarios.

        Args:
            settings: Configuración validada de la aplicación.
        """
        intents: discord.Intents = discord.Intents.default()
        super().__init__(command_prefix=commands.when_mentioned, intents=intents, tree_cls=GuildResourcesCommandTree)
        self.settings: Settings = settings
        self.database: Database = Database(settings.database_path)

    async def setup_hook(self) -> None:
        """Se ejecuta una vez antes de conectar: prepara los datos, carga los módulos y sincroniza comandos.

        Si las migraciones fallan se lanza la excepción y el bot NO arranca: nunca se trabaja sobre
        una base de datos en estado dudoso.
        """
        await self.database.connect()
        backup_service: BackupService = BackupService(
            self.settings.database_path, self.settings.backup_directory, self.settings.backup_retention_count
        )
        await MigrationRunner(self.database, backup_service, load_packaged_migrations()).apply_pending_migrations()
        self.app_context = self.build_app_context(backup_service)

        for cog_module in COG_MODULES:
            await self.load_extension(cog_module)
            LOGGER.info("Módulo cargado: %s", cog_module)
        await self.synchronize_application_commands()

    def build_app_context(self, backup_service: BackupService) -> AppContext:
        """Construye todos los servicios compartiendo la misma conexión, repositorios y reloj."""
        repositories: RepositoryBundle = RepositoryBundle()
        clock: SystemClock = SystemClock()
        goal_service: GoalService = GoalService(self.database, repositories, clock)
        return AppContext(
            database=self.database,
            backup_service=backup_service,
            goals=goal_service,
            contributions=ContributionService(
                self.database, repositories, clock, timedelta(minutes=self.settings.undo_window_minutes)
            ),
            reports=ReportService(self.database, repositories),
            guild_settings=GuildSettingsService(self.database, repositories, clock),
            panel_manager=PanelManager(self, goal_service),
        )

    async def synchronize_application_commands(self) -> None:
        """Sincroniza los comandos slash con Discord.

        Con DEV_GUILD_ID se sincronizan solo en el servidor de desarrollo (cambios instantáneos);
        sin él se sincronizan globalmente (Discord puede tardar en propagarlos).
        """
        if self.settings.dev_guild_id is None:
            synchronized_commands = await self.tree.sync()
            LOGGER.info("Comandos sincronizados globalmente: %d", len(synchronized_commands))
            return

        development_guild: discord.Object = discord.Object(id=self.settings.dev_guild_id)
        self.tree.copy_global_to(guild=development_guild)
        synchronized_commands = await self.tree.sync(guild=development_guild)
        LOGGER.info(
            "Comandos sincronizados en el servidor de desarrollo %d: %d",
            self.settings.dev_guild_id,
            len(synchronized_commands),
        )

    async def close(self) -> None:
        """Cierra la conexión con Discord y, después, la base de datos de forma ordenada."""
        await super().close()
        await self.database.close()

    async def on_ready(self) -> None:
        """Informa en el log de que el bot está conectado."""
        if self.user is None:
            return
        LOGGER.info("Bot conectado como %s (id=%d) en %d servidores.", self.user, self.user.id, len(self.guilds))
