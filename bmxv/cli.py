"""BookmarXiv command-line entry point."""

import argparse
import codecs
import io
import json
import os
import sys
from datetime import date
from pathlib import Path

from pydantic import ValidationError

from . import sources
from .i18n import LANGUAGES, document, language, tr
from .archive import Archive, Batch, apply, decide, guide, visible
from .preview import CHOICES, EXAMPLE_PROMPT, preview, read_prompt
from .store import example, read, update


class Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, allow_abbrev=False, add_help=False, **kwargs)
        self._positionals.title = tr("positional arguments")
        self._optionals.title = tr("options")
        self.add_argument("-h", "--help", action="help", help=tr("show this help message and exit"))

    def format_help(self):
        return super().format_help().replace("usage:", tr("usage:"), 1)

    def error(self, message):
        if language.get() == "en":
            super().error(message)
        self.exit(2, tr("Invalid arguments. Run {prog} --help.", prog=self.prog) + "\n")


def _arguments(default):
    # Only parse our own flags. The curator may have its own --lang and --help.
    argv = sys.argv[1:]
    stop = next((i for i, arg in enumerate(argv) if arg in ("--agent", "--")), len(argv))
    pre = Parser(prog="bmxv")
    pre.add_argument("--lang", default=default)
    before = argv[:stop]
    flags = [arg for arg in before if arg not in ("-h", "--help")]
    lang = pre.parse_known_args(flags)[0].lang
    if lang not in LANGUAGES:
        pre.exit(2, tr("Use --lang ko, en, ja or zh.") + "\n")
    return lang


