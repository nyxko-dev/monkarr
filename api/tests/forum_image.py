"""Synthetic, fictional forum screenshot reproducing a dark-theme forum layout.

Light text on a dark background, small font, coloured labels and a "Groupes :"
label vertically centred between two group lines: the conditions in which
Tesseract misreads real screenshots. Every value is fictional; labels are
written without accents because the bundled Pillow font has no accented glyphs
(the parser ignores accents anyway).
"""

import io

from PIL import Image, ImageDraw, ImageFont

BACKGROUND = (22, 27, 34)
LABEL = (90, 160, 230)
VALUE = (225, 228, 232)
FONT_SIZE = 11
LINE_HEIGHT = 18

FICTIONAL_SUBJECT = "k93FictifSujetAbCdEf"
FICTIONAL_RELEASE = "La.Fable.Lunaire.S01E01.FICTIF.1080p.WEB.H265-EXEMPLE"
FICTIONAL_GROUPS = ("alt.binaries.fictif", "alt.binaries.exemple")

_LINES: tuple[tuple[str, str], ...] = (
    ("Titre : ", "La Fable Lunaire S01 E01 (2026)"),
    ("Release : ", FICTIONAL_RELEASE),
    ("Nom a chercher dans les groupes : ", FICTIONAL_SUBJECT),
    ("Categorie : ", "Videos >> Series VF"),
    ("Posteur : ", "poster@example.invalid"),
    ("Age du post : ", "41 jours, 07h00m"),
)


def dark_forum_screenshot() -> bytes:
    """PNG bytes of the synthetic screenshot (about the size of a real capture)."""
    width = 440
    height = LINE_HEIGHT * (len(_LINES) + 2) + 16
    image = Image.new("RGBA", (width, height), BACKGROUND)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=FONT_SIZE)
    y = 8
    for label, value in _LINES:
        draw.text((8, y), label, fill=LABEL, font=font)
        draw.text((8 + draw.textlength(label, font=font), y), value, fill=VALUE, font=font)
        y += LINE_HEIGHT
    # Two group lines, the label vertically centred between them (as on the forum).
    label = "Groupes : "
    offset = 8 + draw.textlength(label, font=font)
    draw.text((8, y + LINE_HEIGHT // 2), label, fill=LABEL, font=font)
    for index, group in enumerate(FICTIONAL_GROUPS):
        draw.text((offset, y + index * LINE_HEIGHT), group, fill=VALUE, font=font)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()
