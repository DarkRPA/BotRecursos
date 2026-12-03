-- Migración 0002: color de las barras de progreso de cada objetivo.
-- Aditiva: añade una columna con valor por defecto; no modifica ni elimina datos existentes.
-- Los objetivos ya creados quedan con el color verde (el aspecto más parecido al anterior).

ALTER TABLE goals ADD COLUMN progress_bar_color TEXT NOT NULL DEFAULT 'GREEN'
    CHECK (progress_bar_color IN ('GREEN', 'BLUE', 'RED', 'YELLOW', 'ORANGE', 'PURPLE', 'BROWN', 'WHITE'));
