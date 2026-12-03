"""Pruebas del intérprete de listas de materiales escritas a mano."""

import pytest

from guild_resources_bot.domain.errors import ValidationError
from guild_resources_bot.services.material_list_parser import MaterialDraft, parse_material_line, parse_material_list
from guild_resources_bot.services.validation import MAX_MATERIALS_PER_GOAL


@pytest.mark.parametrize(
    ("line", "expected_name", "expected_quantity"),
    [
        ("Madera: 5000", "Madera", 5000),
        ("Madera:5000", "Madera", 5000),
        ("Madera = 5000", "Madera", 5000),
        ("Madera - 5.000", "Madera", 5000),
        ("Madera x 1,500", "Madera", 1500),
        ("Madera 250", "Madera", 250),
        ("Lingote T4 1500", "Lingote T4", 1500),
        ("Lingote T4: 1500", "Lingote T4", 1500),
        ("5000 Madera", "Madera", 5000),
        ("5000 x Piedra pulida", "Piedra pulida", 5000),
        ("- Madera: 10", "Madera", 10),
        ("• Madera: 10", "Madera", 10),
        ("3. Madera: 10", "Madera", 10),
        ("   Madera   de   roble  :  7  ", "Madera de roble", 7),
    ],
)
def test_supported_line_formats(line: str, expected_name: str, expected_quantity: int) -> None:
    assert parse_material_line(line) == MaterialDraft(expected_name, expected_quantity)


@pytest.mark.parametrize("line", ["Madera", "Lingote T4", ": 500", "Madera: 0", "Madera: -5", "Madera: mucho"])
def test_invalid_lines_are_rejected(line: str) -> None:
    with pytest.raises(ValidationError):
        parse_material_line(line)


def test_full_list_ignores_blank_lines() -> None:
    drafts: list[MaterialDraft] = parse_material_list("Madera: 5000\n\n  \nPiedra: 2000\n")
    assert drafts == [MaterialDraft("Madera", 5000), MaterialDraft("Piedra", 2000)]


def test_empty_list_is_allowed() -> None:
    assert parse_material_list("") == []
    assert parse_material_list("\n   \n") == []


def test_all_errors_are_reported_and_nothing_is_returned() -> None:
    with pytest.raises(ValidationError) as raised:
        parse_material_list("Madera: 5000\nPiedra\nHierro: 0\nmadera: 3")

    error_text: str = raised.value.user_message
    assert "No se ha guardado nada" in error_text
    assert "Línea 2" in error_text
    assert "Línea 3" in error_text
    assert "Línea 4" in error_text and "repetido" in error_text


def test_list_longer_than_material_limit_is_rejected() -> None:
    long_list: str = "\n".join(f"Material {index}: 1" for index in range(MAX_MATERIALS_PER_GOAL + 1))
    with pytest.raises(ValidationError, match=str(MAX_MATERIALS_PER_GOAL)):
        parse_material_list(long_list)


@pytest.mark.parametrize("line", ["Madera -5", "Madera:-5", "Madera = -5", "Madera x -5"])
def test_negative_quantities_are_never_read_as_positive(line: str) -> None:
    with pytest.raises(ValidationError):
        parse_material_line(line)