def parse_args():
    parser = Parser(prog="bmxv", description=tr("BookmarXiv • your private library of cited tips"))
    parser.add_argument("--lang", choices=LANGUAGES, help=tr("output language (default ko, or BMXV_LANG)"))
    location = parser.add_mutually_exclusive_group()
    location.add_argument("--archive", type=Path, default=os.getenv("BMXV_ARCHIVE") or None,
                          help=tr("opt in to a local file (or set BMXV_ARCHIVE)"))
    location.add_argument("--repo", metavar="OWNER/PRIVATE",
                          help=tr("override the default private GitHub repo YOUR_LOGIN/BookmarXiv-archive"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help=tr("create or check your private archive"))
    commands.add_parser("curator", help=tr("print the instructions for your designated agent"))
    skill = commands.add_parser("skill", help=tr("install skills so ordinary Claude Code and Codex sessions use your archive"))
    skill.add_argument("action", choices=["install", "remove"], help=tr("install or refresh, or remove the skills"))
    skill.add_argument("--app", choices=["claude", "codex"], help=tr("only this assistant (default: every one found)"))
    sync = commands.add_parser("sync", help=tr("check, resume or run a private GitHub bookmark sync"))
    mode = sync.add_mutually_exclusive_group()
    mode.add_argument("--status", action="store_true", help=tr("show progress without private details (default)"))
    mode.add_argument("--request", action="store_true", help=tr("print the private request for a connected curator"))
    mode.add_argument("--apply", action="store_true", help=tr("commit one reviewed page from stdin"))
    mode.add_argument("--agent", nargs=argparse.REMAINDER, help=tr("trusted curator program and arguments, placed last"))
    sync.add_argument("--restart", action="store_true", help=tr("restart an expired cursor from the top"))
    sync.add_argument("--capture", metavar="FILE", help=tr("read a saved bookmark capture instead of opening X"))
    sync.add_argument("--owner", metavar="@HANDLE", help=tr("confirm your signed-in X handle when migrating an older archive"))
    sync.add_argument("--page-size", type=int, help=tr("bookmarks per page, 1–100 (default 10, up to 100 for --apply)"))
    schedule = sync.add_mutually_exclusive_group()
    schedule.add_argument("--every", type=int, metavar="MINUTES", help=tr("repeat in the foreground and save the interval"))
    schedule.add_argument("--watch", action="store_true", help=tr("repeat at the previously saved interval"))
    auto = commands.add_parser("auto", help=tr("collect and review new bookmarks on a schedule"))
    step = auto.add_subparsers(dest="step", required=True)
    link = step.add_parser("connect", help=tr("sign in once and turn on auto sync"))
    link.add_argument("--client-id", help=tr("OAuth 2.0 Client ID of your X app"))
    link.add_argument("--ref", default="main", help=tr("BookmarXiv branch or commit to run (default main)"))
    step.add_parser("run", help=tr("run one pass (used by GitHub Actions)")).add_argument(
        "--limit", type=int, default=20, help=tr("stop reading after about this many new bookmarks (default 20)"))
    step.add_parser("on", help=tr("resume the schedule"))
    step.add_parser("off", help=tr("pause the schedule"))
    rules = commands.add_parser("rules", help=tr("read or update the curator's private filtering rules"))
    edit = rules.add_mutually_exclusive_group()
    edit.add_argument("--set", action="store_true", help=tr("replace filtering rules from stdin"))
    edit.add_argument("--clear", action="store_true", help=tr("clear saved filtering rules"))
    demo = commands.add_parser("demo", help=tr("try a cited rewrite using fictional bookmarks, offline"))
    demo.add_argument("prompt", nargs="?", default=tr(EXAMPLE_PROMPT), help=tr("optional example task"))
    live = commands.add_parser("preview", help=tr("match a task from stdin against the selected archive"))
    for cmd in (demo, live):
        cmd.add_argument("--choice", choices=CHOICES, help=tr("accept, edit or keep the original"))
    commands.add_parser("schema", help=tr("show the JSON format for a reviewed batch"))
    capture = commands.add_parser("capture", help=tr("read a saved bookmarks page locally and print only the bookmark data"))
    capture.add_argument("file", nargs="+", help=tr("saved HTML or BookmarXiv JSON file, or - for stdin"))
    capture.add_argument("--match", action="append", default=[], metavar="WORD",
                         help=tr("keep posts with this word; repeat for any of several"))
    capture.add_argument("--exclude", action="append", default=[], metavar="WORD",
                         help=tr("drop posts with this word; repeatable"))
    capture.add_argument("--since", type=date.fromisoformat, metavar="YYYY-MM-DD",
                         help=tr("posted on or after this UTC date (not the bookmark date)"))
    capture.add_argument("--until", type=date.fromisoformat, metavar="YYYY-MM-DD",
                         help=tr("posted on or before this UTC date (not the bookmark date)"))
    capture.add_argument("--limit", type=int, metavar="N", help=tr("keep only the first N results"))
    clip = commands.add_parser("clip", help=tr("add one copied post to a capture file, text from stdin"))
    clip.add_argument("url", help=tr("link to the X post"))
    clip.add_argument("--account", metavar="@HANDLE", help=tr("your own X handle, needed for a new file"))
    clip.add_argument("--file", type=Path, default=Path("bmxv-bookmarks.json"),
                      help=tr("capture file to extend (default bmxv-bookmarks.json)"))
    triage = commands.add_parser("triage", help=tr("rank captured posts locally before an AI reviews them"))
    triage.add_argument("file", help=tr("saved HTML or BookmarXiv JSON file, or - for stdin"))
    triage.add_argument("--top", type=int, metavar="N", help=tr("keep only the first N results"))
    triage.add_argument("--new", action="store_true", help=tr("leave out posts already reviewed in the archive"))
    triage.add_argument("--output", type=Path, metavar="FILE",
                        help=tr("save the ranked posts as a new capture file"))
    commands.add_parser("import", help=tr("apply a reviewed batch")).add_argument("file", help=tr("JSON path or - for stdin"))
    commands.add_parser("topics", help=tr("list visible topics"))
    commands.add_parser("show", help=tr("read a cited guide")).add_argument("topic")
    find = commands.add_parser("find", help=tr("search saved tips by word, topic, status or author"))
    find.add_argument("words", nargs="*", metavar="WORD", help=tr("every word must match"))
    find.add_argument("--topic", help=tr("only this topic"))
    find.add_argument("--status", choices=["verified", "untested", "tested", "disputed"], help=tr("only this status"))
    find.add_argument("--author", metavar="@HANDLE", help=tr("only tips from this author's posts"))
    find.add_argument("--limit", type=int, metavar="N", help=tr("keep only the first N results"))
    stats = commands.add_parser("stats", help=tr("count saved tips and list what needs attention"))
    stats.add_argument("--stale-days", type=int, default=180, metavar="DAYS",
                       help=tr("flag tips not checked for more than this many days (default 180)"))
    for cmd in (triage, find, stats):
        cmd.add_argument("--json", action="store_true", help=tr("print JSON"))
    commands.add_parser("review", help=tr("list untested prompts and conflicts"))
    decision = commands.add_parser("decide", help=tr("record your choice for a tip or topic"))
    decision.add_argument("action", choices=["pass", "fail", "choose", "remove-topic"])
    decision.add_argument("key", help=tr("tip ID, or topic for remove-topic"))
    clients = {"mcp": "serve read-only guides over stdio", "claude": "open Claude Code with read-only guides",
               "codex": "open Codex with read-only guides"}
    for name, purpose in clients.items():
        client = commands.add_parser(name, help=tr(purpose))
        client.add_argument("--demo", action="store_true", help=tr("use fictional bookmarks"))
    for cmd in commands.choices.values():
        cmd.add_argument("--lang", choices=LANGUAGES, help=argparse.SUPPRESS)
    return parser.parse_args()


def load_batch(file: str) -> Batch:
    raw = sys.stdin.buffer.read() if file == "-" else Path(file).read_bytes()
    return Batch.model_validate_json(raw.removeprefix(codecs.BOM_UTF8))


def _triage(args, path, repo):
    from .capture import Capture, read_capture
    from .triage import as_json, rank, render
    if args.top is not None and args.top < 1:
        raise sources.SourceError("The limit must be at least 1")
    capture = read_capture(args.file)
    ranked = rank(capture.posts)
    total = len(ranked)
    if args.new:
        from .sync import _snapshot, known
        archive, state = _snapshot(repo)[::3] if repo else (read(path), None)
        reviewed = known(archive, state)
        ranked = [item for item in ranked if item.post.id not in reviewed]
    fresh = len(ranked)
    ranked = ranked[:args.top]
    if args.output:
        if not ranked:
            raise sources.SourceError("Every post was already reviewed. No file written")
        picked = Capture(format=capture.format, account=capture.account, posts=[item.post for item in ranked])
        try:
            # Never replace a file: the ranked subset could overwrite the full capture.
            fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            raise sources.SourceError("The output file already exists. Choose a new name") from None
        except OSError:
            raise sources.SourceError("Cannot write the output file. Check that its folder exists") from None
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(picked.model_dump_json(indent=2))
    if args.json:
        print(as_json(ranked))
        return
    print(tr("Posts: {total} · Already reviewed: {known} · Shown: {shown}",
             total=total, known=total - fresh, shown=len(ranked)))
    print(tr("Scores are a keyword-based guess at what to review first, not a fact check."))
    if ranked:
        print("\n" + render(ranked))


def run(args):
    if args.command == "auto" and args.step == "connect" and not args.archive and not args.repo:
        args.repo = sources.personal_repo(create=True)
    if args.command == "curator":
        print(document("CURATOR"), end="")
        return
    if args.command == "demo":
        return preview(example(), args.prompt, args.choice)
    if args.command == "skill" and args.action == "remove":
        return _skill(args, None, None)
    if args.command == "schema":
        print(json.dumps(Batch.model_json_schema(), indent=2))
        return
    if args.command == "capture":
        from .capture import read_capture
        from .filters import combine, narrow
        capture = narrow(combine([read_capture(file) for file in args.file]), match=args.match,
                         exclude=args.exclude, since=args.since, until=args.until, limit=args.limit)
        print(capture.model_dump_json())
        return
    if args.command == "clip":
        from .clip import clip
        total, result = clip(args.url, read_prompt(tr("Post text")), args.account, args.file)
        print(tr({"added": "Post added.", "updated": "Post updated.", "unchanged": "Post already saved."}[result]),
              tr("Posts in the capture file: {count}", count=total),
              sep="" if language.get() in {"ja", "zh"} else " ")
        return
    if args.command == "triage" and not args.new:
        return _triage(args, None, None)
    path = args.archive.expanduser().absolute() if args.archive and not args.repo else None
    repo = args.repo
    if not path and not repo and not getattr(args, "demo", False):
        repo = sources.personal_repo(create=args.command == "init")
    if args.command == "triage":
        return _triage(args, path, repo)
    if args.command == "sync":
        from .sync import run_sync
        return run_sync(repo, args)
    if args.command == "auto":
        from . import auto
        if not repo:
            raise sources.SourceError("Sync needs a private GitHub archive. Unset BMXV_ARCHIVE or use --repo")
        if args.step == "connect":
            return auto.connect(repo, args.client_id, args.ref)
        if args.step == "run":
            if args.limit < 1:
                raise sources.SourceError("--limit must be 1 or more")
            return auto.run(repo, args.limit)
        auto.switch(repo, args.step == "on")
        print(tr("Auto sync is on." if args.step == "on" else "Auto sync is paused."))
        return
    if args.command == "init":
        if repo:
            sources.remote(repo)
            print(tr("Private archive ready at {url}", url=f"https://github.com/{repo}"))
        else:
            update(path, lambda current: current)
            print(tr("Local archive ready."))
        return
    if args.command == "skill":
        return _skill(args, path, repo)
    if args.command in {"claude", "codex"}:
        from .clients import command, launch
        argv = command(args.command, path, args.demo, repo)
        # Older installations may still export credentials.
        for name in tuple(os.environ):
            if name.startswith("BMXV_X_"):
                os.environ.pop(name)
        try:
            return launch(argv)
        except FileNotFoundError:
            print(tr("Install {app} and sign in before launching it.", app=args.command), file=sys.stderr)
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
            print(tr(sources.publish(repo, batch)))
            return
        archive = update(path, lambda current: apply(current, batch))
        print(tr("Tips: {tips} · Topics: {topics}", tips=len(archive.tips),
                 topics=len({t.topic for t in archive.tips.values()})))
        return
    if args.command == "decide" or (args.command == "rules" and (args.set or args.clear)):
        if args.command == "rules":
            raw = None if args.clear else read_prompt(tr("New filtering rules")).strip()
            rules = Archive(rules=raw).rules

        def change(current):
            if args.command == "rules":
                return current.model_copy(update={"rules": rules})
            return decide(current, args.key, args.action)

        if repo:
            print(tr(sources.update(repo, change)))
        else:
            update(path, change)
            print(tr("Archive updated."))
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
        case "find":
            from .find import as_json, find, render
            tips = find(archive, args.words, topic=args.topic, status=args.status,
                        author=args.author, limit=args.limit)
            print(as_json(tips) if args.json else render(tips))
        case "stats":
            from .stats import render, summarize
            summary = summarize(archive, stale_days=args.stale_days)
            print(json.dumps(summary, ensure_ascii=False, indent=2) if args.json else render(summary))
        case "preview":
            if args.choice == "edit" and not sys.stdin.isatty():
                raise sources.SourceError("Editing needs an interactive terminal")
            prompt = read_prompt(tr("Task")).rstrip("\r\n")
            preview(archive, prompt, args.choice)
        case "review":
            for tip in archive.tips.values():
                if tip.status in {"disputed", "untested"}:
                    print(f"{tip.topic} / {tip.conflict or tr(tip.status)} / {tip.id}\n{tip.text}")
                    print(*tip.sources, *tip.evidence, sep="\n", end="\n\n")


def _skill(args, path, repo):
    from . import skill
    if args.action == "remove":
        files = skill.remove([args.app] if args.app else list(skill.APPS))
        done = "Skills removed." if files else "No bmxv skills to remove."
    else:
        apps = [args.app] if args.app else skill.detected()
        if not apps:
            raise sources.SourceError("No Claude Code or Codex found. Install one, or choose it with --app")
        # Check the archive now so a broken connection is not discovered mid-task.
        if repo:
            sources.remote(repo)
        else:
            read(path)
        files = skill.install(apps, path, repo)
        done = "Skills installed. Start claude or codex as usual."
    print(*files, tr(done), sep="\n")


def _use_utf8():
    """Windows pipes default to a legacy code page that cannot hold every post."""
    for stream, options in ((sys.stdin, {"encoding": "utf-8-sig"}), (sys.stdout, {"encoding": "utf-8", "newline": "\n"}),
                            (sys.stderr, {"encoding": "utf-8"})):
        if isinstance(stream, io.TextIOWrapper) and not stream.isatty():
            stream.reconfigure(**options)


def main():
    if os.name == "nt":
        _use_utf8()
    default = os.getenv("BMXV_LANG") or "ko"
    token = language.set(default if default in LANGUAGES else "ko")
    try:
        language.set(_arguments(default))
        return run(parse_args()) or 0
    except sources.SourceError as exc:
        print(tr(str(exc)), file=sys.stderr)
    except ValidationError as exc:
        issue = exc.errors(include_input=False, include_context=False, include_url=False)[0]
        loc = issue["loc"]
        where = ""
        if len(loc) > 1 and loc[0] == "tips" and isinstance(loc[1], int):
            where = tr(" at tip {number}", number=loc[1] + 1)
        print(tr("Invalid archive or review batch{where} ({reason}). Check bmxv schema.",
                 where=where, reason=issue["type"]), file=sys.stderr)
    except FileNotFoundError:
        print(tr("Missing input or archive. Try bmxv demo or import a reviewed batch."), file=sys.stderr)
    except (KeyError, ValueError, OSError, EOFError):
        print(tr("Cannot apply this request. Check the archive, ID and action."), file=sys.stderr)
    except KeyboardInterrupt:
        return 130
    finally:
        language.reset(token)
    return 1
