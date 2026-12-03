-- Migración 0001: esquema inicial.
-- Reglas de integridad:
--   * Ningún registro de negocio se borra físicamente (triggers BEFORE DELETE).
--   * Las aportaciones son inmutables salvo los campos de anulación.
--   * El registro de auditoría es de solo inserción.

CREATE TABLE guild_settings (
    guild_id            INTEGER PRIMARY KEY,
    manager_role_id     INTEGER,
    contributor_role_id INTEGER,
    created_at          TEXT    NOT NULL,
    updated_at          TEXT    NOT NULL
);

CREATE TABLE goals (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id           INTEGER NOT NULL,
    name               TEXT    NOT NULL CHECK (length(trim(name)) > 0),
    description        TEXT    NOT NULL DEFAULT '',
    status             TEXT    NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'COMPLETED', 'CANCELLED')),
    panel_channel_id   INTEGER,
    panel_message_id   INTEGER,
    created_by_user_id INTEGER NOT NULL,
    created_at         TEXT    NOT NULL,
    closed_by_user_id  INTEGER,
    closed_at          TEXT
);

-- No puede haber dos objetivos abiertos con el mismo nombre en un servidor.
CREATE UNIQUE INDEX ux_goals_open_name ON goals (guild_id, name COLLATE NOCASE) WHERE status = 'OPEN';
CREATE INDEX ix_goals_guild ON goals (guild_id, status);

CREATE TABLE goal_materials (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    goal_id           INTEGER NOT NULL REFERENCES goals (id) ON DELETE RESTRICT,
    material_name     TEXT    NOT NULL CHECK (length(trim(material_name)) > 0),
    required_quantity INTEGER NOT NULL CHECK (required_quantity > 0),
    is_removed        INTEGER NOT NULL DEFAULT 0 CHECK (is_removed IN (0, 1)),
    created_at        TEXT    NOT NULL,
    updated_at        TEXT    NOT NULL
);

-- Dentro de un objetivo no puede haber dos materiales activos con el mismo nombre.
CREATE UNIQUE INDEX ux_goal_materials_active_name
    ON goal_materials (goal_id, material_name COLLATE NOCASE) WHERE is_removed = 0;

CREATE TABLE contributions (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    goal_material_id  INTEGER NOT NULL REFERENCES goal_materials (id) ON DELETE RESTRICT,
    user_id           INTEGER NOT NULL,
    user_display_name TEXT    NOT NULL,
    quantity          INTEGER NOT NULL CHECK (quantity > 0),
    created_at        TEXT    NOT NULL,
    is_voided         INTEGER NOT NULL DEFAULT 0 CHECK (is_voided IN (0, 1)),
    voided_by_user_id INTEGER,
    voided_at         TEXT,
    void_reason       TEXT,
    CHECK (
        (is_voided = 0 AND voided_by_user_id IS NULL AND voided_at IS NULL)
        OR (is_voided = 1 AND voided_by_user_id IS NOT NULL AND voided_at IS NOT NULL)
    )
);

CREATE INDEX ix_contributions_material ON contributions (goal_material_id);
CREATE INDEX ix_contributions_user ON contributions (user_id);

CREATE TABLE audit_log (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id      INTEGER NOT NULL,
    actor_user_id INTEGER NOT NULL,
    action        TEXT    NOT NULL,
    payload_json  TEXT    NOT NULL,
    created_at    TEXT    NOT NULL
);

CREATE INDEX ix_audit_log_guild ON audit_log (guild_id, created_at);

-- ---------------------------------------------------------------------------
-- Protección contra pérdida de datos
-- ---------------------------------------------------------------------------

CREATE TRIGGER trg_goals_no_delete BEFORE DELETE ON goals
BEGIN
    SELECT RAISE(ABORT, 'Los objetivos no se pueden borrar: ciérralos o cancélalos.');
END;

CREATE TRIGGER trg_goal_materials_no_delete BEFORE DELETE ON goal_materials
BEGIN
    SELECT RAISE(ABORT, 'Los materiales no se pueden borrar: márcalos como retirados.');
END;

CREATE TRIGGER trg_contributions_no_delete BEFORE DELETE ON contributions
BEGIN
    SELECT RAISE(ABORT, 'Las aportaciones no se pueden borrar: anúlalas.');
END;

CREATE TRIGGER trg_contributions_immutable
BEFORE UPDATE OF goal_material_id, user_id, quantity, created_at ON contributions
BEGIN
    SELECT RAISE(ABORT, 'Los datos de una aportación son inmutables: anúlala y registra una nueva.');
END;

CREATE TRIGGER trg_contributions_no_unvoid
BEFORE UPDATE OF is_voided ON contributions
WHEN OLD.is_voided = 1
BEGIN
    SELECT RAISE(ABORT, 'Una aportación anulada no puede reactivarse.');
END;

CREATE TRIGGER trg_audit_log_no_delete BEFORE DELETE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'El registro de auditoría es de solo inserción.');
END;

CREATE TRIGGER trg_audit_log_no_update BEFORE UPDATE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'El registro de auditoría es de solo inserción.');
END;
