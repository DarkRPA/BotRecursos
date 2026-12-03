"""Acceso a datos. Todo el SQL de negocio vive aquí.

Los métodos reciben la conexión de una transacción abierta por el servicio, de modo que varias
operaciones de distintos repositorios se confirman (o se deshacen) juntas.
"""
