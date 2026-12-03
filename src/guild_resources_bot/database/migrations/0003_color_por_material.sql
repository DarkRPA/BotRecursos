-- Migración 0003: color propio para la barra de cada material.
-- Aditiva: añade una columna y solo escribe en ella. No modifica nombres, cantidades ni aportaciones.
--
-- A los materiales existentes se les asigna un color según su orden de creación dentro del objetivo,
-- siguiendo la misma secuencia que usa el código para los materiales nuevos
-- (AUTOMATIC_MATERIAL_COLOR_SEQUENCE en domain/models.py):
--   GREEN, BLUE, ORANGE, PURPLE, YELLOW, RED, BROWN, WHITE (y vuelta a empezar).

ALTER TABLE goal_materials ADD COLUMN progress_bar_color TEXT NOT NULL DEFAULT 'GREEN'
    CHECK (progress_bar_color IN ('GREEN', 'BLUE', 'RED', 'YELLOW', 'ORANGE', 'PURPLE', 'BROWN', 'WHITE'));

UPDATE goal_materials
SET progress_bar_color = CASE (
        (SELECT COUNT(*) FROM goal_materials AS earlier_material
         WHERE earlier_material.goal_id = goal_materials.goal_id AND earlier_material.id < goal_materials.id) % 8
    )
    WHEN 0 THEN 'GREEN'
    WHEN 1 THEN 'BLUE'
    WHEN 2 THEN 'ORANGE'
    WHEN 3 THEN 'PURPLE'
    WHEN 4 THEN 'YELLOW'
    WHEN 5 THEN 'RED'
    WHEN 6 THEN 'BROWN'
    ELSE 'WHITE'
END;
