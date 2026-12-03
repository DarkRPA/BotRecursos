"""Formato de números, barras de progreso y textos para Discord. Funciones puras, sin red."""

from dataclasses import dataclass

from guild_resources_bot.domain.models import ProgressBarColor

# Las barras se dibujan con emojis de cuadrados de color: es la única forma de que el color
# se vea igual en escritorio, web y móvil (los bloques ANSI no funcionan en el móvil).
MATERIAL_PROGRESS_BAR_WIDTH: int = 8
TOTAL_PROGRESS_BAR_WIDTH: int = 10
EMPTY_SQUARE: str = "⬛"
ELLIPSIS: str = "…"


@dataclass(frozen=True, slots=True)
class ColorStyle:
    """Representación visual de un color de barra."""

    filled_square: str
    embed_colour_value: int


COLOR_STYLES: dict[ProgressBarColor, ColorStyle] = {
    ProgressBarColor.GREEN: ColorStyle(filled_square="🟩", embed_colour_value=0x57F287),
    ProgressBarColor.BLUE: ColorStyle(filled_square="🟦", embed_colour_value=0x3498DB),
    ProgressBarColor.RED: ColorStyle(filled_square="🟥", embed_colour_value=0xED4245),
    ProgressBarColor.YELLOW: ColorStyle(filled_square="🟨", embed_colour_value=0xFEE75C),
    ProgressBarColor.ORANGE: ColorStyle(filled_square="🟧", embed_colour_value=0xE67E22),
    ProgressBarColor.PURPLE: ColorStyle(filled_square="🟪", embed_colour_value=0x9B59B6),
    ProgressBarColor.BROWN: ColorStyle(filled_square="🟫", embed_colour_value=0xA0522D),
    ProgressBarColor.WHITE: ColorStyle(filled_square="⬜", embed_colour_value=0xFFFFFF),
}


def format_quantity(quantity: int) -> str:
    """Formatea un número con separador de miles español: 12500 -> "12.500"."""
    return f"{quantity:,}".replace(",", ".")


def format_percentage(ratio: float) -> str:
    """Convierte un ratio 0..1 en porcentaje entero. Nunca muestra 100 % si no está realmente completo."""
    percentage: int = int(ratio * 100)
    return f"{percentage}%"


def build_progress_bar(ratio: float, color: ProgressBarColor, width: int) -> str:
    """Dibuja una barra de progreso con cuadrados de color: 🟩🟩🟩⬛⬛⬛."""
    bounded_ratio: float = min(max(ratio, 0.0), 1.0)
    filled_squares: int = int(bounded_ratio * width)
    return COLOR_STYLES[color].filled_square * filled_squares + EMPTY_SQUARE * (width - filled_squares)


def format_progress_line(ratio: float, color: ProgressBarColor, width: int) -> str:
    """Barra de progreso con su porcentaje: "🟩🟩🟩⬛⬛⬛ 50%"."""
    return f"{build_progress_bar(ratio, color, width)} {format_percentage(ratio)}"


def get_color_preview(color: ProgressBarColor) -> str:
    """Muestra corta del color para listas desplegables: "🟩🟩🟩"."""
    return COLOR_STYLES[color].filled_square * 3


def truncate_text(text: str, max_length: int) -> str:
    """Recorta un texto a la longitud máxima que admite Discord, añadiendo "…" si se corta."""
    if len(text) <= max_length:
        return text
    return text[: max_length - len(ELLIPSIS)] + ELLIPSIS


def join_lines_within_limit(lines: list[str], max_length: int, overflow_template: str) -> str:
    """Une líneas sin superar el límite de caracteres; si no caben todas, añade un aviso al final.

    Args:
        lines: Líneas a mostrar en orden.
        max_length: Límite total de caracteres (ej. 4096 en la descripción de un embed).
        overflow_template: Texto con `{hidden_count}` para indicar cuántas líneas no se muestran.
    """
    visible_lines: list[str] = []
    used_length: int = 0
    reserved_length: int = len(overflow_template) + 10
    for line_index, line in enumerate(lines):
        line_length: int = len(line) + 1
        if used_length + line_length + reserved_length > max_length:
            hidden_count: int = len(lines) - line_index
            visible_lines.append(overflow_template.format(hidden_count=hidden_count))
            break
        visible_lines.append(line)
        used_length += line_length
    return "\n".join(visible_lines)
