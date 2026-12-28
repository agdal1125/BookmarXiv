"""BookmarXiv command-line entry point."""

import argparse
import json
import os
import sys
from importlib.resources import files
from pathlib import Path

from pydantic import ValidationError

from . import sources
from .archive import Archive, Batch, apply, decide, guide, visible
from .preview import CHOICES, EXAMPLE_PROMPT, preview, read_prompt
from .store import example, read, update


def parse_args():
    parser = argparse.ArgumentParser(prog="bmxv", description="BookmarXiv • your private library of cited tips")
    location = parser.add_mutually_exclusive_group()
    location.add_argument("--archive", type=Path, default=os.getenv("BMXV_ARCHIVE") or None,
                          help="opt in to a local file (or set BMXV_ARCHIVE)")
    location.add_argument("--repo", metavar="OWNER/PRIVATE",
                          help="override the default private GitHub repo YOUR_LOGIN/BookmarXiv-archive")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="create or check your private archive")
    commands.add_parser("curator", help="print the instructions for your designated agent")
    sync = commands.add_parser("sync", help="check, resume or run a private GitHub bookmark sync")
    mode = sync.add_mutually_exclusive_group()
    mode.add_argument("--status", action="store_true", help="show progress without private details (default)")
    mode.add_argument("--request", action="store_true", help="print the private request for a connected curator")
    mode.add_argument("--apply", action="store_true", help="commit one reviewed page from stdin")
    mode.add_argument("--agent", nargs=argparse.REMAINDER, help="trusted curator program and arguments, placed last")
    sync.add_argument("--restart", action="store_true", help="restart an expired cursor from the top")
    sync.add_argument("--x-api", action="store_true", help="read X directly with a user token and send new posts to --agent")
    sync.add_argument("--page-size", type=int, help="bookmarks per page, 1–100 (default 10, up to 100 for --apply)")
    schedule = sync.add_mutually_exclusive_group()
    schedule.add_argument("--every", type=int, metavar="MINUTES", help="repeat in the foreground and save the interval")
    schedule.add_argument("--watch", action="store_true", help="repeat at the previously saved interval")
    rules = commands.add_parser("rules", help="read or update the curator's private filtering rules")
    edit = rules.add_mutually_exclusive_group()
    edit.add_argument("--set", action="store_true", help="replace filtering rules from stdin")
    edit.add_argument("--clear", action="store_true", help="clear saved filtering rules")
    demo = commands.add_parser("demo", help="try a cited rewrite using fictional bookmarks, offline")
    demo.add_argument("prompt", nargs="?", default=EXAMPLE_PROMPT, help="optional example task")
    live = commands.add_parser("preview", help="match a task from stdin against the selected archive")
    for cmd in (demo, live):
        cmd.add_argument("--choice", choices=CHOICES)
    commands.add_parser("schema", help="show the JSON format for a reviewed batch")
    x = commands.add_parser("x", help="read one private X bookmark page as JSON for the curator")
    x.add_argument("--cursor", help="resume from meta.next_token")
    x.add_argument("--page-size", type=int, default=100, help="request 1 to 100 posts per page")
    x.add_argument("--all", action="store_true", help="read remaining pages, one JSON object per line")
    commands.add_parser("import", help="apply a reviewed batch").add_argument("file", help="JSON path or - for stdin")
    commands.add_parser("topics", help="list visible topics")
    commands.add_parser("show", help="read a cited guide").add_argument("topic")
    commands.add_parser("review", help="list untested prompts and conflicts")
    decision = commands.add_parser("decide", help="record your choice for a tip or topic")
    decision.add_argument("action", choices=["pass", "fail", "choose", "remove-topic"])
    decision.add_argument("key", help="tip ID, or topic for remove-topic")
    for name, purpose in (("mcp", "serve over stdio"), ("claude", "open Claude Code"), ("codex", "open Codex")):
        client = commands.add_parser(name, help=purpose + " with read-only guides")
        client.add_argument("--demo", action="store_true", help="use fictional bookmarks")
    return parser.parse_args()


def load_batch(file: str) -> Batch:
    raw = sys.stdin.buffer.read() if file == "-" else Path(file).read_bytes()
    return Batch.model_validate_json(raw)


