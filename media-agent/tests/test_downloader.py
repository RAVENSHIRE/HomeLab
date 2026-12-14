from pathlib import Path

import pytest

from media_agent.downloader import (
    Downloader, DownloadRefused, check_domain, check_policy, is_open_license,
)

DOMAINS = ("youtube.com", "youtu.be", "archive.org", "vimeo.com")


@pytest.mark.parametrize("text,expected", [
    ("Creative Commons Attribution license (reuse allowed)", True),
    ("http://creativecommons.org/licenses/by-sa/4.0/", True),
    ("http://creativecommons.org/publicdomain/mark/1.0/", True),
    ("by-nc-nd", True), ("cc0", True), ("Public Domain", True),
    ("Standard YouTube License", False), ("", False), (None, False), ("All rights reserved", False),
])
def test_is_open_license(text, expected):
    assert is_open_license(text) is expected


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=abc", "https://youtu.be/abc", "https://archive.org/details/x",
    "https://m.youtube.com/watch?v=abc",
])
def test_check_domain_accepts(url):
    check_domain(url, DOMAINS)


@pytest.mark.parametrize("url", [
    "https://evil-youtube.com/watch", "https://youtube.com.evil.net/x", "ftp://archive.org/x",
    "file:///etc/passwd", "not a url", "https://some-movie-site.example/get-rich",
])
def test_check_domain_refuses(url):
    with pytest.raises(DownloadRefused):
        check_domain(url, DOMAINS)


def test_policy_refuses_standard_license_even_for_famous_movie():
    info = {"title": "Get Rich or Die Tryin' FULL MOVIE", "license": "Standard YouTube License", "channel_id": "UCrandom"}
    with pytest.raises(DownloadRefused, match="where_to_watch"):
        check_policy(info, allowed_channels=())


def test_policy_refuses_missing_license():
    with pytest.raises(DownloadRefused, match="not stated"):
        check_policy({"title": "x"}, ())


def test_policy_allows_own_channel_and_cc():
    assert "allow-listed" in check_policy({"license": None, "channel_id": "UCmine"}, ("UCmine",))
    assert "open license" in check_policy({"license": "cc0"}, ())


def test_policy_refuses_playlists_and_lists_archive_files():
    info = {
        "_type": "playlist", "license": "http://creativecommons.org/publicdomain/mark/1.0/",
        "webpage_url": "https://archive.org/details/night_of_the_living_dead",
        "entries": [{"display_id": "film.mp4"}, {"display_id": "film.ogv"}],
    }
    with pytest.raises(DownloadRefused) as err:
        check_policy(info, ())
    assert "https://archive.org/details/night_of_the_living_dead/film.mp4" in str(err.value)


def test_policy_refuses_live():
    with pytest.raises(DownloadRefused, match="Live"):
        check_policy({"license": "cc0", "live_status": "is_live"}, ())


class FakeYDL:
    info: dict = {}
    calls: list = []

    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=False, process=True):
        FakeYDL.calls.append({"url": url, "download": download, "opts": self.opts})
        if not download:
            return dict(FakeYDL.info)
        name = self.opts["outtmpl"]["default"].replace("%(ext)s", "mp4").replace("%%", "%")
        path = Path(self.opts["paths"]["home"]) / name
        path.write_bytes(b"video")
        return {"requested_downloads": [{"filepath": str(path)}]}


def make_downloader(tmp_path, answer=True, channels=()):
    FakeYDL.calls = []
    asked = []

    def confirm(question):
        asked.append(question)
        return answer

    dl = Downloader(tmp_path / "Movies", tmp_path / "Videos", tmp_path / "tmp", DOMAINS, channels, confirm, ydl_class=FakeYDL)
    return dl, asked


def test_download_movie_into_jellyfin_layout(tmp_path):
    FakeYDL.info = {
        "id": "notld", "title": "Night of the Living Dead", "uploader": "archive",
        "license": "http://creativecommons.org/publicdomain/mark/1.0/", "duration": 5760,
        "webpage_url": "https://archive.org/details/notld/notld.mp4",
    }
    dl, asked = make_downloader(tmp_path)
    result = dl.download("https://archive.org/details/notld/notld.mp4", "Night of the Living Dead", 1968, 10331)
    expected = tmp_path / "Movies" / "Night of the Living Dead (1968) [tmdbid-10331]" / "Night of the Living Dead (1968).mp4"
    assert result["status"] == "downloaded" and Path(result["path"]) == expected and expected.exists()
    assert "1:36:00" in asked[0]
    final_opts = FakeYDL.calls[-1]["opts"]
    assert final_opts["merge_output_format"] == "mp4" and final_opts["noplaylist"] is True
    assert final_opts["paths"]["temp"] == str(tmp_path / "tmp")
    # second call is identical -> already exists, no new download
    FakeYDL.calls = []
    again = dl.download("https://archive.org/details/notld/notld.mp4", "Night of the Living Dead", 1968, 10331)
    assert again["status"] == "already_exists"
    assert all(not c["download"] for c in FakeYDL.calls)


def test_download_other_video_goes_to_videos_and_escapes_percent(tmp_path):
    FakeYDL.info = {"id": "x1", "title": "100% my/own video", "uploader": "Me", "channel_id": "UCmine",
                    "license": "Standard YouTube License", "webpage_url": "https://www.youtube.com/watch?v=x1"}
    dl, _ = make_downloader(tmp_path, channels=("UCmine",))
    result = dl.download("https://youtu.be/x1")
    assert Path(result["path"]) == tmp_path / "Videos" / "Me" / "100% my own video [x1].mp4"
    assert FakeYDL.calls[-1]["opts"]["outtmpl"]["default"] == "100%% my own video [x1].%(ext)s"


def test_download_refused_never_downloads_or_asks(tmp_path):
    FakeYDL.info = {"id": "y", "title": "Get Rich or Die Tryin' (2005) Full Movie", "uploader": "someone",
                    "license": "Standard YouTube License", "webpage_url": "https://www.youtube.com/watch?v=y"}
    dl, asked = make_downloader(tmp_path)
    with pytest.raises(DownloadRefused):
        dl.download("https://www.youtube.com/watch?v=y", "Get Rich or Die Tryin'", 2005)
    assert asked == [] and all(not c["download"] for c in FakeYDL.calls)
    assert not (tmp_path / "Movies").exists()


def test_download_declined_by_user(tmp_path):
    FakeYDL.info = {"id": "z", "title": "CC clip", "uploader": "u", "license": "by",
                    "webpage_url": "https://vimeo.com/1"}
    dl, asked = make_downloader(tmp_path, answer=False)
    assert dl.download("https://vimeo.com/1")["status"] == "declined"
    assert len(asked) == 1 and all(not c["download"] for c in FakeYDL.calls)


def test_ytdlp_errors_become_clean_messages(tmp_path):
    from yt_dlp.utils import DownloadError

    from media_agent.downloader import DownloadFailed

    class BrokenYDL(FakeYDL):
        def extract_info(self, url, download=False, process=True):
            raise DownloadError("ERROR: [archive.org] nope: HTTP Error 404: Not Found")

    dl = Downloader(tmp_path / "M", tmp_path / "V", tmp_path / "t", DOMAINS, (), lambda q: True, ydl_class=BrokenYDL)
    with pytest.raises(DownloadFailed, match=r"^\[archive.org\] nope: HTTP Error 404"):
        dl.download("https://archive.org/details/nope")
