"""Common parser for pasted forum text and OCR output.

Priority (see docs/domain/rules.md):
1. a valid NZBLNK URI wins over labels for the fields it carries;
2. otherwise forum labels ("Release :", "Groupe(s) :", ...) are recognized,
   accent- and case-insensitively, and their values extracted.

The parser never outputs a password: NZBLNK `p` is ignored and password labels
only terminate the previous value (the reference password is read apart, by
`app/password_label.py` and `app/nzblnk.py`; ADR 0017).
Ambiguous values stay unresolved (None) instead of being guessed; the user reviews
everything before launching.
"""

from datetime import date, datetime

from app.categories import CategoryRule, match_rule
from app.exclusions import ExclusionSet
from app.groups import extract_groups, groups_only_line
from app.label_defaults import IGNORED_LABELS as IGNORED_LABELS
from app.label_defaults import LABELS as LABELS
from app.label_defaults import PASSWORD_KEY
from app.label_defaults import fold_text as fold_text
from app.label_matcher import IGNORED_KEY, Segment, matcher_for, preferred_segment
from app.nzblnk import NzblnkError, find_nzblnk, parse_nzblnk
from app.parse_settings import (
    ExclusionSettings,
    LabelSettings,
    default_labels,
)
from app.schemas import EmptiedField, ParsedFields, ParseSource, ParseWarning
from app.search_window import (
    estimate_post_day,
    floor_to_minute,
    format_post_day,
    is_future_day,
    is_future_timestamp,
    parse_post_age,
    parse_post_date,
    timestamp_matches_day,
    timestamp_utc_day,
)
from app.validation import MAX_FIELD_LENGTH, has_control_chars
from app.value_edges import strip_artifacts as _strip_artifacts

_EXCLUDABLE_VALUES: dict[str, EmptiedField] = {
    "subject": "subject",
    "release": "title",
    "category": "category_label",
}
"""Label keys whose value the exclusions apply to, with the name of the resulting field."""


def _single_line_value(raw: str) -> str | None:
    """First non-empty cleaned piece of a value, or None if empty or invalid.

    A value is cut at line breaks and at tabs (R3.3): text copied from a forum table
    puts each cell after a tab, so the cell following the label is the value.
    """
    for line in raw.splitlines():
        for piece in line.split("\t"):
            cleaned = _strip_artifacts(piece)
            if cleaned:
                if len(cleaned) > MAX_FIELD_LENGTH or has_control_chars(cleaned):
                    return None
                return cleaned
    return None


def _has_content(raw: str) -> bool:
    """True when a raw value holds something once artifacts are stripped (R3.20)."""
    return any(_strip_artifacts(piece) for line in raw.splitlines() for piece in line.split("\t"))


def _orphan_group_lines(segments: list[Segment], index: int) -> list[str]:
    """Group lines OCR placed just before the winning `Groupe(s)` label, without a label.

    `index` is the position of that label in `segments`. On forums the « Groupes : » label
    is vertically centred between several group lines, so Tesseract emits the first group on
    its own line *before* the label, where it ends up as an extra line of the previous simple
    field (dropped by R3.3). Rule R3.9: the lines directly preceding the label that contain only
    valid group names are given back to the groups. The first line of the
    previous field (its value), ignored labels and the password label are never used.
    """
    if index == 0:
        return []
    previous = segments[index - 1]
    if previous.key in ("groups", IGNORED_KEY, PASSWORD_KEY):
        return []
    lines = previous.value.splitlines()
    first = next((i for i, line in enumerate(lines) if _strip_artifacts(line)), None)
    if first is None:
        return []
    orphans: list[str] = []
    for line in reversed(lines[first + 1 :]):
        if not line.strip():
            continue
        if groups_only_line(line) is None:
            break
        orphans.insert(0, line)
    return orphans


OCR_AMBIGUOUS_CHARACTERS = frozenset("IiLl0Oo")
"""Uppercase and lowercase i and L (I/l are identical in the sans-serif fonts of forums,
and OCR confuses I with i and l with L), zero, uppercase O and lowercase o (often confused
by OCR): the user checks them (R3.11).
The digit 1 is not flagged."""


def flag_ocr_ambiguities(fields: ParsedFields) -> ParsedFields:
    """Warn when a subject read by OCR contains I, i, l, L, 0, O or o (rule R3.11).

    The subject is the exact header searched on Usenet: one wrong character
    finds nothing. Only screenshots are concerned; pasted text is exact.
    """
    subject = fields.subject
    if subject is None or not OCR_AMBIGUOUS_CHARACTERS.intersection(subject):
        return fields
    if "subject_ambiguous_characters" in fields.warnings:
        return fields
    return fields.model_copy(
        update={"warnings": [*fields.warnings, "subject_ambiguous_characters"]}
    )


