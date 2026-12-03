"""Comandos `/config ...` para elegir los roles de gestor y de aportador."""

import discord
from discord import app_commands
from discord.ext import commands

from guild_resources_bot.discord_ui.embeds import build_settings_embed
from guild_resources_bot.discord_ui.interaction_helpers import GuildInvocation, require_guild_invocation, send_ephemeral
from guild_resources_bot.domain.errors import PermissionDeniedError
from guild_resources_bot.domain.models import GuildSettings


def require_manage_guild_permission(invocation: GuildInvocation) -> None:
    """La configuración de roles solo la cambia quien administra el servidor.

    Raises:
        PermissionDeniedError: Si no tiene «Gestionar servidor».
    """
    if not invocation.member.guild_permissions.manage_guild:
        raise PermissionDeniedError("🔒 Necesitas el permiso «Gestionar servidor» para cambiar la configuración.")


@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
class ConfigCog(commands.GroupCog, group_name="config", group_description="Configuración de roles del bot"):
    """Configuración de permisos por servidor."""

    @app_commands.command(name="ver", description="Muestra la configuración actual.")
    async def show_settings(self, interaction: discord.Interaction) -> None:
        """Muestra los roles configurados."""
        invocation: GuildInvocation = require_guild_invocation(interaction)
        settings: GuildSettings = await invocation.app_context.guild_settings.get_settings(invocation.guild_id)
        await send_ephemeral(interaction, embed=build_settings_embed(settings))

    @app_commands.command(name="rol-gestor", description="Rol que puede gestionar objetivos (vacío = quitarlo).")
    @app_commands.describe(rol="Rol de gestor; déjalo vacío para quitarlo")
    async def set_manager_role(self, interaction: discord.Interaction, rol: discord.Role | None = None) -> None:
        """Establece o quita el rol de gestor."""
        invocation: GuildInvocation = require_guild_invocation(interaction)
        require_manage_guild_permission(invocation)
        role_id: int | None = rol.id if rol is not None else None
        settings: GuildSettings = await invocation.app_context.guild_settings.set_manager_role(
            invocation.guild_id, role_id, invocation.member.id
        )
        await send_ephemeral(interaction, content="✅ Configuración guardada.", embed=build_settings_embed(settings))

    @app_commands.command(name="rol-aportador", description="Rol que puede aportar (vacío = cualquier miembro).")
    @app_commands.describe(rol="Rol de aportador; déjalo vacío para que cualquiera pueda aportar")
    async def set_contributor_role(self, interaction: discord.Interaction, rol: discord.Role | None = None) -> None:
        """Establece o quita el rol de aportador."""
        invocation: GuildInvocation = require_guild_invocation(interaction)
        require_manage_guild_permission(invocation)
        role_id: int | None = rol.id if rol is not None else None
        settings: GuildSettings = await invocation.app_context.guild_settings.set_contributor_role(
            invocation.guild_id, role_id, invocation.member.id
        )
        await send_ephemeral(interaction, content="✅ Configuración guardada.", embed=build_settings_embed(settings))


async def setup(bot: commands.Bot) -> None:
    """Registra el módulo de configuración."""
    await bot.add_cog(ConfigCog())
