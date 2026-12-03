"""Errores de negocio. Su mensaje está pensado para mostrarse directamente al usuario de Discord."""


class DomainError(Exception):
    """Error de negocio esperado (dato inválido, permiso, estado...). No es un fallo del programa."""

    def __init__(self, user_message: str) -> None:
        """
        Args:
            user_message: Mensaje claro, en español, que se mostrará al usuario.
        """
        super().__init__(user_message)
        self.user_message: str = user_message


class NotFoundError(DomainError):
    """El objetivo, material o aportación solicitado no existe en este servidor."""


class ValidationError(DomainError):
    """Un dato introducido no es válido (nombre vacío, cantidad negativa...)."""


class ConflictError(DomainError):
    """La operación choca con el estado actual (nombre duplicado, objetivo cerrado...)."""


class PermissionDeniedError(DomainError):
    """El usuario no tiene permiso para realizar la operación."""
