"""Forum category label -> download target (Sonarr / Radarr / none) mapping.

Rules are editable in Settings > Categories. Patterns are simple globs where
`*` matches any text; they are compared accent- and case-insensitively against
the whole forum label. Regular expressions are deliberately not accepted, so a
user-edited rule can never cause catastrophic backtracking.
"""

import unicodedata
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.validation import check_field

CategoryTarget = Literal["sonarr", "radarr", "none"]


class CategoryRule(BaseModel):
    """One forum mapping rule: a label glob and the download target it selects."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pattern: str = Field(min_length=1, max_length=300)
    target: CategoryTarget
    nzbget_category: str | None = Field(default=None, max_length=300)
    """Explicit NZBGet category; None means the configured Sonarr/Radarr name."""

    @field_validator("pattern")
    @classmethod
    def _pattern_valid(cls, value: str) -> str:
        check_field(value, "pattern")
        if not value.replace("*", "").strip():
            raise ValueError("pattern must contain text besides '*'")
        return value

    @field_validator("nzbget_category")
    @classmethod
    def _category_valid(cls, value: str | None) -> str | None:
        return None if value is None else check_field(value, "nzbget_category")


# Forum category labels are paths such as « Vidéos >> Séries VF »: the keyword
# can appear anywhere, hence the leading `*` (rule R5.1).
DEFAULT_RULES: tuple[CategoryRule, ...] = (
    CategoryRule(pattern="*Séries*", target="sonarr"),
    CategoryRule(pattern="*Films*", target="radarr"),
)


def fold_label(text: str) -> str:
    """Normalize a label for comparison: no accents, casefolded, single spaces."""
    decomposed = unicodedata.normalize("NFD", text)
    without_marks = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return " ".join(without_marks.casefold().split())


def glob_match(pattern: str, text: str) -> bool:
    """Match `text` against a `*` glob in linear-ish time, without regex.

    Classic two-pointer wildcard matching: on mismatch, backtrack only to the
    last `*` seen, so the cost stays O(len(pattern) * len(text)) at worst.
    """
    p_idx = t_idx = 0
    star_idx, star_t_idx = -1, 0
    while t_idx < len(text):
        if p_idx < len(pattern) and pattern[p_idx] == "*":
            star_idx, star_t_idx = p_idx, t_idx
            p_idx += 1
        elif p_idx < len(pattern) and pattern[p_idx] == text[t_idx]:
            p_idx += 1
            t_idx += 1
        elif star_idx != -1:
            p_idx = star_idx + 1
            star_t_idx += 1
            t_idx = star_t_idx
        else:
            return False
    while p_idx < len(pattern) and pattern[p_idx] == "*":
        p_idx += 1
    return p_idx == len(pattern)


def match_rule(
    label: str, rules: tuple[CategoryRule, ...] | list[CategoryRule]
) -> CategoryRule | None:
    """Return the first rule whose pattern matches the whole forum label.

    An unknown label yields None: the category is left unresolved for the user
    to choose, never invented.
    """
    folded = fold_label(label)
    if not folded:
        return None
    for rule in rules:
        if glob_match(fold_label(rule.pattern), folded):
            return rule
    return None


def resolve_nzbget_category(
    target: CategoryTarget,
    sonarr_category: str,
    radarr_category: str,
    rule: CategoryRule | None = None,
) -> str | None:
    """NZBGet category name for a target; None means "send without category".

    A rule's explicit NZBGet category wins over the configured default name.
    """
    if target == "none":
        return None
    if rule is not None and rule.target == target and rule.nzbget_category:
        return rule.nzbget_category
    name = sonarr_category if target == "sonarr" else radarr_category
    return name or None
