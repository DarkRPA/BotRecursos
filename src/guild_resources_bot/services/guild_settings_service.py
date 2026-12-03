"""Configuración de roles por servidor."""

from datetime import datetime

from guild_resources_bot.database.connection import Database
from guild_resources_bot.domain.models import GuildSettings
from guild_resources_bot.repositories.audit_log_repository import AuditAction
from guild_resources_bot.services.clock import Clock
from guild_resources_bot.services.repository_bundle import RepositoryBundle


class GuildSettingsService:
    """Lectura y cambio de los roles de gestor y aportador."""

    def __init__(self, database: Database, repositories: RepositoryBundle, clock: Clock) -> None:
        self.database: Database = database
        self.repositories: RepositoryBundle = repositories
        self.clock: Clock = clock

    async def get_settings(self, guild_id: int) -> GuildSettings:
        """Devuelve la configuración del servidor (vacía si no se ha configurado)."""
        async with self.database.read() as connection:
            return await self.repositories.guild_settings.get(connection, guild_id)

    async def set_manager_role(self, guild_id: int, role_id: int | None, actor_user_id: int) -> GuildSettings:
        """Cambia el rol de gestor. None = solo quien tenga el permiso «Gestionar servidor»."""
        now: datetime = self.clock.now()
        async with self.database.transaction() as connection:
            current_settings: GuildSettings = await self.repositories.guild_settings.get(connection, guild_id)
            new_settings: GuildSettings = GuildSettings(
                guild_id=guild_id, manager_role_id=role_id, contributor_role_id=current_settings.contributor_role_id
            )
            await self.repositories.guild_settings.save(connection, new_settings, now)
            await self.repositories.audit_log.record(
                connection,
                guild_id,
                actor_user_id,
                AuditAction.SETTINGS_CHANGED,
                {"manager_role_id": role_id, "previous_manager_role_id": current_settings.manager_role_id},
                now,
            )
            return new_settings

    async def set_contributor_role(self, guild_id: int, role_id: int | None, actor_user_id: int) -> GuildSettings:
        """Cambia el rol que puede aportar. None = cualquier miembro del servidor."""
        now: datetime = self.clock.now()
        async with self.database.transaction() as connection:
            current_settings: GuildSettings = await self.repositories.guild_settings.get(connection, guild_id)
            new_settings: GuildSettings = GuildSettings(
                guild_id=guild_id, manager_role_id=current_settings.manager_role_id, contributor_role_id=role_id
            )
            await self.repositories.guild_settings.save(connection, new_settings, now)
            await self.repositories.audit_log.record(
                connection,
                guild_id,
                actor_user_id,
                AuditAction.SETTINGS_CHANGED,
                {"contributor_role_id": role_id, "previous_contributor_role_id": current_settings.contributor_role_id},
                now,
            )
            return new_settings
