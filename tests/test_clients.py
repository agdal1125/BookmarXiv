from pathlib import Path
import json
import sys
import tomllib

import pytest

from bmxv.clients import POLICY, command


@pytest.mark.parametrize("app", ["claude", "codex"])
@pytest.mark.parametrize("demo", [True, False])
def test_launch_uses_command_scoped_stdio_only(tmp_path, app, demo, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    path = tmp_path / 'a "quoted" folder' / "archive.json"
    args = command(app, path, demo)
    assert args[0] == app
    if app == "claude":
        config = json.loads(args[args.index("--mcp-config") + 1])["mcpServers"]["bmxv"]
        policy = args[args.index("--append-system-prompt") + 1]
    else:
        pairs = [args[i+1] for i, arg in enumerate(args) if arg == "-c"]
        settings = tomllib.loads("\n".join(pairs))
        config = settings["mcp_servers"]["bmxv"]
        policy = settings["developer_instructions"]
    assert config["command"] == sys.executable
    assert config["args"][:3] == ["-I", "-m", "bmxv"]
    assert config["args"][3:] == (["mcp", "--demo"] if demo else ["--archive", str(path), "mcp"])
    assert policy == POLICY
    assert "list_topics" in policy and "read_guide" in policy
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("level", ["home", "project", "empty-variable"])
def test_codex_preserves_existing_instructions_without_copying_them_to_argv(tmp_path, monkeypatch, level):
    home = tmp_path / "user" / ".codex"
    project = tmp_path / "src"
    cwd = project / "app"
    cwd.mkdir(parents=True)
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("HOME", str(home.parent))
    monkeypatch.setenv("CODEX_HOME", "" if level == "empty-variable" else str(home))
    path = (project / ".codex" if level == "project" else home) / "config.toml"
    path.parent.mkdir(parents=True)
    contents = 'developer_instructions = "private rules"'
    path.write_text(contents)
    args = command("codex", tmp_path / "unused", True)
    assert "private rules" not in str(args)
    assert not any(arg.startswith("developer_instructions=") for arg in args)
    assert POLICY in args[-1]
    assert path.read_text() == contents


@pytest.mark.parametrize("app", ["claude", "codex"])
def test_cli_opens_demo_in_existing_app(app, tmp_path, monkeypatch):
    import os
    from bmxv.cli import main

    launched = []
    monkeypatch.setattr(sys, "argv", ["bmxv", app, "--demo"])
    monkeypatch.setattr(os, "execvp", lambda exe, args: launched.append((exe, args)))
    monkeypatch.chdir(tmp_path)
    assert main() == 0
    assert launched == [(app, command(app, tmp_path / "unused", True))]
    assert not list(tmp_path.iterdir())


def test_missing_client_names_the_dependency_and_never_receives_x_token(monkeypatch, capsys):
    import os
    from bmxv.cli import main

    def missing(executable, argv):
        assert "BMXV_X_TOKEN" not in os.environ
        assert "BMXV_X_TOKEN_FILE" not in os.environ
        raise FileNotFoundError

    monkeypatch.setenv("BMXV_X_TOKEN", "secret")
    monkeypatch.setenv("BMXV_X_TOKEN_FILE", "private-path")
    monkeypatch.setattr(sys, "argv", ["bmxv", "claude", "--demo"])
    monkeypatch.setattr(os, "execvp", missing)
    assert main() == 1
    error = capsys.readouterr().err
    assert "claude" in error and "secret" not in error


def test_private_repository_reader_takes_priority_over_local_path():
    args = command("claude", Path("/tmp/private-ignore"), False, repo="me/library")
    server = json.loads(args[args.index("--mcp-config") + 1])["mcpServers"]["bmxv"]
    assert server["args"][3:] == ["--repo", "me/library", "mcp"]
    demo_args = command("claude", Path("/tmp/private-ignore"), True, repo="me/library")
    assert "me/library" not in str(demo_args)


def test_codex_passes_gh_variable_names_only_to_remote_server(monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "private-canary")
    monkeypatch.setenv("GH_CONFIG_DIR", "/private-canary")
    monkeypatch.setenv("BMXV_X_TOKEN", "x-canary")
    args = command("codex", None, False, repo="me/library")
    assert "canary" not in str(args) and "BMXV_X_TOKEN" not in str(args)
    overrides = [args[i+1] for i, arg in enumerate(args) if arg == "-c"]
    server = tomllib.loads("\n".join(overrides))["mcp_servers"]["bmxv"]
    assert {"GH_TOKEN", "GH_CONFIG_DIR"} <= set(server["env_vars"])
    assert "GH_TOKEN" not in str(command("codex", None, True, repo="me/library"))
    assert "GH_TOKEN" not in str(command("codex", Path("archive.json"), False))
