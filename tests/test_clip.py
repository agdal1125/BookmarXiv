import json
import os
from concurrent.futures import ThreadPoolExecutor

import pytest

from bmxv.capture import read_capture
from bmxv.clip import clip
from bmxv.sources import SourceError

URL = "https://x.com/Example/status/101"


@pytest.fixture
def file(tmp_path):
    return tmp_path / "new" / "clips.json"


@pytest.mark.parametrize("url", [
    URL, URL + "/", URL + "?s=20&t=abc", URL + "#top", URL + "/photo/1", URL + "/video/2/?s=20",
    "http://twitter.com/Example/status/101", "https://www.x.com/Example/status/101",
    "https://mobile.x.com/Example/status/101", "https://mobile.twitter.com/Example/status/101",
])
def test_share_links_are_normalised(url, file):
    assert clip(url, "One", "@Reader", file) == (1, "added")
    capture = read_capture(str(file))
    assert (capture.account, capture.posts[0].url) == ("@reader", URL)
    if os.name != "nt":
        assert file.stat().st_mode & 0o777 == 0o600
    assert list(file.parent.iterdir()) == [file]


@pytest.mark.parametrize("url", [
    "", "https://x.com/i/web/status/101", "https://x.com/i/status/101", "https://x.com/Example",
    "https://x.com.evil.test/Example/status/101", "https://x.com@evil.test/Example/status/101",
    "https://x.com/Example/status/0", "https://x.com/Example/status/101/likes", "ftp://x.com/a/status/1",
])
def test_other_links_are_rejected(url, file):
    with pytest.raises(SourceError, match="^Use a post link"):
        clip(url, "One", "@reader", file)
    assert not file.parent.exists()


@pytest.mark.parametrize("text, account", [("One", None), ("One", "reader"), ("bad\x00", "@reader")])
def test_bad_input_leaves_nothing(text, account, file):
    with pytest.raises(SourceError):
        clip(URL, text, account, file)
    assert not file.parent.exists()


def test_append_update_unchanged(file):
    clip(URL, "One https://example.com/a", "@reader", file)
    assert clip("https://x.com/other/status/102", "", None, file) == (2, "added")
    before = file.read_bytes()
    assert clip(URL, "  ", None, file) == (2, "unchanged")
    assert clip(URL, "One https://example.com/a\n", "@READER", file) == (2, "unchanged")
    assert file.read_bytes() == before
    assert clip(URL, "Two https://example.com/b", None, file) == (2, "updated")
    post = read_capture(str(file)).posts[0]
    assert post.text == "Two https://example.com/b"
    assert post.links == ["https://example.com/a", "https://example.com/b"]


def test_update_keeps_images(file):
    image = "https://pbs.twimg.com/media/synthetic.jpg"
    file.parent.mkdir()
    file.write_text(json.dumps({"format": "bmxv-capture-1", "account": "@reader",
                                "posts": [{"url": URL, "images": [image]}]}))
    assert clip(URL, "Text", None, file) == (1, "updated")
    assert read_capture(str(file)).posts[0].images == [image]


def test_only_public_links_are_kept(file):
    text = ("See (https://example.com/a_(b)). https://example.com/c를 https://example.com/cut… "
            "https://x.com/a https://www.twitter.com/a http://example.com https://localhost/a "
            "https://nas.local/a https://user:pw@example.com/ https://netflix.com/a")
    clip(URL, text, "@reader", file)
    assert read_capture(str(file)).posts[0].links == [
        "https://example.com/a_(b)", "https://example.com/c", "https://netflix.com/a"]


def test_other_account_is_refused(file):
    clip(URL, "One", "@reader", file)
    before = file.read_bytes()
    with pytest.raises(SourceError, match="different account"):
        clip(URL, "Two", "@someone", file)
    assert file.read_bytes() == before


@pytest.mark.parametrize("raw", [b"", b"<html></html>", b"secret", b"\xff", b"{}"])
def test_foreign_files_are_untouched(raw, file):
    file.parent.mkdir()
    file.write_bytes(raw)
    with pytest.raises(SourceError, match="^Existing file") as error:
        clip(URL, "One", "@reader", file)
    assert "secret" not in str(error.value)
    assert file.read_bytes() == raw
    assert list(file.parent.iterdir()) == [file]


def test_symlinks_are_refused(tmp_path):
    target, link = tmp_path / "target", tmp_path / "link"
    link.symlink_to(target)
    with pytest.raises(SourceError, match="linked"):
        clip(URL, "One", "@reader", link)
    assert not target.exists()


def test_concurrent_clips_all_survive(file):
    urls = [f"https://x.com/a/status/{i}" for i in range(1, 21)]
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda url: clip(url, "One", "@reader", file), urls))
    assert {post.url for post in read_capture(str(file)).posts} == set(urls)


def test_shortened_copy_keeps_full_text(tmp_path):
    file = tmp_path / "capture.json"
    url = "https://x.com/writer/status/2000000000000000001"
    clip(url, "Full text with every step", "@me", file)
    assert clip(url, "Full text", None, file) == (1, "unchanged")
    assert "every step" in file.read_text()