def read_x(args):
    token = sources.x_token()
    count = partial = 0
    try:
        for page in sources.x_pages(token, args.cursor, page_size=args.page_size):
            page.pop("account")
            print(json.dumps(page), flush=True)
            count += len(page["data"])
            partial += page.get("partial_errors", 0)
            if not args.all:
                break
    except (ValueError, OSError) as exc:
        print(f"X read incomplete after {count} posts. {exc}. Keep the last good cursor.", file=sys.stderr)
        return 1
    if partial:
        print(f"X coverage incomplete. Posts read: {count}. Partial errors: {partial}.", file=sys.stderr)
        return 1
    return 0


def run(args):
    if args.command == "curator":
        print(files("bmxv").joinpath("CURATOR.md").read_text(encoding="utf-8"), end="")
        return
    if args.command == "demo":
        return preview(example(), args.prompt, args.choice)
    if args.command == "schema":
        print(json.dumps(Batch.model_json_schema(), indent=2))
        return
    if args.command == "x":
        return read_x(args)
    path = args.archive.expanduser().absolute() if args.archive and not args.repo else None
    repo = args.repo
    if not path and not repo and not getattr(args, "demo", False):
        repo = sources.personal_repo(create=args.command == "init")
    if args.command == "sync":
        from .sync import run_sync
        return run_sync(repo, args)
    if args.command == "init":
        if repo:
            sources.remote(repo)
            print(f"Private archive ready at https://github.com/{repo}")
        else:
            update(path, lambda current: current)
            print("Local archive ready.")
        return
    if args.command in {"claude", "codex"}:
        from .clients import command
        argv = command(args.command, path, args.demo, repo)
        os.environ.pop("BMXV_X_TOKEN", None)
        os.environ.pop("BMXV_X_TOKEN_FILE", None)
        try:
            return os.execvp(argv[0], argv)
        except FileNotFoundError:
            print(f"Install {args.command} and sign in before launching it.", file=sys.stderr)
            return 1

    def load():
        if repo:
            return sources.remote(repo)[0]
        return read(path)

    if args.command == "mcp":
        from .server import serve
        return serve(example if args.demo else load)
    if args.command == "import":
        batch = load_batch(args.file)
        if repo:
            print(sources.publish(repo, batch))
            return
        archive = update(path, lambda current: apply(current, batch))
        print(f"Tips: {len(archive.tips)} · Topics: {len({t.topic for t in archive.tips.values()})}")
        return
    if args.command == "decide" or (args.command == "rules" and (args.set or args.clear)):
        if args.command == "rules":
            raw = None if args.clear else read_prompt("New filtering rules:").strip()
            rules = Archive(rules=raw).rules

        def change(current):
            if args.command == "rules":
                return current.model_copy(update={"rules": rules})
            return decide(current, args.key, args.action)

        if repo:
            print(sources.update(repo, change))
        else:
            update(path, change)
            print("Archive updated.")
        return
    archive = load()
    match args.command:
        case "rules":
            print(archive.rules or "")
        case "topics":
            for topic in sorted({t.topic for t in visible(archive)}):
                print(topic)
        case "show":
            print(guide(archive, args.topic), end="")
        case "preview":
            if args.choice == "edit" and not sys.stdin.isatty():
                raise ValueError("Editing needs an interactive terminal")
            prompt = read_prompt("Task:").rstrip("\r\n")
            preview(archive, prompt, args.choice)
        case "review":
            for tip in archive.tips.values():
                if tip.status in {"disputed", "untested"}:
                    print(f"{tip.topic} / {tip.conflict or tip.status} / {tip.id}\n{tip.text}")
                    print(*tip.sources, *tip.evidence, sep="\n", end="\n\n")


def main():
    try:
        return run(parse_args()) or 0
    except sources.SourceError as exc:
        print(f"{exc}.", file=sys.stderr)
    except ValidationError as exc:
        issue = exc.errors(include_input=False, include_context=False, include_url=False)[0]
        loc = issue["loc"]
        where = ""
        if len(loc) > 1 and loc[0] == "tips" and isinstance(loc[1], int):
            where = f" at tip {loc[1] + 1}"
        print(f"Invalid archive or review batch{where} ({issue['type']}). Check bmxv schema.", file=sys.stderr)
    except FileNotFoundError:
        print("Missing input or archive. Try bmxv demo or import a reviewed batch.", file=sys.stderr)
    except (KeyError, ValueError, OSError, EOFError):
        print("Cannot apply this request. Check the archive, ID and action.", file=sys.stderr)
    except KeyboardInterrupt:
        return 130
    return 1
