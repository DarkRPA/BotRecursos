"""Árbol de comandos con gestión centralizada de errores."""

import discord
from discord import app_commands

from guild_resources_bot.discord_ui.interaction_helpers import report_interaction_error


class GuildResourcesCommandTree(app_commands.CommandTree[discord.Client]):
    """Convierte los errores de negocio en mensajes privados claros y registra los inesperados."""

    async def on_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        """Se ejecuta cuando un comando slash lanza una excepción."""
        original_error: BaseException = error
        if isinstance(error, app_commands.CommandInvokeError):
            original_error = error.original
        await report_interaction_error(interaction, original_error)