def parse_source(
    text: str,
    now: datetime,
    rules: tuple[CategoryRule, ...] | list[CategoryRule],
    labels: LabelSettings | None = None,
    exclusions: ExclusionSettings | None = None,
) -> ParsedFields:
    """Extract form fields from forum text or OCR output.

    `now` anchors post age estimation; `rules` maps forum categories to targets; `labels`
    are the forum labels to recognise (default: the built-in ones, ADR 0017); `exclusions`
    are removed from the extracted subject, release, title, groups and category (ADR 0016),
    never from the password, the dates or the NZBLNK values.
    Every field may stay None: the form remains fully editable.
    """
    warnings: list[ParseWarning] = []
    raw: dict[str, str] = {}
    segments = matcher_for((labels or default_labels()).cache_key()).segments(text)
    winners: dict[str, int] = {}
    for key in dict.fromkeys(segment.key for segment in segments):
        if key in (IGNORED_KEY, PASSWORD_KEY):
            continue
        winner = preferred_segment(segments, key, _has_content)
        if winner is not None:
            winners[key] = winner
            raw[key] = segments[winner].value

    values: dict[str, str | None] = {
        key: _single_line_value(value) for key, value in raw.items() if key != "groups"
    }
    for key, value in raw.items():
        if key != "groups" and values[key] is None and _strip_artifacts(value):
            warnings.append("field_invalid")

    excluder = ExclusionSet(exclusions)
    emptied: list[EmptiedField] = []
    for key, name in _EXCLUDABLE_VALUES.items():
        current = values.get(key)
        if excluder and current is not None:
            values[key] = excluder.clean(current)
            if values[key] is None:
                emptied.append(name)

    groups: list[str] = []
    if "groups" in raw:
        orphans = _orphan_group_lines(segments, winners["groups"])
        groups, rejected = extract_groups("\n".join([*orphans, raw["groups"]]))
        if rejected:
            warnings.append("groups_partially_invalid")
        if excluder and groups:
            groups = excluder.clean_groups(groups)
            if not groups:
                emptied.append("groups")

    subject = values.get("subject")
    title = values.get("release")
    # Post day priority: NZBLNK `d` (below) > explicit date label > deduced from age.
    post_age = values.get("post_age")
    # Post time priority: NZBLNK unix `d` (exact) > date label with a time > age (estimate).
    post_day: date | None = None
    age_timestamp: int | None = None
    post_time: str | None = None
    exact_timestamp: int | None = None
    if post_age is not None:
        age = parse_post_age(post_age)
        if age is None:
            warnings.append("post_age_invalid")
        else:
            post_day = estimate_post_day(now, age)
            age_timestamp = floor_to_minute(now - age)

    if (raw_date := values.get("post_date")) is not None:
        parsed_date = parse_post_date(raw_date)
        if parsed_date is None:
            warnings.append("post_date_invalid")
        elif parsed_date.zoned:
            # An explicit time zone makes the value an exact instant, like an NZBLNK one.
            instant = int(parsed_date.value.timestamp())
            if is_future_timestamp(instant, now):
                warnings.append("post_date_in_future")
            else:
                post_day = timestamp_utc_day(instant)
                exact_timestamp = instant
        elif is_future_day(parsed_date.value.date(), now):
            warnings.append("post_date_in_future")
        else:
            post_day = parsed_date.value.date()
            if parsed_date.has_time:
                post_time = parsed_date.value.strftime("%H:%M")

    source: ParseSource = "labels" if raw else "none"
    if (query := find_nzblnk(text)) is not None:
        try:
            link = parse_nzblnk(query)
        except NzblnkError:
            warnings.append("nzblnk_invalid")
        else:
            source = "nzblnk"
            subject, title = link.subject, link.title
            groups = link.groups or groups
            emptied = [
                name
                for name in emptied
                if name not in ("subject", "title") and not (name == "groups" and link.groups)
            ]
            if link.post_date is not None:
                if is_future_day(link.post_date.value.date(), now):
                    warnings.append("post_date_in_future")
                else:
                    link_day = link.post_date.value.date()
                    if link_day != post_day:
                        post_time = None  # the label's time belongs to another day
                        exact_timestamp = None
                    post_day = link_day
                    if link.post_timestamp is not None and is_future_timestamp(
                        link.post_timestamp, now
                    ):
                        warnings.append("post_date_in_future")
                    else:
                        exact_timestamp = link.post_timestamp

    post_timestamp: int | None = None
    if exact_timestamp is not None:
        post_timestamp, post_time = exact_timestamp, None
        post_day = timestamp_utc_day(exact_timestamp)
    elif (
        post_time is None
        and age_timestamp is not None
        and post_day is not None
        and timestamp_matches_day(age_timestamp, post_day)
    ):
        # A date label without time (or an NZBLNK day) keeps its day; the age only adds
        # the time, and only if it is consistent with that day.
        post_timestamp = age_timestamp
        warnings.append("post_time_from_age")

    if emptied:
        warnings.append("field_emptied_by_exclusions")

    category_label = values.get("category")
    category_target = None
    if category_label is not None:
        rule = match_rule(category_label, rules)
        if rule is None:
            warnings.append("category_unresolved")
        else:
            category_target = rule.target

    return ParsedFields(
        subject=subject,
        title=title if title is not None else subject,
        groups=groups,
        poster=values.get("poster"),
        post_age=post_age,
        post_date=format_post_day(post_day) if post_day is not None else None,
        post_timestamp=post_timestamp,
        post_time=post_time,
        category_label=category_label,
        category_target=category_target,
        languages=values.get("languages"),
        source=source,
        warnings=list(dict.fromkeys(warnings)),
        emptied_fields=emptied,
    )
