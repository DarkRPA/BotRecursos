"""Contenedor de los servicios compartidos por toda la capa de Discord."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from guild_resources_bot.database.backup_service import BackupService
from guild_resources_bot.database.connection import Database
from guild_resources_bot.services.contribution_service import ContributionService
from guild_resources_bot.services.goal_service import GoalService
from guild_resources_bot.services.guild_settings_service import GuildSettingsService
from guild_resources_bot.services.report_service import ReportService

if TYPE_CHECKING:
    # Solo para tipado: el gestor de paneles depende de la capa de Discord, que a su vez usa este contexto.
    from guild_resources_bot.discord_ui.panel_manager import PanelManager


@dataclass(frozen=True, slots=True)
class AppContext:
    """Servicios ya construidos y listos para usar desde comandos, botones y formularios."""

    database: Database
    backup_service: BackupService
    goals: GoalService
    contributions: ContributionService
    reports: ReportService
    guild_settings: GuildSettingsService
    panel_manager: PanelManager
