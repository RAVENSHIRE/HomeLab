"""Small TMDB v3 client: search, recommendations/similar, watch providers."""

from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from .names import normalize_title

API_BASE = "https://api.themoviedb.org/3"
OVERVIEW_CHARS = 240


class TMDBError(RuntimeError):
    pass


class TMDB:
    def __init__(
        self,
        read_token: str | None = None,
        api_key: str | None = None,
        language: str = "en-US",
        timeout: float = 15.0,
    ) -> None:
        if not (read_token or api_key):
            raise ValueError("TMDB needs a read access token or an API key")
        self.read_token = read_token
        self.api_key = api_key
        self.language = language
        self.timeout = timeout
        self._genres: dict[int, str] | None = None

    # --- HTTP -------------------------------------------------------------

    def _get(self, path: str, **params: Any) -> dict:
        query = {k: v for k, v in params.items() if v is not None}
        headers = {"Accept": "application/json"}
        if self.read_token:
            headers["Authorization"] = f"Bearer {self.read_token}"
        else:
            query["api_key"] = self.api_key
        url = f"{API_BASE}{path}"
        if query:
            url += "?" + urlencode(query)
        try:
            with urlopen(Request(url, headers=headers), timeout=self.timeout) as resp:
                return json.load(resp)
        except HTTPError as err:
            if err.code == 401:
                raise TMDBError("TMDB rejected the credentials (HTTP 401). Check TMDB_READ_TOKEN / TMDB_API_KEY.") from err
            if err.code == 404:
                raise TMDBError(f"TMDB has no entry for {path}.") from err
            raise TMDBError(f"TMDB request {path} failed with HTTP {err.code}.") from err
        except URLError as err:
            raise TMDBError(f"TMDB not reachable: {err.reason}") from err

    # --- helpers ----------------------------------------------------------

    def genres(self) -> dict[int, str]:
        if self._genres is None:
            data = self._get("/genre/movie/list", language=self.language)
            self._genres = {g["id"]: g["name"] for g in data.get("genres", [])}
        return self._genres

    def _summary(self, movie: dict) -> dict:
        genre_names = self.genres()
        release = movie.get("release_date") or ""
        overview = (movie.get("overview") or "").strip()
        if len(overview) > OVERVIEW_CHARS:
            overview = overview[: OVERVIEW_CHARS - 1].rstrip() + "…"
        out = {
            "tmdb_id": movie["id"],
            "title": movie.get("title") or movie.get("original_title"),
            "year": int(release[:4]) if release[:4].isdigit() else None,
            "genres": [genre_names[g] for g in movie.get("genre_ids", []) if g in genre_names],
            "rating": round(float(movie.get("vote_average") or 0), 1),
            "votes": movie.get("vote_count", 0),
            "overview": overview,
        }
        original = movie.get("original_title")
        if original and original != out["title"]:
            out["original_title"] = original
        return out

    # --- public API -------------------------------------------------------

    def search(self, query: str, year: int | None = None, limit: int = 5) -> list[dict]:
        data = self._get(
            "/search/movie", query=query, year=year, language=self.language, include_adult="false"
        )
        return [self._summary(m) for m in data.get("results", [])[:limit]]

    def find_similar(self, title: str, year: int | None = None, limit: int = 20) -> dict:
        hits = self.search(title, year=year)
        if not hits:
            return {"match": None, "other_matches": [], "candidates": [],
                    "note": f"TMDB found no movie called {title!r}."}

        wanted = normalize_title(title)
        seed = next((h for h in hits if normalize_title(h["title"]) == wanted
                     or normalize_title(h.get("original_title", "")) == wanted), hits[0])
        seed_id = seed["tmdb_id"]

        # Recommendations (based on what viewers of this film also liked) come first,
        # then "similar" (same keywords/genres) to fill up the list.
        raw: list[dict] = []
        for kind in ("recommendations", "similar"):
            raw += self._get(f"/movie/{seed_id}/{kind}", language=self.language, page=1).get("results", [])

        seen = {seed_id}
        candidates = []
        for movie in raw:
            if movie["id"] in seen:
                continue
            seen.add(movie["id"])
            candidates.append(self._summary(movie))
            if len(candidates) >= limit:
                break

        return {
            "match": seed,
            "other_matches": [h for h in hits if h["tmdb_id"] != seed_id],
            "candidates": candidates,
            "source": "TMDB",
        }

    def watch_providers(self, tmdb_id: int, region: str) -> dict:
        region = region.upper()
        data = self._get(f"/movie/{quote(str(int(tmdb_id)))}/watch/providers")
        offers = (data.get("results") or {}).get(region)
        result: dict[str, Any] = {"tmdb_id": tmdb_id, "region": region, "source": "JustWatch via TMDB"}
        if not offers:
            result["available"] = False
            result["note"] = f"No streaming, rental or purchase offers listed for {region}."
            return result
        result["available"] = True
        result["link"] = offers.get("link")
        for kind in ("flatrate", "free", "ads", "rent", "buy"):
            names = [p["provider_name"] for p in sorted(offers.get(kind, []), key=lambda p: p.get("display_priority", 99))]
            if names:
                result[kind] = names
        return result
