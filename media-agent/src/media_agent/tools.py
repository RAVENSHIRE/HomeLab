"""Tool definitions for Claude and the code that runs them."""

from __future__ import annotations

import json
import logging
from typing import Any

from . import jellyfin, library
from .config import Settings
from .downloader import Downloader, DownloadFailed, DownloadRefused
from .library import LibraryError
from .tmdb import TMDB, TMDBError

log = logging.getLogger(__name__)

_OPTIONAL_YEAR = {"type": "integer", "description": "Release year, if known (helps pick the right movie)."}

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "find_similar",
        "description": (
            "Find movies similar to a given movie, using TMDB recommendations and similar-movie data. "
            "Returns the movie TMDB matched (check it is the one the user meant; other_matches lists "
            "alternatives), plus up to 20 candidates with tmdb_id, year, genres, rating and a short overview."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Movie title as the user wrote it."},
                "year": _OPTIONAL_YEAR,
            },
            "required": ["title"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "search_movies",
        "description": "Look up movies on TMDB by title, to get their tmdb_id, year, genres and overview.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Title to search for."},
                "year": _OPTIONAL_YEAR,
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "where_to_watch",
        "description": (
            "Where a movie can legally be streamed, rented or bought in a country (JustWatch data via TMDB). "
            "Use this whenever the user wants to watch a commercial film."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "tmdb_id": {"type": "integer", "description": "TMDB id from find_similar or search_movies."},
                "region": {
                    "type": "string",
                    "description": "Two-letter country code (DE, CH, AT, US, ...). Omit to use the user's default.",
                },
            },
            "required": ["tmdb_id"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "in_library",
        "description": (
            "Check which movies are already on MANSCAVE (the home NAS). Pass every movie you are about to "
            "recommend in one call."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "movies": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "year": {"type": "integer"},
                            "tmdb_id": {"type": "integer"},
                        },
                        "required": ["title"],
                        "additionalProperties": False,
                    },
                }
            },
            "required": ["movies"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "download_video",
        "description": (
            "Save ONE video from a URL the user gave you to MANSCAVE as MP4. The tool itself only accepts "
            "Creative Commons or public-domain videos, or videos from the user's own allow-listed channels, "
            "and asks the user to confirm. Never look for, guess or construct URLs of commercial films; "
            "for those use where_to_watch. Set movie_title/year/tmdb_id only for a feature film "
            "(it is then filed under Movies for Jellyfin); leave them out for other videos."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "The exact video URL the user provided."},
                "movie_title": {"type": "string", "description": "Film title for the Movies folder."},
                "year": {"type": "integer", "description": "Film release year."},
                "tmdb_id": {"type": "integer", "description": "TMDB id of the film."},
            },
            "required": ["url"],
            "additionalProperties": False,
        },
        "strict": True,
    },
]


class ToolInputError(ValueError):
    pass


def _get_str(data: dict, key: str, required: bool = False) -> str | None:
    value = data.get(key)
    if value is None:
        if required:
            raise ToolInputError(f"'{key}' is required")
        return None
    if not isinstance(value, str) or (required and not value.strip()):
        raise ToolInputError(f"'{key}' must be a non-empty string")
    return value.strip()


def _get_int(data: dict, key: str, required: bool = False) -> int | None:
    value = data.get(key)
    if value is None:
        if required:
            raise ToolInputError(f"'{key}' is required")
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ToolInputError(f"'{key}' must be an integer")
    return value


class Toolbox:
    def __init__(self, settings: Settings, tmdb: TMDB, downloader: Downloader) -> None:
        self.settings = settings
        self.tmdb = tmdb
        self.downloader = downloader

    def run(self, name: str, tool_input: Any) -> tuple[str, bool]:
        """Run a tool. Returns (result text, is_error)."""
        if not isinstance(tool_input, dict):
            return "Tool input must be a JSON object.", True
        handler = getattr(self, f"_tool_{name}", None)
        if handler is None:
            return f"Unknown tool: {name}", True
        log.info("tool %s %s", name, json.dumps(tool_input, ensure_ascii=False))
        try:
            result = handler(tool_input)
        except (ToolInputError, DownloadRefused, DownloadFailed, TMDBError, LibraryError) as err:
            return str(err), True
        except Exception as err:  # keep the conversation alive, but surface what broke
            log.exception("tool %s failed", name)
            return f"{type(err).__name__}: {err}", True
        return json.dumps(result, ensure_ascii=False), False

    def _tool_find_similar(self, data: dict) -> dict:
        return self.tmdb.find_similar(_get_str(data, "title", True), _get_int(data, "year"))

    def _tool_search_movies(self, data: dict) -> list[dict]:
        return self.tmdb.search(_get_str(data, "query", True), _get_int(data, "year"))

    def _tool_where_to_watch(self, data: dict) -> dict:
        region = _get_str(data, "region") or self.settings.watch_region
        if len(region) != 2 or not region.isalpha():
            raise ToolInputError("'region' must be a two-letter country code such as DE or US")
        return self.tmdb.watch_providers(_get_int(data, "tmdb_id", True), region)

    def _tool_in_library(self, data: dict) -> list[dict]:
        movies = data.get("movies")
        if not isinstance(movies, list) or not movies:
            raise ToolInputError("'movies' must be a non-empty list")
        wanted = [
            {"title": _get_str(m, "title", True), "year": _get_int(m, "year"), "tmdb_id": _get_int(m, "tmdb_id")}
            for m in movies
            if isinstance(m, dict)
        ]
        return library.check(self.settings.movies_dir, wanted)

    def _tool_download_video(self, data: dict) -> dict:
        result = self.downloader.download(
            _get_str(data, "url", True),
            movie_title=_get_str(data, "movie_title"),
            year=_get_int(data, "year"),
            tmdb_id=_get_int(data, "tmdb_id"),
        )
        if result.get("status") == "downloaded" and self.settings.jellyfin_url and self.settings.jellyfin_api_key:
            result["jellyfin"] = jellyfin.refresh_library(self.settings.jellyfin_url, self.settings.jellyfin_api_key)
        return result
