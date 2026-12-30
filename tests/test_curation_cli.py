"""Collecting, filtering, ranking and searching bookmarks through the CLI."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

EXAMPLE = Path(__file__).resolve().parents[1] / "bmxv" / "example.json"
URL = "https://x.com/writer/status/2000000000000000001"


@pytest.fixture
def run(tmp_path):
    env = os.environ | {"HOME": str(tmp_path), "USERPROFILE": str(tmp_path), "BMXV_ARCHIVE": str(tmp_path / "archive.json")}

    def execute(*args, stdin="", code=0, lang="en"):
        result = subprocess.run([sys.executable, "-m", "bmxv", "--lang", lang, *map(str, args)], env=env,
                                cwd=tmp_path, input=stdin, capture_output=True, text=True, timeout=30)
        assert result.returncode == code, result.stderr
        return result.stdout if code == 0 else result.stderr

    return execute


def test_clip_then_filter_then_triage(run, tmp_path):
    run("clip", "https://twitter.com/writer/status/2000000000000000001?s=20", "--account", "@me",
        stdin="Step 1: run `npm test`\nStep 2: set quality to 85%")
    run("clip", "https://x.com/shop/status/2000000000000000002", stdin="Comment AI and I'll DM you my course!")
    capture = tmp_path / "bmxv-bookmarks.json"
    assert len(json.loads(capture.read_text())["posts"]) == 2

    kept = json.loads(run("capture", capture, capture, "--exclude", "course"))
    assert [post["url"] for post in kept["posts"]] == [URL]
    assert "No bookmarks match" in run("capture", capture, "--match", "absent", code=1)

    listing = run("triage", capture)
    assert "not a fact check" in listing and listing.index("writer") < listing.index("shop")
    run("triage", capture, "--top", "1", "--output", "picked.json")
    assert json.loads((tmp_path / "picked.json").read_text()) == kept
    # The full capture must survive a mistaken output name.
    before = capture.read_bytes()
    assert "already exists" in run("triage", capture, "--output", capture, code=1)
    assert capture.read_bytes() == before


def test_triage_new_skips_archived_posts(run, tmp_path):
    run("clip", URL, "--account", "@me", stdin="Saved tip text for later")
    run("clip", "https://x.com/other/status/2000000000000000003", stdin="Another useful post")
    run("import", "-", stdin=json.dumps({"tips": [{
        "id": "saved", "topic": "notes", "text": "Saved tip", "status": "untested",
        "sources": [URL], "checked": "2026-12-28"}]}))
    ranked = json.loads(run("triage", "bmxv-bookmarks.json", "--new", "--json"))
    assert [item["url"] for item in ranked] == ["https://x.com/other/status/2000000000000000003"]


def test_find_and_stats_are_read_only(run, tmp_path):
    run("import", EXAMPLE)
    before = (tmp_path / "archive.json").read_bytes()
    assert "side-light" in run("find", "lighting")
    assert {tip["id"] for tip in json.loads(run("find", "--topic", "interview-notes", "--json"))} == {"trace-quotes"}
    assert json.loads(run("stats", "--json"))["tips"] == 4
    assert "확인이 필요한 항목" in run("stats", lang="ko")
    assert (tmp_path / "archive.json").read_bytes() == before


def test_new_messages_are_translated():
    import ast
    from bmxv import triage
    from bmxv.i18n import _catalog

    keys = {label for label, _, _ in triage.SIGNALS} | {"link", "image", "needs context", "too short", "near duplicate"}
    for name in ("clip", "filters", "find", "stats", "triage", "cli"):
        tree = ast.parse((EXAMPLE.parent / f"{name}.py").read_text())
        keys |= {call.args[0].value for call in ast.walk(tree)
                 if isinstance(call, ast.Call) and call.args and isinstance(call.args[0], ast.Constant)
                 and isinstance(call.args[0].value, str)
                 and getattr(call.func, "id", getattr(call.func, "attr", "")) in {"tr", "SourceError"}}
    assert keys and keys <= _catalog("ko").keys()


def test_output_failures_are_explained(run):
    run("clip", URL, "--account", "@me", stdin="Saved tip text for later")
    assert "folder" in run("triage", "bmxv-bookmarks.json", "--output", "missing/p.json", code=1)
    assert "not found" in run("capture", "missing.json", code=1)
