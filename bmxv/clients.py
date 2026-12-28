"""Build per-process command lines that attach bmxv to a coding agent."""

import json
import os
import sys
import tomllib
from pathlib import Path

from .i18n import language, tr


def _codex_instructions_set() -> bool:
    """Avoid replacing existing rules or copying private settings into argv."""
    home = Path(os.getenv("CODEX_HOME") or "~/.codex").expanduser()
    cwd = Path.cwd()
    configs = [Path("/etc/codex/config.toml"), home / "config.toml"]
    configs.extend(folder / ".codex/config.toml" for folder in (cwd, *cwd.parents))
    for file in configs:
        try:
            with file.open("rb") as stream:
                if "developer_instructions" in tomllib.load(stream):
                    return True
        except FileNotFoundError:
            continue
        except (ValueError, OSError):
            return True
    return False


def command(app: str, path: Path | None, demo: bool, repo: str | None = None) -> list[str]:
    """Return the argv that launches app with bmxv configured for that process only."""
    policy = tr("client_policy")
    server_args = ["-I", "-m", "bmxv", "--lang", language.get()]
    if demo:
        server_args += ["mcp", "--demo"]
    else:
        if repo:
            server_args += ["--repo", repo]
        elif path:
            server_args += ["--archive", str(path)]
        server_args.append("mcp")

    if app == "claude":
        server = {"command": sys.executable, "args": server_args}
        config = json.dumps({"mcpServers": {"bmxv": server}})
        return ["claude", "--mcp-config", config, "--append-system-prompt", policy]

    if app == "codex":
        settings = {
            "mcp_servers.bmxv.command": sys.executable,
            "mcp_servers.bmxv.args": server_args,
        }
        if repo and not demo:
            names = ("GH_TOKEN", "GITHUB_TOKEN", "GH_CONFIG_DIR", "XDG_CONFIG_HOME")
            settings["mcp_servers.bmxv.env_vars"] = [name for name in names if name in os.environ]
        argv = ["codex"]
        for key, value in settings.items():
            # TOML rejects the surrogate-pair escapes JSON uses for non-BMP characters.
            argv += ["-c", f"{key}={json.dumps(value, ensure_ascii=False)}"]
        if _codex_instructions_set():
            greeting = tr("Apply these rules for this session. Reply only 'BookmarXiv ready' and wait for my first task.")
            argv.append(greeting + "\n\n" + policy)
        else:
            argv += ["-c", "developer_instructions=" + json.dumps(policy)]
        return argv

    raise ValueError(f"unsupported app: {app!r}")
