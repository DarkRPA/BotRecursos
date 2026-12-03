"""Comandos de diagnóstico para comprobar que el bot está vivo."""

import discord
from discord import app_commands
from discord.ext import commands


class HealthCog(commands.Cog):
    """Agrupa los comandos de comprobación de estado del bot."""

    def __init__(self, bot: commands.Bot) -> None:
        """Guarda la referencia al bot para consultar su latencia.

        Args:
            bot: Instancia del bot que carga este módulo.
        """
        self.bot: commands.Bot = bot

    @app_commands.command(name="ping", description="Comprueba que el bot responde y muestra su latencia.")
    async def ping(self, interaction: discord.Interaction) -> None:
        """Responde de forma privada con la latencia actual con Discord.

        Args:
            interaction: Interacción del usuario que ejecuta el comando.
        """
        latency_in_milliseconds: int = round(self.bot.latency * 1000)
        await interaction.response.send_message(f"🏓 Pong! Latencia: {latency_in_milliseconds} ms", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    """Punto de entrada que usa discord.py para registrar este módulo.

    Args:
        bot: Instancia del bot.
    """
    await bot.add_cog(HealthCog(bot))
