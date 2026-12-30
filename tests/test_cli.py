"""End-to-end CLI tests; every archive lives in a temporary directory."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "bmxv" / "example.json"
TASK = "Generate an image of a white Maltese using Three.js."
SECRET = "private-secret-7f3a"
BAD_DATA = [
    pytest.param('{"tips": "' + SECRET, id="invalid-json"),
    pytest.param(json.dumps({"tips": [{"id": SECRET, "status": SECRET}]}), id="invalid-tip"),
]


@pytest.fixture(autouse=True)
def archive(tmp_path, monkeypatch):
    path = tmp_path / "archive.json"
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("BMXV_ARCHIVE", str(path))
    return path


def run(*args, stdin=""):
    command = [sys.executable, "-m", "bmxv", "--lang", "en", *map(str, args)]
    return subprocess.run(command, cwd=ROOT, input=stdin, capture_output=True, text=True, timeout=30)


def ok(*args, stdin=""):
    result = run(*args, stdin=stdin)
    assert result.returncode == 0, result.stderr
    return result.stdout


def assert_rejected(result):
    assert result.returncode == 1
    assert 1 <= len(result.stderr.strip().splitlines()) <= 3
    assert SECRET not in result.stdout + result.stderr


def test_demo_previews_without_selecting_or_writing(tmp_path):
    output = ok("demo")
    assert "https://" in output and "side lighting" in output.lower()
    assert all(choice in output.lower() for choice in ("accept", "edit", "original"))
    assert "Selected prompt" not in output
    assert not any(tmp_path.iterdir())


def test_curator_handoff_bundled_in_app_without_a_checkout(tmp_path):
    instructions = ok("curator")
    assert "bmxv rules" in instructions and "bmxv import -" in instructions
    assert "bmxv sync --request" in instructions and "bmxv sync --apply" in instructions
    assert "next_cursor" in instructions and "deferred" in instructions
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    ("choice", "expected"),
    [("accept", "capturing the canvas"), ("edit", "My edited prompt"), ("original", TASK)],
)
def test_demo_choices(choice, expected, tmp_path):
    output = ok("demo", "--choice", choice, stdin="My edited prompt\n")
    _, heading, selected = output.rpartition("Selected prompt")
    assert heading
    selected = selected.lstrip(":").strip()
    assert expected in selected if choice == "accept" else selected == expected
    assert not any(tmp_path.iterdir())


def test_demo_without_match_keeps_task():
    task = "Fix a typo in the README."
    assert task in ok("demo", task).partition("No relevant")[2]


def test_demo_respects_transparent_background():
    task = "Generate an image of a white Maltese on a transparent background using Three.js."
    output = ok("demo", task, "--choice", "accept")
    assert "capturing the canvas" in output and "side lighting" not in output.lower()


def test_import_stdin_and_read(archive):
    assert re.search(r"\b4\b.+\b2\b", ok("import", "-", stdin=EXAMPLE.read_text()), re.S)
    saved = archive.read_bytes()
    topics = ok("topics")
    assert "rendering-stills" in topics and "interview-notes" in topics
    assert "verbatim" in ok("show", "interview-notes")
    assert archive.read_bytes() == saved


def test_archive_precedence(archive, tmp_path, monkeypatch):
    explicit = tmp_path / "explicit.json"
    ok("--archive", explicit, "import", EXAMPLE)
    assert explicit.exists() and not archive.exists()
    ok("import", EXAMPLE)
    assert archive.exists()


def test_rules_stay_private_and_survive_changes(archive):
    assert SECRET not in ok("rules", "--set", stdin=SECRET)
    ok("import", EXAMPLE)
    ok("decide", "fail", "side-light")
    assert ok("rules").strip() == SECRET
    assert SECRET not in ok("show", "rendering-stills") + ok("review")
    before = archive.read_bytes()
    assert_rejected(run("rules", "--set", stdin="   "))
    assert_rejected(run("import", "-", stdin='{"rules":"untrusted"}'))
    assert archive.read_bytes() == before
    ok("rules", "--clear")
    assert SECRET not in ok("rules")


def test_failed_tip_survives_repeated_imports():
    ok("import", EXAMPLE)
    untested = ok("show", "rendering-stills")
    ok("decide", "fail", "side-light")
    failed = ok("show", "rendering-stills")
    assert failed != untested
    for _ in range(2):
        ok("import", EXAMPLE)
        assert ok("show", "rendering-stills") == failed


@pytest.mark.parametrize("bad", BAD_DATA)
def test_bad_import_preserves_archive(bad, archive):
    ok("import", EXAMPLE)
    saved = archive.read_bytes()
    assert_rejected(run("import", "-", stdin=bad))
    assert archive.read_bytes() == saved


def test_bad_tip_reports_only_its_position_and_error(archive):
    batch = json.loads(EXAMPLE.read_text())
    batch["tips"][1]["text"] = SECRET + "\x1b"
    result = run("import", "-", stdin=json.dumps(batch))
    assert_rejected(result)
    assert "tip 2" in result.stderr.lower()
    assert not archive.exists()


@pytest.mark.parametrize("bad", BAD_DATA)
def test_corrupt_archive_is_preserved(bad, archive):
    archive.write_text(bad)
    for args in (["import", EXAMPLE], ["topics"], ["show", "rendering-stills"], ["decide", "fail", "side-light"]):
        assert_rejected(run(*args))
        assert archive.read_text() == bad


def test_conflicts_are_reviewable_without_leaking_into_guides():
    batch = json.loads(EXAMPLE.read_text())
    for item in batch["tips"][:2]:
        item.update(status="disputed", conflict="capture")
    ok("import", "-", stdin=json.dumps(batch))
    assert "capture-frame" not in ok("show", "rendering-stills")
    review = ok("review")
    assert "capture-frame" in review and "load-assets" in review
    assert "https://threejs.org/manual/pages/tips.html" in review
    ok("decide", "choose", "capture-frame")
    assert "capture-frame" in ok("show", "rendering-stills")
    assert "load-assets" not in ok("review")


def test_preview_uses_local_archive_without_persisting_prompt(archive):
    ok("import", EXAMPLE)
    before = archive.read_bytes()
    proposal = ok("preview", stdin=f"{TASK} {SECRET}\n")
    assert "side lighting" in proposal
    assert archive.read_bytes() == before


def test_multiline_preview_preserves_whole_original(archive):
    ok("import", EXAMPLE)
    task = TASK + "\nUse a transparent background."
    result = ok("preview", "--choice", "original", stdin=task + "\n")
    assert result.split("Selected prompt\n")[-1].strip() == task
    assert "side lighting" not in result


def test_preview_never_uses_task_text_as_an_edit(archive):
    ok("import", EXAMPLE)
    result = run("preview", "--choice", "edit", stdin=TASK + "\nTransparent, please.\n")
    assert result.returncode != 0
    assert "Selected prompt" not in result.stdout
