"""Optional: ask Jellyfin to rescan its libraries after a download."""

from __future__ import annotations

from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def refresh_library(base_url: str, api_key: str, timeout: float = 10.0) -> str:
    request = Request(
        f"{base_url.rstrip('/')}/Library/Refresh",
        method="POST",
        headers={"Authorization": f'MediaBrowser Token="{api_key}"'},
    )
    try:
        with urlopen(request, timeout=timeout):
            return "Jellyfin library scan started."
    except HTTPError as err:
        return f"Jellyfin rescan failed (HTTP {err.code}); the file is saved, it will appear after the next scan."
    except URLError as err:
        return f"Jellyfin not reachable ({err.reason}); the file is saved, it will appear after the next scan."
