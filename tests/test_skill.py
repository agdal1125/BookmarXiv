"""One install must connect ordinary sessions without touching anything the user wrote."""

import re
import shlex
import subprocess
import sys

import pytest

from bmxv.cli import main
from bmxv.i18n import language, tr
from bmxv.skill import MARKER, NAMES, detected


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("PATH", str(tmp_path / "no-apps"))
    for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "BMXV_ARCHIVE", "BMXV_LANG"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


@pytest.fixture
def bmxv(home, monkeypatch):
    archive = home / "my archive" / "archive.json"

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["bmxv", "--archive", str(archive), *args])
        return main()

    assert run("init") == 0
    assert run("import", "bmxv/example.json") == 0
    return run


def skill(home, app, name=NAMES[0]):
    root = home / (".claude" if app == "claude" else ".agents")
    return root / "skills" / name / "SKILL.md"


@pytest.mark.parametrize("lang", ["ko", "en", "ja", "zh"])
@pytest.mark.parametrize("app", ["claude", "codex"])
def test_installed_commands_read_the_selected_archive(home, bmxv, app, lang):
    assert bmxv("--lang", lang, "skill", "install", "--app", app) == 0
    text = skill(home, app).read_text()
    token = language.set(lang)
    try:
        assert tr("client_policy").strip() in text
    finally:
        language.reset(token)
    topics, show = [block.strip() for block in re.findall(r"```sh\n(.*?)```", text, re.S)]
    listed = subprocess.run(shlex.split(topics), capture_output=True, text=True, cwd=home, timeout=20)
    assert "rendering-stills" in listed.stdout.splitlines(), listed.stderr
    guide = subprocess.run(shlex.split(show.replace("TOPIC", "rendering-stills")),
                           capture_output=True, text=True, cwd=home, timeout=20)
    assert "https://threejs.org/manual/pages/tips.html" in guide.stdout, guide.stderr
    # Only the two reads are pre-approved, and only in Claude Code's format.
    header = text.split("---")[1]
    assert header.count("Bash(") == (2 if app == "claude" else 0) and "import" not in header
    save = skill(home, app, NAMES[1]).read_text()
    assert "allowed-tools" not in save and " import FILE" in save and "{run}" not in save


def test_install_finds_apps_refreshes_and_removes_only_its_files(home, bmxv, capsys):
    assert bmxv("skill", "install") == 1
    assert "--app" in capsys.readouterr().err
    (home / ".codex").mkdir()
    assert detected() == ["codex"]
    (home / ".claude" / "skills" / "mine").mkdir(parents=True)
    assert bmxv("skill", "install") == 0
    assert bmxv("--lang", "en", "skill", "install") == 0
    assert "--lang en" in skill(home, "claude").read_text()
    note = skill(home, "claude").with_name("note.txt")
    note.write_text("mine")
    assert bmxv("skill", "remove") == 0
    assert note.exists() and not skill(home, "claude").exists()
    assert not skill(home, "codex").parent.exists()
    assert (home / ".claude" / "skills" / "mine").is_dir()


@pytest.mark.parametrize("action", ["install", "remove"])
def test_never_replaces_or_deletes_another_skill(home, bmxv, action, capsys):
    other = skill(home, "codex", NAMES[1])
    other.parent.mkdir(parents=True)
    other.write_text("my own skill")
    (home / ".claude").mkdir()
    (home / ".codex").mkdir()
    assert bmxv("skill", action) == 1
    assert other.read_text() == "my own skill"
    assert not skill(home, "claude").exists()
    assert "bookmarxiv-save" in capsys.readouterr().err


def test_missing_archive_installs_nothing(home, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["bmxv", "--archive", str(home / "none.json"), "skill", "install", "--app", "claude"])
    assert main() == 1
    assert not (home / ".claude").exists()


def test_private_repository_is_checked_and_named(home, monkeypatch):
    checked = []
    monkeypatch.setattr("bmxv.sources.remote", checked.append)
    monkeypatch.setattr("bmxv.sources.personal_repo", lambda create=False: "me/BookmarXiv-archive")
    monkeypatch.setattr(sys, "argv", ["bmxv", "skill", "install", "--app", "claude"])
    assert main() == 0
    assert checked == ["me/BookmarXiv-archive"]
    text = skill(home, "claude").read_text()
    assert MARKER in text and "--repo me/BookmarXiv-archive topics" in text
