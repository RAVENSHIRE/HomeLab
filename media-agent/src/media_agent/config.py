"""Settings, read from environment variables and an optional env file."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# First existing file wins. Variables already set in the environment are never overridden.
DEFAULT_ENV_FILES = (
    Path(".env"),
    Path.home() / ".config" / "media-agent.env",
    Path("/etc/media-agent.env"),
)

EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")


class ConfigError(RuntimeError):
    pass


def load_env_file(path: Path) -> None:
    """Load KEY=VALUE lines into os.environ without overriding variables that are already set."""
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip().removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


def _csv(value: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in value.split(",") if part.strip())


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass(frozen=True)
class Settings:
    model: str
    effort: str
    tmdb_read_token: str | None
    tmdb_api_key: str | None
    tmdb_language: str
    watch_region: str
    movies_dir: Path
    videos_dir: Path
    temp_dir: Path
    allowed_domains: tuple[str, ...]
    allowed_channels: tuple[str, ...]
    jellyfin_url: str | None
    jellyfin_api_key: str | None

    @classmethod
    def from_env(cls, env_file: Path | None = None) -> Settings:
        if env_file is not None:
            if not env_file.is_file():
                raise ConfigError(f"Config file not found: {env_file}")
            load_env_file(env_file)
        else:
            for candidate in DEFAULT_ENV_FILES:
                if candidate.is_file():
                    load_env_file(candidate)
                    break

        effort = _env("CLAUDE_EFFORT", "medium").lower()
        if effort not in EFFORT_LEVELS:
            raise ConfigError(f"CLAUDE_EFFORT must be one of {', '.join(EFFORT_LEVELS)}, not {effort!r}")

        settings = cls(
            model=_env("CLAUDE_MODEL", "claude-opus-5-5"),
            effort=effort,
            tmdb_read_token=_env("TMDB_READ_TOKEN") or None,
            tmdb_api_key=_env("TMDB_API_KEY") or None,
            tmdb_language=_env("TMDB_LANGUAGE", "en-US"),
            watch_region=_env("WATCH_REGION", "US").upper(),
            movies_dir=Path(_env("MOVIES_DIR", "/mnt/manscave/media/Movies")),
            videos_dir=Path(_env("VIDEOS_DIR", "/mnt/manscave/media/Videos")),
            temp_dir=Path(_env("DOWNLOAD_TEMP_DIR", "/var/tmp/media-agent")),
            allowed_domains=tuple(
                d.lower() for d in _csv(_env("DOWNLOAD_ALLOWED_DOMAINS", "youtube.com,youtu.be,archive.org,vimeo.com"))
            ),
            allowed_channels=_csv(_env("DOWNLOAD_ALLOWED_CHANNELS")),
            jellyfin_url=_env("JELLYFIN_URL").rstrip("/") or None,
            jellyfin_api_key=_env("JELLYFIN_API_KEY") or None,
        )
        if not (settings.tmdb_read_token or settings.tmdb_api_key):
            raise ConfigError("Set TMDB_READ_TOKEN or TMDB_API_KEY (free at themoviedb.org -> Settings -> API).")
        return settings
