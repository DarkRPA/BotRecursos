"""Comprobación rápida contra Discord sin dejar el bot conectado.

Inicia sesión con el token del `.env` (solo HTTP, sin abrir el gateway), ejecuta el arranque completo
(base de datos, migraciones, módulos y sincronización de comandos) y se cierra inmediatamente.

Uso:
    python scripts/smoke_check.py

Para no tocar la base de datos real, define DATABASE_PATH y BACKUP_DIRECTORY apuntando a una ruta temporal.
"""

import asyncio
import os
import sys

import discord

from guild_resources_bot.bot import GuildResourcesBot
from guild_resources_bot.logging_setup import configure_logging
from guild_resources_bot.settings import Settings, load_settings


async def run_smoke_check() -> int:
    """Ejecuta el arranque del bot contra Discord y devuelve el código de salida."""
    settings: Settings = load_settings()
    configure_logging(settings.get_log_level_number())
    bot: GuildResourcesBot = GuildResourcesBot(settings)
    # aiohttp no usa por defecto el proxy del sistema; si hay uno definido (redes corporativas, sandbox), se respeta.
    https_proxy: str | None = os.environ.get("HTTPS_PROXY")
    if https_proxy:
        bot.http.proxy = https_proxy
    try:
        # login() valida el token y ejecuta setup_hook(): BD, migraciones, módulos y sincronización.
        await bot.login(settings.discord_token)
        application: discord.AppInfo = await bot.application_info()
        print(f"OK · aplicación «{application.name}» · comandos registrados: {len(bot.tree.get_commands())}")
        return 0
    except discord.LoginFailure:
        print("ERROR · El token del .env no es válido.", file=sys.stderr)
        return 1
    finally:
        await bot.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(run_smoke_check()))
