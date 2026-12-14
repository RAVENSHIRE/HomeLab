"""Title normalization and safe file names for MANSCAVE / Jellyfin."""

from __future__ import annotations

import re
import unicodedata

_NON_ALNUM = re.compile(r"[^0-9a-z]+")
# Characters that break on SMB shares, Windows clients or the shell, plus control characters.
_UNSAFE = re.compile(r'[<>"/\\|?*\x00-\x1f\x7f]')


def normalize_title(title: str) -> str:
    """Comparable form of a title: no accents, case, punctuation or leading article."""
    text = unicodedata.normalize("NFKD", title)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.casefold().replace("&", " and ")
    text = _NON_ALNUM.sub(" ", text).strip()
    if text.startswith("the ") and len(text) > 4:
        text = text[4:]
    return text


def safe_component(name: str, max_len: int = 150, fallback: str = "Untitled") -> str:
    """One path component that is safe on NFS and SMB and can never escape its parent directory."""
    text = unicodedata.normalize("NFC", name).replace(":", " -")
    text = _UNSAFE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = text.lstrip(".").rstrip(". ")
    if len(text) > max_len:
        text = text[:max_len].rstrip(". ")
    return text or fallback


def movie_folder_name(title: str, year: int | None, tmdb_id: int | None = None) -> str:
    """Jellyfin naming: 'Title (Year) [tmdbid-123]'. The id makes Jellyfin match the right movie."""
    name = safe_component(title)
    if year:
        name += f" ({year})"
    if tmdb_id:
        name += f" [tmdbid-{tmdb_id}]"
    return name


def movie_file_stem(title: str, year: int | None) -> str:
    name = safe_component(title)
    return f"{name} ({year})" if year else name
