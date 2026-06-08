"""Validation and normalization helpers that keep writes Prisma-compatible.

MAKID is a Prisma + SQLite app. Values written outside the app must match the
formats Prisma produces, or the data drifts (the classic symptom is a tag
timestamp stored as ``2026-06-08 17:30:20`` instead of ISO-8601).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

# --- Musical keys -----------------------------------------------------------
# MAKID's key dropdown is a fixed 24-value set: 12 major roots (bare letter)
# and the same 12 roots + "m" for minor. No modes / dim / maj suffixes.
_KEY_ROOTS = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
VALID_KEYS: tuple[str, ...] = tuple(_KEY_ROOTS + [r + "m" for r in _KEY_ROOTS])

# Enharmonic / extended-notation aliases → MAKID's canonical 24 values.
# Maps a normalized (lowercased, suffix-stripped where relevant) form.
_ENHARMONIC = {
    "db": "C#", "d#": "Eb", "gb": "F#", "g#": "Ab", "a#": "Bb",
    "dbm": "C#m", "d#m": "Ebm", "gbm": "F#m", "g#m": "Abm", "a#m": "Bbm",
}

# Project field enums observed in the live schema.
VALID_TIERS: tuple[str, ...] = ("S", "A", "B", "C", "D", "F")
VALID_PROGRESS: tuple[str, ...] = (
    "IDEATION",
    "IN_PROGRESS",
    "NEEDS_REVISION",
    "FINAL_TOUCHES",
    "COMPLETED",
    "ABANDONED",
)

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def iso_now() -> str:
    """ISO-8601 UTC timestamp with milliseconds, matching Prisma's format.

    Example: ``2026-06-08T17:33:25.000+00:00``.
    """
    now = datetime.now(UTC)
    millis = now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}"
    return millis + "+00:00"


def normalize_genre(name: str) -> str:
    """Genres are stored lowercased and trimmed (e.g. ``drum & bass``)."""
    cleaned = " ".join(name.strip().split())
    if not cleaned:
        raise ValueError("Genre name cannot be empty.")
    return cleaned.lower()


def normalize_tag(name: str) -> str:
    """Tags are stored Capitalized (first letter upper, rest preserved)."""
    cleaned = " ".join(name.strip().split())
    if not cleaned:
        raise ValueError("Tag name cannot be empty.")
    return cleaned[0].upper() + cleaned[1:]


def normalize_status(name: str) -> str:
    """Statuses are free-form in MAKID; only trim surrounding whitespace."""
    cleaned = " ".join(name.strip().split())
    if not cleaned:
        raise ValueError("Status name cannot be empty.")
    return cleaned


def validate_color(color: str) -> str:
    """Validate/normalize a ``#RRGGBB`` hex color; returns uppercase form."""
    cleaned = color.strip()
    if not cleaned.startswith("#"):
        cleaned = "#" + cleaned
    if not _HEX_RE.match(cleaned):
        raise ValueError(
            f"Invalid color {color!r}; expected #RRGGBB hex (e.g. #6495ED)."
        )
    return "#" + cleaned[1:].upper()


def suggest_key(value: str) -> str | None:
    """Best-effort mapping of free notation to a valid MAKID key, else None.

    Handles enharmonics (Db→C#), explicit major/minor words, and the common
    ``maj``/``min`` suffixes. Modes (mixolydian, dorian, ...) and diminished
    are intentionally NOT guessed — the caller should flag those for the ear.
    """
    raw = value.strip()
    if raw in VALID_KEYS:
        return raw
    low = raw.lower().replace(" ", "")
    minor = False
    for suffix in ("minor", "min", "m"):
        if low.endswith(suffix) and low != suffix:
            low = low[: -len(suffix)]
            minor = True
            break
    else:
        for suffix in ("major", "maj"):
            if low.endswith(suffix):
                low = low[: -len(suffix)]
                break
    root = low + ("m" if minor else "")
    if root in _ENHARMONIC:
        return _ENHARMONIC[root]
    candidate = (low[0].upper() + low[1:]) if low else ""
    candidate += "m" if minor else ""
    return candidate if candidate in VALID_KEYS else None


def validate_key(value: str) -> str:
    """Return a valid MAKID key or raise with a suggestion."""
    if value in VALID_KEYS:
        return value
    suggestion = suggest_key(value)
    hint = f" Did you mean {suggestion!r}?" if suggestion else ""
    raise ValueError(
        f"Invalid key {value!r}. Must be one of MAKID's 24 values "
        f"(C..B major, Cm..Bm minor).{hint}"
    )


def validate_tier(value: str) -> str:
    upper = value.strip().upper()
    if upper not in VALID_TIERS:
        raise ValueError(f"Invalid tier {value!r}; must be one of {', '.join(VALID_TIERS)}.")
    return upper


def validate_progress(value: str) -> str:
    upper = value.strip().upper()
    if upper not in VALID_PROGRESS:
        raise ValueError(
            f"Invalid progress {value!r}; must be one of {', '.join(VALID_PROGRESS)}."
        )
    return upper
