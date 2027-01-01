"""Default forum labels (ADR 0017) and the folding used to compare them.

The parser reads these defaults until the user saves other labels in the Settings.
"""

import unicodedata

PASSWORD_KEY = "password"  # noqa: S105
"""Canonical key of the password labels: read only into the reference password (ADR 0017)."""

PASSWORD_LABELS: tuple[str, ...] = ("Mot de passe", "Mot-de-passe", "MDP", "Password", "Pass")
"""Default password labels. Before ADR 0017 they were in `IGNORED_LABELS`: saved settings
without a `password` list get them moved out of their `ignored` list."""

# Canonical key -> label aliases. Aliases are folded (accents removed,
# lowercased) before matching, so accented and unaccented spellings both work.
LABELS: dict[str, tuple[str, ...]] = {
    "titre": ("Titre",),
    "release": ("Release", "Nom de la release"),
    "subject": (
        "Nom à chercher dans les groupes",
        "Nom à chercher dans le groupe",
        "Nom à rechercher dans les groupes",
        "Nom a chercher dans les groupes",
        "Nom à chercher",
        "Sujet",
        "Subject",
        "Header",
    ),
    "category": ("Catégorie", "Categorie", "Category"),
    "languages": ("Langues", "Langue", "Languages", "Language"),
    "poster": ("Posteur", "Poster", "Posté par", "Uploader"),
    "post_age": ("Âge du post", "Age du post", "Âge du poste", "Âge", "Post age"),
    "post_date": ("Date du post", "Date de post", "Posté le", "Date"),
    "groups": ("Groupe(s)", "Groupes", "Groupe", "Group(s)", "Groups", "Group"),
    "password": PASSWORD_LABELS,
}

# Labels whose values are never extracted. They only end the previous value,
# so that e.g. a size written in the forum text cannot leak into a field.
IGNORED_LABELS: tuple[str, ...] = (
    "Taille",
    "Size",
    "Lien",
    "Link",
    "Qualité",
    "Quality",
    "Format",
    "Codec",
    "Résolution",
    "Source",
    "Commentaire",
)


def _fold_char(ch: str) -> str:
    """Fold one character to its unaccented lowercase base, keeping length 1.

    A 1:1 mapping lets positions found in the folded text index the original.
    """
    base = unicodedata.normalize("NFD", ch)[0].lower()
    return base if len(base) == 1 else ch


def fold_text(text: str) -> str:
    """Accent-insensitive, lowercase copy of `text` with identical length."""
    return "".join(_fold_char(ch) for ch in text)
