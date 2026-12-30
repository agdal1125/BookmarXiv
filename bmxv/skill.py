"""Install skills that connect an ordinary Claude Code or Codex session to bmxv."""

import json
import os
import re
import shlex
import shutil
import sys
from pathlib import Path

from .i18n import language, tr
from .sources import SourceError

APPS = ("claude", "codex")
# The lookup skill reads. The save skill writes only after the user asks for it.
NAMES = ("bookmarxiv", "bookmarxiv-save")
MARKER = "<!-- bmxv:generated-skill; do not edit -->"


def _home(app: str) -> Path:
    if app == "claude":
        return Path(os.getenv("CLAUDE_CONFIG_DIR") or "~/.claude").expanduser()
    return Path("~/.agents").expanduser()


def detected() -> list[str]:
    """Return the assistants that appear to be installed for this user."""
    settings = {"claude": _home("claude"), "codex": Path(os.getenv("CODEX_HOME") or "~/.codex").expanduser()}
    return [app for app in APPS if shutil.which(app) or settings[app].is_dir()]


def _targets(apps: list[str]) -> list[Path]:
    """Return every skill file, refusing before any change if one belongs to someone else."""
    files = [_home(app) / "skills" / name / "SKILL.md" for app in apps for name in NAMES]
    for file in files:
        folder = file.parent
        ours = file.is_file() and not file.is_symlink() and MARKER in file.read_text(encoding="utf-8")
        if folder.is_symlink() or (folder.exists() and any(folder.iterdir()) and not ours):
            raise SourceError("A different skill already uses the name bookmarxiv or bookmarxiv-save. Nothing was changed")
    return files


def _join(words: list[str]) -> str:
    """Quote a command so the assistant's shell runs it unchanged."""
    if os.name != "nt":
        return shlex.join(words)
    # Claude Code and Codex may use PowerShell or Git Bash here. Both accept these forms.
    return " ".join(word if re.fullmatch(r"[\w:./+=-]+", word) else
                    shlex.quote(word) if re.search(r"[$`]", word) else f'"{word}"' for word in words)


def _render(name: str, app: str, path: Path | None, repo: str | None) -> str:
    location = ["--repo", repo] if repo else ["--archive", path.as_posix()]
    # The absolute interpreter works even when bmxv is not on the assistant's PATH.
    run = _join([Path(sys.executable).as_posix(), "-I", "-m", "bmxv", "--lang", language.get(), *location])
    # PowerShell treats a quoted program as text unless & comes first.
    call = f"& {run}" if os.name == "nt" and run[0] in "\"'" else run
    header = ["---", f"name: {name}"]
    if name == NAMES[0]:
        header.append("description: " + json.dumps(tr("skill_lookup_description"), ensure_ascii=False))
        body = tr("skill_lookup", run=run) + "\n\n" + tr("client_policy").strip()
        if app == "claude":
            # Reading saved tips should not interrupt every task with a permission prompt.
            header.append("allowed-tools:")
            header += [f"  - {json.dumps(f'Bash({run} {read})', ensure_ascii=False)}" for read in ("topics", "show *")]
            if os.name == "nt":
                header += [f"  - {json.dumps(f'PowerShell({call} {read})', ensure_ascii=False)}"
                           for read in ("topics", "show *")]
    else:
        header.append("description: " + json.dumps(tr("skill_save_description"), ensure_ascii=False))
        body = tr("skill_save", run=run)
    if call != run:
        body = tr("In PowerShell, put & and a space before each command below. In Git Bash, use it as written.") + "\n\n" + body
    return "\n".join([*header, "---", "", MARKER, "", body, ""])


def install(apps: list[str], path: Path | None, repo: str | None) -> list[Path]:
    """Write or refresh both skills for each app and return their files."""
    files = _targets(apps)
    contents = [_render(name, app, path, repo) for app in apps for name in NAMES]
    for file, text in zip(files, contents):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8", newline="\n")
    return files


def remove(apps: list[str]) -> list[Path]:
    """Delete only files generated here, keeping anything the user added beside them."""
    files = [file for file in _targets(apps) if file.exists()]
    for file in files:
        file.unlink()
        if not any(file.parent.iterdir()):
            file.parent.rmdir()
    return files
