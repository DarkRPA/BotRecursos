"""Scripts SQL de migración, numerados `NNNN_descripcion.sql` y aplicados en orden.

Reglas (ver docs/PLAN_DE_RUTA.md §4):
  * Un script ya aplicado NUNCA se modifica (se valida su checksum al arrancar).
  * Las migraciones son aditivas; renombrar o eliminar requiere migración en dos pasos y aprobación.
"""
