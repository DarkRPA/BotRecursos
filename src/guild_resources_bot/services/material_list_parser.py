"""Interpretación de listas de materiales escritas a mano, una por línea.

Formatos aceptados (el separador entre nombre y cantidad es obligatorio para no confundir "Lingote T4";
el guion solo separa si lleva espacios a ambos lados, para no leer "-5" como 5):
    Madera: 5000
    Madera = 5000
    Madera - 5.000
    Madera x 5000
    Lingote T4 1500
    5000 Madera
    5000 x Madera
"""

import re
from dataclasses import dataclass

from guild_resources_bot.domain.errors import ValidationError
from guild_resources_bot.services.validation import (
    MATERIAL_NAME_MAX_LENGTH,
    MAX_MATERIALS_PER_GOAL,
    normalize_name,
    parse_quantity_text,
)

QUANTITY_PATTERN: str = r"\d{1,3}(?:[.,]\d{3})+|\d+"
NAME_THEN_QUANTITY: re.Pattern[str] = re.compile(
    rf"^(?P<name>.+?)\s*(?::|=|\s-\s|\s[x×*]|\s)\s*(?P<quantity>{QUANTITY_PATTERN})$", re.IGNORECASE
)
QUANTITY_THEN_NAME: re.Pattern[str] = re.compile(
    rf"^(?P<quantity>{QUANTITY_PATTERN})\s*(?:[x×*]\s+|\s)\s*(?P<name>.+)$", re.IGNORECASE
)
LIST_BULLET_PATTERN: re.Pattern[str] = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
MAX_REPORTED_ERRORS: int = 10


@dataclass(frozen=True, slots=True)
class MaterialDraft:
    """Material todavía no guardado: nombre normalizado y cantidad requerida."""

    material_name: str
    required_quantity: int


def strip_list_bullet(line: str) -> str:
    """Quita viñetas tipo "- ", "• " o "1. " que se suelen copiar de otras listas."""
    return LIST_BULLET_PATTERN.sub("", line, count=1).strip()


def parse_material_line(line: str) -> MaterialDraft:
    """Interpreta una línea "Nombre: cantidad" (o sus variantes).

    Raises:
        ValidationError: Si no se reconoce el formato o los datos no son válidos.
    """
    cleaned_line: str = strip_list_bullet(line)
    line_match: re.Match[str] | None = NAME_THEN_QUANTITY.match(cleaned_line)
    if line_match is None:
        line_match = QUANTITY_THEN_NAME.match(cleaned_line)
    if line_match is None:
        raise ValidationError("formato no reconocido (usa `Nombre: cantidad`)")
    material_name: str = normalize_name(line_match.group("name").strip(" :=-"), "el nombre", MATERIAL_NAME_MAX_LENGTH)
    required_quantity: int = parse_quantity_text(line_match.group("quantity"))
    return MaterialDraft(material_name=material_name, required_quantity=required_quantity)


def parse_material_list(raw_text: str) -> list[MaterialDraft]:
    """Interpreta una lista completa. Si alguna línea falla, no se devuelve nada y se informa de todas.

    Las líneas vacías se ignoran. Un mismo material repetido en la lista es un error.

    Raises:
        ValidationError: Con el detalle de cada línea incorrecta.
    """
    drafts: list[MaterialDraft] = []
    line_errors: list[str] = []
    seen_names: set[str] = set()

    for line_number, raw_line in enumerate(raw_text.splitlines(), start=1):
        if raw_line.strip() == "":
            continue
        try:
            draft: MaterialDraft = parse_material_line(raw_line)
        except ValidationError as line_error:
            line_errors.append(f"• Línea {line_number} (`{raw_line.strip()[:40]}`): {line_error.user_message}")
            continue
        if draft.material_name.casefold() in seen_names:
            line_errors.append(f"• Línea {line_number}: **{draft.material_name}** está repetido en la lista.")
            continue
        seen_names.add(draft.material_name.casefold())
        drafts.append(draft)

    if len(line_errors) > 0:
        visible_errors: list[str] = line_errors[:MAX_REPORTED_ERRORS]
        if len(line_errors) > MAX_REPORTED_ERRORS:
            visible_errors.append(f"… y {len(line_errors) - MAX_REPORTED_ERRORS} errores más.")
        raise ValidationError("No se ha guardado nada. Revisa estas líneas:\n" + "\n".join(visible_errors))
    if len(drafts) > MAX_MATERIALS_PER_GOAL:
        raise ValidationError(f"Un objetivo admite como máximo {MAX_MATERIALS_PER_GOAL} materiales.")
    return drafts
