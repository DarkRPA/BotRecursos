"""Registro de auditoría de solo inserción."""

import json
from datetime import datetime
from enum import StrEnum

import aiosqlite

from guild_resources_bot.time_utils import format_timestamp

type AuditPayloadValue = str | int | float | bool | None


class AuditAction(StrEnum):
    """Acciones que quedan registradas en la auditoría."""

    GOAL_CREATED = "GOAL_CREATED"
    GOAL_CLOSED = "GOAL_CLOSED"
    GOAL_PANEL_PUBLISHED = "GOAL_PANEL_PUBLISHED"
    GOAL_COLOR_CHANGED = "GOAL_COLOR_CHANGED"
    MATERIAL_ADDED = "MATERIAL_ADDED"
    MATERIAL_QUANTITY_CHANGED = "MATERIAL_QUANTITY_CHANGED"
    MATERIAL_REMOVED = "MATERIAL_REMOVED"
    MATERIAL_COLOR_CHANGED = "MATERIAL_COLOR_CHANGED"
    CONTRIBUTION_ADDED = "CONTRIBUTION_ADDED"
    CONTRIBUTION_VOIDED = "CONTRIBUTION_VOIDED"
    SETTINGS_CHANGED = "SETTINGS_CHANGED"


class AuditLogRepository:
    """Escritura en la tabla `audit_log`. No permite modificar ni borrar entradas."""

    async def record(
        self,
        connection: aiosqlite.Connection,
        guild_id: int,
        actor_user_id: int,
        action: AuditAction,
        payload: dict[str, AuditPayloadValue],
        now: datetime,
    ) -> None:
        """Añade una entrada al registro de auditoría dentro de la transacción en curso."""
        await connection.execute(
            """
            INSERT INTO audit_log (guild_id, actor_user_id, action, payload_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                guild_id,
                actor_user_id,
                action.value,
                json.dumps(payload, ensure_ascii=False, sort_keys=True),
                format_timestamp(now),
            ),
        )
