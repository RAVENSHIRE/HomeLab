"""yt-dlp wrapper that only saves videos you are allowed to keep.

A video is accepted only if ALL of these hold:
  * the URL is on an allowed site (DOWNLOAD_ALLOWED_DOMAINS), and
  * it is a single video (no playlists, channels or live streams), and
  * it carries a Creative Commons / public-domain license, or it comes from one of
    your own channels (DOWNLOAD_ALLOWED_CHANNELS).
The check runs in code, before anything is downloaded; the model cannot bypass it.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .names import movie_file_stem, movie_folder_name, safe_component

# Free-text licenses as yt-dlp reports them:
#   YouTube:     "Creative Commons Attribution license (reuse allowed)"
#   archive.org: "http://creativecommons.org/licenses/by/3.0/", ".../publicdomain/mark/1.0/"
#   Vimeo:       "by", "by-sa", "by-nc-nd", "cc0"
_OPEN_LICENSE_WORDS = ("creative commons", "creativecommons.org", "public domain", "publicdomain")
_CC_CODE = re.compile(r"^(?:cc[- ]?)?(?:by(?:-nc)?(?:-sa|-nd)?|cc0|zero|pd)$")


log = logging.getLogger(__name__)


class _YtDlpLogger:
    """Route yt-dlp's own output into logging instead of printing to the terminal."""

    def debug(self, msg: str) -> None:
        log.debug(msg)

    def info(self, msg: str) -> None:
        log.debug(msg)

    def warning(self, msg: str) -> None:
        log.info(msg)

    def error(self, msg: str) -> None:
        log.info(msg)  # also raised as DownloadError and reported to Claude


class DownloadRefused(Exception):
    """The URL or video does not meet the download rules."""


class DownloadFailed(Exception):
    """yt-dlp could not read or fetch the video (bad URL, removed video, network...)."""


def is_open_license(license_text: str | None) -> bool:
    if not license_text:
        return False
    text = license_text.strip().lower()
    return any(word in text for word in _OPEN_LICENSE_WORDS) or bool(_CC_CODE.match(text))


def check_domain(url: str, allowed_domains: tuple[str, ...]) -> None:
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise DownloadRefused(f"Not a web URL: {url!r}")
    host = parts.hostname.lower()
    if not any(host == d or host.endswith("." + d) for d in allowed_domains):
        raise DownloadRefused(
            f"{host} is not an allowed download site (allowed: {', '.join(allowed_domains)})."
        )


def check_policy(info: dict[str, Any], allowed_channels: tuple[str, ...]) -> str:
    """Return why the video may be saved, or raise DownloadRefused."""
    if info.get("_type") in ("playlist", "multi_video"):
        msg = "This URL is a playlist, channel or multi-file item. Give the URL of one single video."
        entries = info.get("entries")
        if isinstance(entries, list) and "archive.org" in str(info.get("webpage_url", "")):
            files = [e.get("display_id") for e in entries if isinstance(e, dict) and e.get("display_id")]
            if files:
                base = info["webpage_url"].rstrip("/")
                msg += " This archive.org item has these files; retry with one of: " + ", ".join(
                    f"{base}/{name}" for name in files[:10]
                )
        raise DownloadRefused(msg)

    if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming", "post_live"):
        raise DownloadRefused("Live streams are not saved.")

    owners = {str(v) for v in (info.get("channel_id"), info.get("uploader_id")) if v}
    if owners & set(allowed_channels):
        return "video from one of your allow-listed channels"

    license_text = info.get("license")
    if is_open_license(license_text):
        return f"open license: {license_text}"

    raise DownloadRefused(
        f"Not saved: the license is {license_text or 'not stated'!r}. Only Creative Commons or "
        "public-domain videos, or videos from your own channels (DOWNLOAD_ALLOWED_CHANNELS), are allowed. "
        "For commercial films use where_to_watch, or rip a disc you own."
    )


def _deno_runtime() -> dict[str, dict]:
    """Point yt-dlp at the deno binary from the `deno` pip package, if it is installed."""
    try:
        from deno import find_deno_bin

        return {"deno": {"path": find_deno_bin()}}
    except (ImportError, FileNotFoundError):
        return {"deno": {}}  # yt-dlp default: look for `deno` on PATH


