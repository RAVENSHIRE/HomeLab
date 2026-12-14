from pathlib import Path

import pytest

from media_agent import library
from media_agent.names import movie_folder_name, normalize_title, safe_component


def test_normalize_title_ignores_case_accents_punctuation_and_the():
    assert normalize_title("Get Rich or Die Tryin'") == normalize_title("get rich or die tryin")
    assert normalize_title("The Notorious B.I.G.") == "notorious b i g"
    assert normalize_title("Amélie") == "amelie"
    assert normalize_title("Fast & Furious") == "fast and furious"


@pytest.mark.parametrize(
    "raw",
    ["../../etc/passwd", "..", "a/b\\c", "con:tent?*", "\x00evil", "   ", "." * 5],
)
def test_safe_component_never_escapes_or_breaks(raw):
    out = safe_component(raw)
    assert out and "/" not in out and "\\" not in out and not out.startswith(".")
    assert not any(ch in out for ch in '<>:"|?*\x00')


def test_movie_folder_name_jellyfin_style():
    assert movie_folder_name("Star Wars: A New Hope", 1977, 11) == "Star Wars - A New Hope (1977) [tmdbid-11]"
    assert movie_folder_name("Belly", None) == "Belly"


def test_parse_name_variants():
    assert library.parse_name("Get Rich or Die Tryin' (2005)") == ("Get Rich or Die Tryin'", 2005, None)
    assert library.parse_name("8 Mile (2002) [tmdbid-65]") == ("8 Mile", 2002, 65)
    assert library.parse_name("Belly (1998) [tmdbid=17908] - 1080p") == ("Belly", 1998, 17908)
    assert library.parse_name("Random Folder") == ("Random Folder", None, None)


@pytest.fixture
def movies(tmp_path: Path) -> Path:
    root = tmp_path / "Movies"
    for name in ["Get Rich or Die Tryin' (2005)", "8 Mile (2002) [tmdbid-65]", "Notorious (2009)", ".hidden"]:
        (root / name).mkdir(parents=True)
    (root / "Paid in Full (2002).mkv").write_bytes(b"")
    (root / "notes.txt").write_text("not a movie")
    return root


def test_check_finds_owned_and_missing(movies):
    result = library.check(movies, [
        {"title": "get rich or die tryin", "year": 2005},
        {"title": "Eight Mile", "year": 2002, "tmdb_id": 65},  # matched by tmdb id
        {"title": "Paid in Full", "year": 2002},               # loose file
        {"title": "Hustle & Flow", "year": 2005},
        {"title": "Notorious", "year": 1946},                   # same title, other film
    ])
    owned = {r["title"]: r["in_library"] for r in result}
    assert owned == {
        "get rich or die tryin": True, "Eight Mile": True, "Paid in Full": True,
        "Hustle & Flow": False, "Notorious": False,
    }
    assert result[4]["similar_in_library"] == ["Notorious (2009)"]


def test_check_reports_missing_mount(tmp_path):
    with pytest.raises(library.LibraryError, match="Is MANSCAVE mounted"):
        library.check(tmp_path / "nope", [{"title": "x"}])
