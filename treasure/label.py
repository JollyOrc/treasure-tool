"""US-1 | AC-4: draws a label, 29 x 12 mm at 203 dpi."""
import functools
import pathlib
import re
import secrets

import segno
from PIL import Image, ImageDraw, ImageFont
from segno import consts

WIDTH, HEIGHT = 232, 96
DOT = 3                      # printer dots per QR square
SMALL, LARGE = 25, 29         # squares of the two QR sizes
SHORT_BASE, LONG_BASE = 18, 34  # longest address for each
# The print lands about 7 dots too far left on the paper (trial, 2026-12-25).
LEFT, TOP, BOTTOM = 16, 2, HEIGHT - 2
MAX_SIZE, MIN_SIZE = 60, 17  # dots; 17 is 6 pt
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
FONT = str(pathlib.Path(__file__).with_name("fonts") / "Gelasio-Bold.ttf")


def new_code() -> str:
    """Ten characters that cannot be guessed (50 bits)."""
    return "".join(secrets.choice(ALPHABET) for _ in range(10))


def squares(base: str) -> int:
    """US-4 | AC-3: a longer address needs a larger QR code."""
    return SMALL if len(base) <= SHORT_BASE else LARGE


def code_x(base: str) -> int:
    return WIDTH - squares(base) * DOT - 6


@functools.cache
def _font(size):
    return ImageFont.truetype(FONT, size)


_ruler = ImageDraw.Draw(Image.new("1", (1, 1)))
_ruler.fontmode = "1"


@functools.lru_cache(4096)
def fit(text: str, base: str = ""):
    """Largest size at which the text fits: (size, wrapped text, box) or None."""
    room = code_x(base) - 4 * DOT - LEFT
    for size in range(MAX_SIZE, MIN_SIZE - 1, -1):
        font, lines = _font(size), []
        for word in text.split():
            longer = f"{lines[-1]} {word}" if lines else word
            if lines and _ruler.textlength(longer, font=font) <= room:
                lines[-1] = longer
            else:
                lines.append(word)
        block = "\n".join(lines)
        box = _ruler.multiline_textbbox((0, 0), block, font=font, spacing=2)
        if box[2] - box[0] <= room and box[3] - box[1] <= BOTTOM - TOP:
            return size, block, box
    return None


@functools.cache
def _printable(char: str) -> bool:
    if char.isspace():
        return True
    mask, missing = (_font(40).getmask(c) for c in (char, "\U0010fffe"))
    return (mask.size, bytes(mask)) != (missing.size, bytes(missing))


def problem(text: str, base: str = ""):
    """Why this text cannot be a label, or None."""
    bad = [c for c in text if not _printable(c)]
    if bad:
        return f"“{text}” has a character the label cannot show: {bad[0]}"
    return None if fit(text, base) else f"“{text}” is too long for the label"


def check_address(base: str):
    """Raises ValueError if labels with this address could not be printed."""
    if not re.fullmatch(r"https?://[a-z0-9.-]+(:\d+)?/([\w.~-]+/)*", base, re.A):
        raise ValueError(f"The address must look like https://example.org/t/, with the server in small letters: {base}")
    if len(base) > LONG_BASE:
        raise ValueError(f"The address has {len(base)} characters; the label has room for {LONG_BASE}: {base}")


def draw(text: str, url: str) -> Image.Image:
    """Assumes problem(text, base) is None and url ends in a code from new_code().

    The address stays in small letters: phones do not recognise "HTTPS://".
    """
    base, code = url[:-10], url[-10:]
    qr = segno.make([(base, consts.MODE_BYTE), (code, consts.MODE_ALPHANUMERIC)],
                    error="m", version=2 if squares(base) == SMALL else 3, micro=False)
    image = Image.new("1", (WIDTH, HEIGHT), 1)
    pen = ImageDraw.Draw(image)
    pen.fontmode = "1"
    left, top = code_x(base), (HEIGHT - squares(base) * DOT) // 2
    for y, row in enumerate(qr.matrix):
        for x, dark in enumerate(row):
            if dark:
                px, py = left + x * DOT, top + y * DOT
                pen.rectangle([px, py, px + DOT - 1, py + DOT - 1], fill=0)
    size, block, box = fit(text, base)
    y = (HEIGHT - (box[3] - box[1])) // 2 - box[1]
    pen.multiline_text((LEFT - box[0], y), block, font=_font(size), spacing=2, fill=0)
    return image
