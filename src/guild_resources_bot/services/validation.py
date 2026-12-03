"""Validación y normalización de los datos que introducen los usuarios."""

from guild_resources_bot.domain.errors import ValidationError

GOAL_NAME_MAX_LENGTH: int = 80
GOAL_DESCRIPTION_MAX_LENGTH: int = 500
MATERIAL_NAME_MAX_LENGTH: int = 60
VOID_REASON_MAX_LENGTH: int = 200
MAX_QUANTITY: int = 1_000_000_000
# Límite de Discord: 25 campos por embed y 25 opciones por lista desplegable.
MAX_MATERIALS_PER_GOAL: int = 25


def normalize_name(raw_name: str, field_label: str, max_length: int) -> str:
    """Limpia espacios sobrantes y valida la longitud de un nombre.

    Args:
        raw_name: Texto introducido por el usuario.
        field_label: Nombre del campo para el mensaje de error (ej. "El nombre del material").
        max_length: Longitud máxima permitida.

    Returns:
        El nombre sin espacios al principio/final ni espacios repetidos.

    Raises:
        ValidationError: Si queda vacío o supera la longitud máxima.
    """
    normalized_name: str = " ".join(raw_name.split())
    if normalized_name == "":
        raise ValidationError(f"{field_label} no puede estar vacío.")
    if len(normalized_name) > max_length:
        raise ValidationError(f"{field_label} no puede superar {max_length} caracteres.")
    return normalized_name


def normalize_optional_text(raw_text: str | None, field_label: str, max_length: int) -> str:
    """Limpia un texto opcional (descripción, motivo). Devuelve cadena vacía si no se indicó."""
    if raw_text is None:
        return ""
    cleaned_text: str = raw_text.strip()
    if len(cleaned_text) > max_length:
        raise ValidationError(f"{field_label} no puede superar {max_length} caracteres.")
    return cleaned_text


def validate_quantity(quantity: int) -> int:
    """Comprueba que una cantidad es un entero positivo dentro de los límites.

    Raises:
        ValidationError: Si la cantidad es 0, negativa o desmesurada.
    """
    if quantity <= 0:
        raise ValidationError("La cantidad debe ser un número mayor que 0.")
    if quantity > MAX_QUANTITY:
        raise ValidationError(f"La cantidad no puede superar {MAX_QUANTITY:,}.".replace(",", "."))
    return quantity


def parse_quantity_text(raw_quantity: str) -> int:
    """Convierte el texto escrito en un formulario a cantidad. Acepta separadores de miles (1.000 / 1,000).

    Raises:
        ValidationError: Si no es un número entero válido.
    """
    cleaned_quantity: str = raw_quantity.strip().replace(".", "").replace(",", "").replace(" ", "")
    if not cleaned_quantity.isdigit():
        raise ValidationError("La cantidad debe ser un número entero, por ejemplo 250.")
    return validate_quantity(int(cleaned_quantity))
