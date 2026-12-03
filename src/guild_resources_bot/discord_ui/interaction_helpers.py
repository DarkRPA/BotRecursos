"""Utilidades comunes para responder a interacciones y comprobar permisos."""

import logging
from dataclasses import dataclass

import discord

from guild_resources_bot.app_context import AppContext
from guild_resources_bot.domain.errors import DomainError, PermissionDeniedError
from guild_resources_bot.domain.models import GuildSettings

LOGGER: logging.Logger = logging.getLogger(__name__)

UNEXPECTED_ERROR_MESSAGE: str = (
    "❌ Ha ocurrido un error inesperado. No se ha guardado ningún cambio parcial. "
    "Si se repite, avisa a un administrador."
)


class AppContextProvider:
    """Marca de los clientes de Discord que exponen el {@link AppContext} (el bot de la aplicación)."""

    app_context: AppContext


@dataclass(frozen=True, slots=True)
class GuildInvocation:
    """Datos validados de quién ejecuta una interacción y en qué servidor."""

    guild_id: int
    member: discord.Member
    app_context: AppContext


def get_app_context(interaction: discord.Interaction) -> AppContext:
    """Devuelve los servicios de la aplicación a partir del cliente que recibió la interacción."""
    client: object = interaction.client
    if not isinstance(client, AppContextProvider):
        raise RuntimeError("El cliente de Discord no expone el contexto de la aplicación.")
    return client.app_context


def require_guild_invocation(interaction: discord.Interaction) -> GuildInvocation:
    """Exige que la interacción ocurra dentro de un servidor.

    Raises:
        DomainError: Si se usa por mensaje privado.
    """
    if interaction.guild_id is None or not isinstance(interaction.user, discord.Member):
        raise DomainError("Este comando solo se puede usar dentro de un servidor.")
    return GuildInvocation(
        guild_id=interaction.guild_id, member=interaction.user, app_context=get_app_context(interaction)
    )


def member_has_role(member: discord.Member, role_id: int) -> bool:
    """Indica si el miembro tiene el rol indicado."""
    return any(role.id == role_id for role in member.roles)


def member_is_manager(member: discord.Member, settings: GuildSettings) -> bool:
    """Un gestor es quien tiene «Gestionar servidor» o el rol de gestor configurado."""
    if member.guild_permissions.manage_guild:
        return True
    if settings.manager_role_id is None:
        return False
    return member_has_role(member, settings.manager_role_id)


def member_can_contribute(member: discord.Member, settings: GuildSettings) -> bool:
    """Puede aportar cualquiera si no hay rol de aportador; si lo hay, quien lo tenga o sea gestor."""
    if settings.contributor_role_id is None:
        return True
    return member_has_role(member, settings.contributor_role_id) or member_is_manager(member, settings)


async def require_manager(invocation: GuildInvocation) -> None:
    """Comprueba que quien ejecuta la acción es gestor.

    Raises:
        PermissionDeniedError: Si no lo es.
    """
    settings: GuildSettings = await invocation.app_context.guild_settings.get_settings(invocation.guild_id)
    if not member_is_manager(invocation.member, settings):
        raise PermissionDeniedError("🔒 Solo los gestores del gremio pueden hacer esto.")


async def require_contributor(invocation: GuildInvocation) -> None:
    """Comprueba que quien ejecuta la acción puede aportar.

    Raises:
        PermissionDeniedError: Si no tiene el rol de aportador.
    """
    settings: GuildSettings = await invocation.app_context.guild_settings.get_settings(invocation.guild_id)
    if not member_can_contribute(invocation.member, settings):
        raise PermissionDeniedError("🔒 No tienes el rol necesario para registrar aportaciones.")


async def send_ephemeral(
    interaction: discord.Interaction,
    content: str | None = None,
    embed: discord.Embed | None = None,
    file: discord.File | None = None,
    view: discord.ui.View | None = None,
) -> None:
    """Envía un mensaje privado al usuario, tanto si la interacción ya tenía respuesta como si no.

    discord.py distingue "no enviar este campo" (MISSING) de "vaciarlo" (None); aquí convertimos
    los valores no indicados en MISSING.
    """
    message_content: str = content if content is not None else discord.utils.MISSING
    message_embed: discord.Embed = embed if embed is not None else discord.utils.MISSING
    message_file: discord.File = file if file is not None else discord.utils.MISSING
    message_view: discord.ui.View = view if view is not None else discord.utils.MISSING
    if interaction.response.is_done():
        await interaction.followup.send(
            content=message_content, embed=message_embed, file=message_file, view=message_view, ephemeral=True
        )
        return
    await interaction.response.send_message(
        content=message_content, embed=message_embed, file=message_file, view=message_view, ephemeral=True
    )


async def report_interaction_error(interaction: discord.Interaction, error: BaseException) -> None:
    """Informa al usuario de un error: el mensaje de negocio si es esperado, uno genérico si no."""
    if isinstance(error, DomainError):
        await send_ephemeral(interaction, error.user_message)
        return
    LOGGER.exception("Error inesperado procesando una interacción", exc_info=error)
    try:
        await send_ephemeral(interaction, UNEXPECTED_ERROR_MESSAGE)
    except discord.HTTPException:
        LOGGER.warning("No se pudo notificar el error al usuario.")
