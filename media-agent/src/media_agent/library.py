"""What is already on MANSCAVE? Scans the Movies folder (Jellyfin layout)."""

from __future__ import annotations

import difflib
import os
import re
from dataclasses import dataclass
from pathlib import Path

from .names import normalize_title

VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".m4v", ".mov", ".webm", ".ts", ".iso"}

# "Title (2005)", "Title (2005) [tmdbid-10060]", "Title (2005) [tmdbid=10060] - 1080p"
_NAME_RE = re.compile(
    r"^(?P<title>.+?)\s*\((?P<year>\d{4})\)(?:.*?\[tmdbid[-=](?P<tmdb>\d+)\])?",
    re.IGNORECASE,
)


class LibraryError(RuntimeError):
    pass


@dataclass(frozen=True)
class LibraryItem:
    title: str
    year: int | None
    tmdb_id: int | None
    path: Path

    @property
    def key(self) -> str:
        return normalize_title(self.title)


def parse_name(name: str) -> tuple[str, int | None, int | None]:
    match = _NAME_RE.match(name)
    if not match:
        return name.strip(), None, None
    tmdb = match.group("tmdb")
    return match.group("title").strip(), int(match.group("year")), int(tmdb) if tmdb else None


def scan(movies_dir: Path) -> list[LibraryItem]:
    """Top-level folders (and loose video files) in the Movies directory."""
    if not movies_dir.is_dir():
        raise LibraryError(
            f"Movies folder {movies_dir} not found. Is MANSCAVE mounted? (check MOVIES_DIR and the LXC mount point)"
        )
    items = []
    with os.scandir(movies_dir) as entries:
        for entry in entries:
            if entry.name.startswith("."):
                continue
            path = Path(entry.path)
            if entry.is_dir():
                name = entry.name
            elif path.suffix.lower() in VIDEO_EXTENSIONS:
                name = path.stem
            else:
                continue
            title, year, tmdb_id = parse_name(name)
            items.append(LibraryItem(title, year, tmdb_id, path))
    return items


def check(movies_dir: Path, wanted: list[dict]) -> list[dict]:
    """For each {title, year?, tmdb_id?}, say whether it is on MANSCAVE (and list near misses)."""
    items = scan(movies_dir)
    by_key: dict[str, list[LibraryItem]] = {}
    by_tmdb: dict[int, LibraryItem] = {}
    for item in items:
        by_key.setdefault(item.key, []).append(item)
        if item.tmdb_id:
            by_tmdb[item.tmdb_id] = item

    results = []
    for want in wanted:
        title = str(want.get("title", "")).strip()
        year = want.get("year")
        tmdb_id = want.get("tmdb_id")
        entry: dict = {"title": title, "year": year}

        hit = by_tmdb.get(tmdb_id) if tmdb_id else None
        if hit is None:
            same_title = by_key.get(normalize_title(title), [])
            hit = next((i for i in same_title if year is None or i.year is None or i.year == year), None)

        if hit is not None:
            entry.update(in_library=True, path=str(hit.path))
        else:
            entry["in_library"] = False
            close = difflib.get_close_matches(normalize_title(title), list(by_key), n=3, cutoff=0.85)
            if close:
                entry["similar_in_library"] = [
                    f"{i.title} ({i.year})" if i.year else i.title for key in close for i in by_key[key]
                ]
        results.append(entry)
    return results
