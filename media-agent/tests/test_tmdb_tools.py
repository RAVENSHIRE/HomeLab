import json

import pytest

from media_agent.config import Settings
from media_agent.tmdb import TMDB
from media_agent.tools import TOOL_DEFINITIONS, Toolbox

GENRES = {"genres": [{"id": 18, "name": "Drama"}, {"id": 80, "name": "Crime"}, {"id": 10402, "name": "Music"}]}


def movie(mid, title, year, genres=(18,), **extra):
    return {"id": mid, "title": title, "original_title": extra.pop("original_title", title),
            "release_date": f"{year}-01-01" if year else "", "genre_ids": list(genres),
            "vote_average": 6.66, "vote_count": 100, "overview": extra.pop("overview", "x"), **extra}


class FakeTMDB(TMDB):
    def __init__(self, responses):
        super().__init__(read_token="t", language="de-DE")
        self.responses = responses
        self.paths = []

    def _get(self, path, **params):
        self.paths.append((path, params))
        return self.responses[path]


@pytest.fixture
def tmdb():
    return FakeTMDB({
        "/genre/movie/list": GENRES,
        "/search/movie": {"results": [
            movie(999, "Get Rich", 2020),
            movie(10060, "Get Rich or Die Tryin'", 2005, (18, 80, 10402), overview="y" * 500),
        ]},
        "/movie/10060/recommendations": {"results": [movie(65, "8 Mile", 2002), movie(10060, "Get Rich or Die Tryin'", 2005)]},
        "/movie/10060/similar": {"results": [movie(65, "8 Mile", 2002), movie(7006, "Hustle & Flow", 2005, (18, 10402))]},
        "/movie/65/watch/providers": {"results": {"DE": {
            "link": "https://www.themoviedb.org/movie/65/watch?locale=DE",
            "flatrate": [{"provider_name": "B", "display_priority": 2}, {"provider_name": "A", "display_priority": 1}],
            "rent": [{"provider_name": "Apple TV", "display_priority": 1}],
        }}},
    })


def test_find_similar_prefers_exact_title_and_dedupes(tmdb):
    out = tmdb.find_similar("get rich or die tryin")
    assert out["match"]["tmdb_id"] == 10060
    assert out["match"]["genres"] == ["Drama", "Crime", "Music"]
    assert len(out["match"]["overview"]) == 240
    assert [c["title"] for c in out["candidates"]] == ["8 Mile", "Hustle & Flow"]
    assert out["other_matches"][0]["tmdb_id"] == 999
    assert out["candidates"][0]["rating"] == 6.7
    search_params = dict(tmdb.paths)["/search/movie"]
    assert search_params["language"] == "de-DE" and search_params["year"] is None


def test_watch_providers_sorted_and_region(tmdb):
    out = tmdb.watch_providers(65, "de")
    assert out["flatrate"] == ["A", "B"] and out["rent"] == ["Apple TV"] and "buy" not in out
    assert out["source"] == "JustWatch via TMDB"
    assert tmdb.watch_providers(65, "CH")["available"] is False


def test_auth_uses_bearer_or_api_key(monkeypatch):
    seen = {}

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, *a):
            return b"{}"

    def fake_urlopen(req, timeout):
        seen["url"], seen["auth"] = req.full_url, req.get_header("Authorization")
        return Resp()

    monkeypatch.setattr("media_agent.tmdb.urlopen", fake_urlopen)
    TMDB(read_token="tok")._get("/x", query="a b")
    assert seen["auth"] == "Bearer tok" and "api_key" not in seen["url"]
    TMDB(api_key="k3y")._get("/x")
    assert seen["auth"] is None and seen["url"].endswith("api_key=k3y")


def test_tool_definitions_are_strict_and_closed():
    def closed(schema):
        if schema.get("type") == "object":
            assert schema["additionalProperties"] is False
            assert set(schema["required"]) <= set(schema["properties"])
            for sub in schema["properties"].values():
                closed(sub)
        if schema.get("type") == "array":
            closed(schema["items"])

    names = [t["name"] for t in TOOL_DEFINITIONS]
    assert names == ["find_similar", "search_movies", "where_to_watch", "in_library", "download_video"]
    for tool in TOOL_DEFINITIONS:
        assert tool["strict"] is True
        closed(tool["input_schema"])


def make_settings(tmp_path, **over):
    base = dict(model="m", effort="medium", tmdb_read_token="t", tmdb_api_key=None, tmdb_language="de-DE",
                watch_region="DE", movies_dir=tmp_path / "Movies", videos_dir=tmp_path / "Videos",
                temp_dir=tmp_path / "tmp", allowed_domains=("youtube.com",), allowed_channels=(),
                jellyfin_url=None, jellyfin_api_key=None)
    base.update(over)
    return Settings(**base)


def test_toolbox_runs_and_reports_errors(tmp_path, tmdb):
    (tmp_path / "Movies" / "8 Mile (2002)").mkdir(parents=True)
    box = Toolbox(make_settings(tmp_path), tmdb, downloader=None)

    out, err = box.run("where_to_watch", {"tmdb_id": 65})
    assert not err and json.loads(out)["region"] == "DE"

    out, err = box.run("in_library", {"movies": [{"title": "8 Mile", "year": 2002}]})
    assert not err and json.loads(out)[0]["in_library"] is True

    assert box.run("where_to_watch", {"tmdb_id": "65"}) == ("'tmdb_id' must be an integer", True)
    assert box.run("where_to_watch", {"tmdb_id": 65, "region": "Germany"})[1] is True
    assert box.run("nope", {}) == ("Unknown tool: nope", True)
    assert box.run("find_similar", "text")[1] is True


def test_settings_from_env_file(tmp_path, monkeypatch):
    for key in ["TMDB_READ_TOKEN", "TMDB_API_KEY", "CLAUDE_EFFORT", "WATCH_REGION", "DOWNLOAD_ALLOWED_CHANNELS"]:
        monkeypatch.delenv(key, raising=False)
    env = tmp_path / "media-agent.env"
    env.write_text('# c\nTMDB_API_KEY="abc"\nexport WATCH_REGION=ch\nDOWNLOAD_ALLOWED_CHANNELS=UC1, @me\n')
    monkeypatch.setenv("CLAUDE_EFFORT", "low")  # environment wins over file
    s = Settings.from_env(env)
    assert s.tmdb_api_key == "abc" and s.watch_region == "CH" and s.effort == "low"
    assert s.allowed_channels == ("UC1", "@me") and s.model == "claude-opus-5-5"