def _format_duration(seconds: Any) -> str:
    if not isinstance(seconds, (int, float)) or seconds <= 0:
        return "unknown length"
    minutes, sec = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{sec:02d}" if hours else f"{minutes}:{sec:02d}"


class Downloader:
    def __init__(
        self,
        movies_dir: Path,
        videos_dir: Path,
        temp_dir: Path,
        allowed_domains: tuple[str, ...],
        allowed_channels: tuple[str, ...],
        confirm: Callable[[str], bool],
        ydl_class: Any = None,
    ) -> None:
        self.movies_dir = movies_dir
        self.videos_dir = videos_dir
        self.temp_dir = temp_dir
        self.allowed_domains = allowed_domains
        self.allowed_channels = allowed_channels
        self.confirm = confirm
        if ydl_class is None:
            from yt_dlp import YoutubeDL

            ydl_class = YoutubeDL
        self._ydl_class = ydl_class

    def _options(self, **extra: Any) -> dict[str, Any]:
        return {
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "noplaylist": True,
            "logger": _YtDlpLogger(),
            "js_runtimes": _deno_runtime(),
            **extra,
        }

    def _target(self, info: dict, movie_title: str | None, year: int | None, tmdb_id: int | None) -> tuple[Path, str]:
        if movie_title:
            root = self.movies_dir
            folder = root / movie_folder_name(movie_title, year, tmdb_id)
            stem = movie_file_stem(movie_title, year)
        else:
            root = self.videos_dir
            uploader = info.get("uploader") or info.get("channel") or "Unknown uploader"
            folder = root / safe_component(str(uploader))
            title = safe_component(str(info.get("title") or "video"), max_len=120)
            video_id = safe_component(str(info.get("id") or "id"), max_len=40)
            stem = f"{title} [{video_id}]"
        # Defense in depth: the folder must stay inside its root.
        if root.resolve() not in folder.resolve().parents:
            raise DownloadRefused("Refusing a target path outside the media folders.")
        return folder, stem

    def _extract(self, options: dict[str, Any], url: str, download: bool) -> Any:
        from yt_dlp.utils import DownloadError

        try:
            with self._ydl_class(options) as ydl:
                if download:
                    return ydl.extract_info(url, download=True)
                return ydl.extract_info(url, download=False, process=False)
        except DownloadError as err:
            message = str(err).removeprefix("ERROR: ").strip()
            raise DownloadFailed(message[:500]) from None

    def download(
        self,
        url: str,
        movie_title: str | None = None,
        year: int | None = None,
        tmdb_id: int | None = None,
    ) -> dict[str, Any]:
        check_domain(url, self.allowed_domains)

        # 1) Read metadata only, and apply the rules before any media is fetched.
        info = self._extract(self._options(), url, download=False)
        if not isinstance(info, dict):
            raise DownloadRefused("Could not read video information.")
        reason = check_policy(info, self.allowed_channels)
        page_url = info.get("webpage_url") or url
        check_domain(page_url, self.allowed_domains)

        folder, stem = self._target(info, movie_title, year, tmdb_id)
        target = folder / f"{stem}.mp4"
        if target.exists():
            return {"status": "already_exists", "path": str(target)}

        # 2) Ask the human.
        question = (
            f"Download \"{info.get('title')}\" by {info.get('uploader') or 'unknown'} "
            f"({_format_duration(info.get('duration'))}; {reason})\n  -> {target}"
        )
        if not self.confirm(question):
            return {"status": "declined", "note": "The user said no. Do not retry unless they ask."}

        # 3) Download, merge to MP4 and move into MANSCAVE.
        folder.mkdir(parents=True, exist_ok=True)
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        options = self._options(
            format="bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
            merge_output_format="mp4",
            postprocessors=[{"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"}],
            paths={"home": str(folder), "temp": str(self.temp_dir)},
            outtmpl={"default": stem.replace("%", "%%") + ".%(ext)s"},
            overwrites=False,
        )
        result = self._extract(options, page_url, download=True)

        downloads = (result or {}).get("requested_downloads") or []
        path = downloads[0].get("filepath") if downloads else None
        return {
            "status": "downloaded",
            "path": path or str(target),
            "title": info.get("title"),
            "allowed_because": reason,
        }
