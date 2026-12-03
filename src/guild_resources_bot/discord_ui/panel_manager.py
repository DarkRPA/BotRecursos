"""Publicación y actualización de los paneles de objetivos en los canales de Discord."""

import asyncio
import logging

import discord

from guild_resources_bot.discord_ui.embeds import build_goal_panel_embed
from guild_resources_bot.discord_ui.panel_components import build_goal_panel_view
from guild_resources_bot.domain.errors import DomainError
from guild_resources_bot.domain.models import Goal, GoalProgress
from guild_resources_bot.services.goal_service import GoalService

LOGGER: logging.Logger = logging.getLogger(__name__)


class PanelManager:
    """Mantiene sincronizado el mensaje del panel con la base de datos.

    La base de datos es la fuente de verdad; el panel es solo una vista. Si editar el panel falla,
    los datos ya están guardados y el siguiente cambio volverá a intentar actualizarlo.
    """

    def __init__(self, client: discord.Client, goal_service: GoalService) -> None:
        self.client: discord.Client = client
        self.goal_service: GoalService = goal_service
        self._locks_by_goal: dict[int, asyncio.Lock] = {}

    def get_goal_lock(self, goal_id: int) -> asyncio.Lock:
        """Candado por objetivo: evita que dos actualizaciones simultáneas del mismo panel se pisen."""
        goal_lock: asyncio.Lock | None = self._locks_by_goal.get(goal_id)
        if goal_lock is None:
            goal_lock = asyncio.Lock()
            self._locks_by_goal[goal_id] = goal_lock
        return goal_lock

    async def publish_panel(
        self, guild_id: int, goal_id: int, channel: discord.TextChannel | discord.Thread, actor_user_id: int
    ) -> discord.Message:
        """Envía un panel nuevo al canal, guarda su ubicación y marca el anterior como movido.

        Raises:
            DomainError: Si el bot no tiene permisos para escribir en el canal.
        """
        async with self.get_goal_lock(goal_id):
            progress: GoalProgress = await self.goal_service.get_goal_progress(guild_id, goal_id)
            try:
                panel_message: discord.Message = await channel.send(
                    embed=build_goal_panel_embed(progress),
                    view=build_goal_panel_view(progress.goal.id, progress.goal.is_open),
                )
            except discord.Forbidden as forbidden_error:
                raise DomainError(
                    f"No tengo permiso para escribir en {channel.mention}. "
                    "Necesito «Ver canal», «Enviar mensajes» e «Insertar enlaces»."
                ) from forbidden_error
            await self.goal_service.register_panel_location(
                guild_id, goal_id, channel.id, panel_message.id, actor_user_id
            )
            await self.mark_previous_panel_as_moved(progress.goal, panel_message)
            return panel_message

    async def mark_previous_panel_as_moved(self, goal: Goal, new_panel_message: discord.Message) -> None:
        """Edita el panel antiguo para indicar dónde está el nuevo (no se borra ningún mensaje)."""
        if goal.panel_channel_id is None or goal.panel_message_id is None:
            return
        old_panel = self.client.get_partial_messageable(goal.panel_channel_id).get_partial_message(
            goal.panel_message_id
        )
        try:
            await old_panel.edit(
                content=f"📌 Este panel se ha movido aquí: {new_panel_message.jump_url}", embed=None, view=None
            )
        except discord.HTTPException as edit_error:
            LOGGER.info("No se pudo marcar el panel antiguo del objetivo %d: %s", goal.id, edit_error)

    async def refresh_panel(self, guild_id: int, goal_id: int) -> None:
        """Vuelve a dibujar el panel publicado con los datos actuales. No falla si el panel ya no existe."""
        async with self.get_goal_lock(goal_id):
            progress: GoalProgress = await self.goal_service.get_goal_progress(guild_id, goal_id)
            goal: Goal = progress.goal
            if goal.panel_channel_id is None or goal.panel_message_id is None:
                return
            panel_message = self.client.get_partial_messageable(
                goal.panel_channel_id, guild_id=guild_id
            ).get_partial_message(goal.panel_message_id)
            try:
                await panel_message.edit(
                    embed=build_goal_panel_embed(progress), view=build_goal_panel_view(goal.id, goal.is_open)
                )
            except discord.NotFound:
                LOGGER.warning(
                    "El panel del objetivo %d ya no existe. Publícalo de nuevo desde /objetivo gestionar.", goal.id
                )
            except discord.HTTPException as edit_error:
                LOGGER.warning("No se pudo actualizar el panel del objetivo %d: %s", goal.id, edit_error)

    async def announce_in_panel_channel(self, goal: Goal, announcement: str) -> None:
        """Publica un aviso en el canal del panel sin mencionar (notificar) a nadie."""
        if goal.panel_channel_id is None:
            return
        channel = self.client.get_partial_messageable(goal.panel_channel_id, guild_id=goal.guild_id)
        try:
            await channel.send(announcement, allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException as send_error:
            LOGGER.warning("No se pudo publicar el aviso del objetivo %d: %s", goal.id, send_error)
