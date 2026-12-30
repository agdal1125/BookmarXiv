"""Run the onboarding script with the real CLI and MCP, without network or user accounts."""

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.name == "nt", reason="windows.ps1 covers setup.ps1")
ROOT = Path(__file__).resolve().parents[1]


def executable(path, body):
    path.write_text("#!/bin/sh\nset -eu\n" + body)
    path.chmod(0o700)


@pytest.fixture
def setup(tmp_path):
    # uv's bin dir need not be on PATH. Tool paths can contain spaces.
    tools = tmp_path / "private tools" / "bmxv" / "bin"
    tools.mkdir(parents=True)
    python = shlex.quote(sys.executable)
    executable(tools / "python", f'exec {python} "$@"')
    executable(tools / "bmxv", f'exec {python} -m bmxv "$@"')
    executable(tmp_path / "uv", """
case "$*" in
    "tool dir --bin") echo "$HOME/bin" ;;
    "tool dir") echo "$HOME/private tools" ;;
    "tool install "*)
        echo install >> "$HOME/calls"
        mkdir "$HOME/bin"
        ln -s "$HOME/private tools/bmxv/bin/bmxv" "$HOME/bin/bmxv" ;;
    *) exit 2 ;;
esac
""")
    repo = {"nameWithOwner": "alice/BookmarXiv-archive", "visibility": "PRIVATE"}
    data = {
        "viewer": {"login": "alice", "repository": repo},
        "repository": {
            **repo, "defaultBranchRef": {"name": "main", "target": {"oid": "a" * 40}},
            "object": None, "guideFile": None, "syncFile": None,
        },
    }
    (tmp_path / "snapshot").write_text(json.dumps({"data": data}))
    executable(tmp_path / "gh", """
echo "$2" >> "$HOME/calls"
case "$2" in
    user) echo alice ;;
    graphql)
        cat >/dev/null
        cat "$HOME/snapshot" ;;
    *) exit 2 ;;
esac
""")
    calls = tmp_path / "calls"
    calls.touch()

    def run(*args, **env):
        result = subprocess.run(
            ["sh", "scripts/setup.sh", *args], cwd=ROOT, timeout=45, capture_output=True, text=True,
            env={"HOME": str(tmp_path), "PATH": f"{tmp_path}:{os.defpath}", **env},
        )
        return result, calls.read_text().splitlines()

    return run


def test_setup_demo_then_private_archive_reuses_install(setup):
    demo, calls = setup()
    assert demo.returncode == 0, demo.stderr
    assert "가상 북마크 2번" in demo.stdout and "MCP" in demo.stdout
    assert calls == ["install"]

    private, calls = setup("--github", "alice")
    assert private.returncode == 0, private.stderr
    assert "https://github.com/alice/BookmarXiv-archive" in private.stdout
    assert '"phase": "new"' in private.stdout
    assert calls.count("install") == 1 and "user/repos" not in calls


def test_setup_refuses_local_override_or_wrong_account(setup, tmp_path):
    local, calls = setup("--github", "alice", BMXV_ARCHIVE=str(tmp_path / "private-canary"))
    assert local.returncode and "private-canary" not in local.stderr
    assert not calls

    wrong, calls = setup("--github", "other")
    assert wrong.returncode and "로그인 계정" in wrong.stderr
    assert calls == ["install", "user"]


@pytest.mark.parametrize("tool", ["uv", "gh"])
def test_bootstrap_rejects_bad_download_and_preserves_installed_tool(tmp_path, tool):
    import shutil

    commands = tmp_path / "commands"
    commands.mkdir()
    for name in ("mkdir", "mktemp", "rm", "sha256sum", "shasum"):
        if path := shutil.which(name):
            (commands / name).symlink_to(path)
    executable(commands / "uname", 'case "$1" in -s) echo Linux ;; -m) echo x86_64 ;; esac')
    executable(commands / "curl", """
while [ "$1" != -o ]; do shift; done
echo corrupted > "$2"
echo download >> "$HOME/events"
""")
    executable(commands / "tar", 'echo extracted >> "$HOME/events"')

    def install():
        return subprocess.run(
            ["/bin/sh", "scripts/bootstrap.sh", tool], cwd=ROOT, capture_output=True,
            env={"HOME": str(tmp_path), "PATH": str(commands)}, timeout=10,
        )

    assert install().returncode != 0
    binary = tmp_path / ".local" / "bin" / tool
    assert not list(binary.parent.iterdir())
    executable(binary, "exit 17")
    assert install().returncode == 0
    assert binary.read_text().endswith("exit 17")
    assert (tmp_path / "events").read_text().splitlines() == ["download"]
