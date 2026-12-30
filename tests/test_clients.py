from pathlib import Path
import json
import os
import sys
import tomllib

import pytest

from bmxv.clients import command, launch
from bmxv.i18n import tr
from bmxv.sources import SourceError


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
    assert config["args"][:5] == ["-I", "-m", "bmxv", "--lang", "ko"]
    assert config["args"][5:] == (["mcp", "--demo"] if demo else ["--archive", str(path), "mcp"])
    assert policy == tr("client_policy")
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
    monkeypatch.setenv("USERPROFILE", str(home.parent))
    monkeypatch.setenv("CODEX_HOME", "" if level == "empty-variable" else str(home))
    path = (project / ".codex" if level == "project" else home) / "config.toml"
    path.parent.mkdir(parents=True)
    contents = 'developer_instructions = "private rules"'
    path.write_text(contents)
    args = command("codex", tmp_path / "unused", True)
    assert "private rules" not in str(args)
    assert not any(arg.startswith("developer_instructions=") for arg in args)
    assert tr("client_policy") in args[-1]
    assert path.read_text() == contents


@pytest.mark.skipif(os.name == "nt", reason="Windows starts a child process instead")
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
    assert server["args"][5:] == ["--repo", "me/library", "mcp"]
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


@pytest.mark.parametrize("app", ["claude", "codex"])
def test_selected_language_reaches_the_client_and_server(app, tmp_path, monkeypatch):
    from bmxv.i18n import language

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("bmxv.clients._codex_instructions_set", lambda: False)
    token = language.set("ja")
    try:
        args = command(app, None, True)
        if app == "claude":
            config = json.loads(args[args.index("--mcp-config") + 1])["mcpServers"]["bmxv"]
            policy = args[args.index("--append-system-prompt") + 1]
        else:
            values = tomllib.loads("\n".join(args[i + 1] for i, x in enumerate(args) if x == "-c"))
            config = values["mcp_servers"]["bmxv"]
            policy = values["developer_instructions"]
        assert config["args"][3:5] == ["--lang", "ja"] and "採用" in policy
    finally:
        language.reset(token)


@pytest.mark.skipif(os.name != "nt", reason="Windows only")
def test_windows_launch_keeps_arguments_and_refuses_npm_shims(tmp_path, monkeypatch):
    monkeypatch.setattr("signal.signal", lambda *args: None)
    argument = '{"text": "한글\n& %PATH%"}'
    out = tmp_path / "out"
    script = "import pathlib, sys; pathlib.Path(sys.argv[1]).write_bytes(sys.argv[2].encode()); sys.exit(7)"
    assert launch([sys.executable, "-c", script, str(out), argument]) == 7
    assert out.read_bytes().decode() == argument

    (tmp_path / "codex.cmd").write_text("@echo off\n")
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(SourceError, match="npm"):
        launch(["codex"])
