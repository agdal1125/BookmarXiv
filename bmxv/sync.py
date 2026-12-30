"""Private, resumable reviews. Missing items never authorize source removal."""

import codecs
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, StringConstraints, TypeAdapter, model_validator

from . import runner, sources
from .archive import Archive, Batch, Fingerprint, Record, Tip, apply
from .capture import Handle, read_capture
from .i18n import language, tr
from .sources import SourceError

PostID = Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{0,18}$")]
Cursor = Annotated[str, StringConstraints(pattern=r"^[!-~]{1,2048}$")]
Revision = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{40}$")]
Gap = Literal["access", "media", "link", "thread", "quote", "transcript", "verification"]
Count = Annotated[int, Field(strict=True, ge=0)]


class Review(Record):
    tips: list[Tip] = []
    skipped: list[PostID] = []
    deferred: dict[PostID, Gap] = {}
    gaps: dict[PostID, Annotated[list[Gap], Field(min_length=1)]] = {}

    def reviewed_ids(self) -> set[str]:
        return _sources(self.tips) | set(self.deferred) | set(self.skipped)


class Page(Review):
    base: Revision
    account: Handle
    capture_hash: Fingerprint | None = None
    empty_confirmed: bool = Field(default=False, strict=True)
    cursor: Cursor | None
    next_cursor: Cursor | None
    ids: list[PostID] = Field(max_length=100)
    errors: Count = 0

    @model_validator(mode="after")
    def check_empty(self):
        if not self.ids and not self.errors and not self.empty_confirmed:
            raise ValueError("Confirm that the bookmarks page is empty")
        if self.empty_confirmed and (self.ids or self.cursor or self.next_cursor or self.errors or self.capture_hash):
            raise ValueError("Contradictory empty page")
        return self


class State(Record):
    format: Literal["bmxv-sync-1"]
    account: PostID | Handle
    scope: Literal["bookmarks", "capture"] = "bookmarks"
    rules_hash: Fingerprint
    cursor: Cursor | None
    cursors: list[Fingerprint]
    seen: set[PostID]
    results: dict[PostID, Literal["kept", "skipped", "deferred"]]
    gaps: dict[PostID, list[Gap]]
    errors: Count
    updated: AwareDatetime
    last_complete: AwareDatetime | None
    last_page: Fingerprint
    interval_minutes: Annotated[int, Field(strict=True, ge=1, le=525600)] | None = None

    @model_validator(mode="after")
    def consistent(self):
        if not (self.seen | self.gaps.keys()) <= self.results.keys():
            raise ValueError("incomplete checkpoint")
        if self.cursor and (not self.cursors or self.cursors[-1] != _digest(self.cursor)):
            raise ValueError("invalid checkpoint cursor")
        return self


def _digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def _sources(tips) -> set[str]:
    return {u.rsplit("/", 1)[-1] for tip in tips for u in tip.sources if u.startswith("https://x.com/")}


def known(archive: Archive, state: State | None) -> set[str]:
    """Which posts can be skipped without a new review under the current rules."""
    if state is None:
        return _sources(archive.tips.values())
    if state.rules_hash != _digest(archive.rules or ""):
        return set()
    return {k for k, v in state.results.items() if v != "deferred"}


def counts(state: State) -> dict[str, int]:
    result = Counter(state.results[k] for k in state.seen)
    return {"seen": len(state.seen), **{k: result[k] for k in ("kept", "skipped", "deferred")}}


def advance(archive: Archive, state: State | None, head: str, page: Page, now: datetime,
            *, interval: int | None = None, restart: bool = False,
            scope: str = "bookmarks") -> tuple[Archive, State]:
    """Validate a whole reviewed page before deriving any new archive or progress."""
    digest = _digest(page.model_dump_json())
    if state and digest == state.last_page:
        return archive, state
    if page.base != head:
        raise SourceError("Archive revision changed. Refresh the sync request")
    if state and page.account != state.account:
        raise SourceError("The X account differs from the one used for this archive")
    rules_hash = _digest(archive.rules or "")
    prev = state if state and state.rules_hash == rules_hash else None
    if page.cursor != (prev.cursor if prev and not restart else None):
        raise SourceError("Wrong page for this checkpoint. Refresh the sync request")
    cursors = list(prev.cursors) if prev and page.cursor else []
    if page.next_cursor:
        token = _digest(page.next_cursor)
        if token in cursors:
            raise SourceError("The bookmark cursor repeated")
        cursors.append(token)

    ids, skipped, deferred = set(page.ids), set(page.skipped), set(page.deferred)
    supplied = _sources(page.tips)
    if len(ids) != len(page.ids) or len(skipped) != len(page.skipped):
        raise SourceError("Duplicate bookmark IDs in this page")
    if any(not tip.sources or set(tip.locations) != set(tip.sources)
           or any(not url.startswith("https://x.com/") for url in tip.sources) for tip in page.tips):
        raise SourceError("Each tip must cite an X source and its passage")
    if skipped & deferred or supplied & (skipped | deferred):
        raise SourceError("A bookmark has multiple review outcomes")
    reviewed = page.reviewed_ids()
    if not (reviewed | set(page.gaps)) <= ids or ids - reviewed - known(archive, state):
        raise SourceError("Every new bookmark must have exactly one outcome on its own page")

    for tip in page.tips:
        old = archive.tips.get(tip.id)
        if (old and (old.topic, old.text) != (tip.topic, tip.text)) or (
            tip.id in archive.rejected and not archive.blocks_content(tip)
        ):
            raise SourceError("Reserved tip ID. Reuse the original content or select a new ID for different advice")
    updated = apply(archive, Batch(tips=page.tips))
    live = _sources(updated.tips.values())
    results = dict(prev.results) if prev else {}
    if state is None:
        for key in _sources(archive.tips.values()):
            if not key.startswith("0") and len(key) <= 19:
                results[key] = "kept"
    gaps = dict(prev.gaps) if prev else {}
    for key in page.ids:
        results[key] = "deferred" if key in deferred else "kept" if key in live else "skipped"
        if key in reviewed:
            gaps.pop(key, None)
    gaps.update(page.gaps)
    for key, reason in page.deferred.items():
        gaps[key] = list(dict.fromkeys([*gaps.get(key, []), reason]))
    seen = ids | (prev.seen if prev and page.cursor else set())
    errors = page.errors + (prev.errors if prev and page.cursor else 0)
    last_complete = state.last_complete if state else None
    if scope == "bookmarks" and not page.next_cursor and not errors and all(results[k] != "deferred" for k in seen):
        last_complete = now
    return updated, State(
        format="bmxv-sync-1", account=page.account, rules_hash=rules_hash, scope=scope,
        cursor=page.next_cursor, cursors=cursors, seen=seen, results=results, gaps=gaps,
        errors=errors, updated=now, last_complete=last_complete, last_page=digest,
        interval_minutes=interval if interval is not None else (state.interval_minutes if state else None),
    )


def _snapshot(repo: str):
    archive, branch, head, raw = sources.sync_snapshot(repo)
    try:
        return archive, branch, head, State.model_validate_json(raw) if raw is not None else None
    except ValueError:
        raise SourceError("Invalid private sync checkpoint. Restore its last good revision") from None


def _report(state: State | None, revision: str) -> dict:
    if state is None:
        return {"phase": "new", "revision": revision}
    phase = "in_progress" if state.cursor else "complete"
    totals = counts(state)
    if not state.cursor and (state.errors or totals["deferred"]):
        phase = "partial"
    return {
        "phase": phase, "scope": state.scope, "revision": revision, **totals, "errors": state.errors,
        "context_gaps": sum(k in state.gaps for k in state.seen),
        "gap_reasons": dict(Counter(reason for k in state.seen for reason in set(state.gaps.get(k, [])))),
        "updated": state.updated.isoformat(),
        "last_complete": state.last_complete.isoformat() if state.last_complete else None,
        "interval_minutes": state.interval_minutes,
    }


def _request(archive, state, head, restart, captured, page_size):
    cursor = state.cursor if state and not restart and state.rules_hash == _digest(archive.rules or "") else None
    instructions = tr("review_instructions") + "\n" + tr("capture_instructions" if captured else "browser_instructions")
    known_ids = known(archive, state)
    return {
        "language": language.get(), "instructions": instructions,
        "date": datetime.now(timezone.utc).date().isoformat(),
        "base": head, "cursor": cursor, "account": state.account if state else None, "page_size": page_size,
        "known": sorted(known_ids), "rules": archive.rules,
        "reserved_ids": sorted(archive.tips.keys() | archive.rejected),
        "existing": [
            t.model_dump(include={"id", "topic", "text", "sources", "conflict"})
            for t in archive.tips.values() if _sources([t]) - known_ids
        ],
        "topics": sorted({t.topic for t in archive.tips.values()}),
        "excluded_topics": sorted(archive.excluded),
        "response_schema": (Review if captured else Page).model_json_schema(),
    }


def _capture_page(request, capture, digest, size):
    offset = 0
    if cursor := request["cursor"]:
        prefix, _, index = cursor.rpartition(":")
        if prefix != f"capture:{digest}" or not index.isdecimal() or len(index) > 10:
            raise SourceError("Capture changed. Use --restart for the new file")
        offset = int(index)
    posts = capture.posts[offset:offset + size]
    if not posts:
        raise SourceError("Capture changed. Use --restart for the new file")
    end = offset + len(posts)
    known_ids = set(request["known"])
    new = [p for p in posts if p.id not in known_ids]
    fresh = {p.url for p in new}
    page = {
        "base": request["base"], "cursor": request["cursor"], "account": capture.account,
        "capture_hash": digest,
        "ids": [p.id for p in posts],
        "next_cursor": f"capture:{digest}:{end}" if end < len(capture.posts) else None,
    }
    payload = {k: v for k, v in request.items() if k not in {"base", "cursor", "account", "known"}}
    payload["existing"] = [t for t in request["existing"] if fresh.intersection(t["sources"])]
    payload["bookmarks"] = [p.model_dump() for p in new]
    return page, payload


def _review_capture(args, request, capture, digest, incoming):
    meta, payload = _capture_page(request, capture, digest, args.page_size)
    if args.request:
        payload["page"] = meta
        payload["response_schema"] = Page.model_json_schema()
        print(json.dumps(payload, ensure_ascii=False))
        return None
    fresh = {p["url"] for p in payload["bookmarks"]}
    if incoming is None:
        result = runner.invoke(args.agent, payload) if fresh else {}
        incoming = Page(**meta, **Review.model_validate(result).model_dump())
    if any(getattr(incoming, key) != value for key, value in meta.items()):
        raise SourceError("Use the supplied capture page without changing the account, IDs or cursor")
    expected = {url.rsplit("/", 1)[-1] for url in fresh}
    if (incoming.reviewed_ids() != expected or not incoming.gaps.keys() <= expected
            or any(not set(tip.sources) <= fresh for tip in incoming.tips)):
        raise SourceError("Curator must review only the supplied bookmarks")
    return incoming


def _scan(repo, args, interval=None):
    restart = args.restart
    capture = read_capture(args.capture) if args.capture else None
    digest = _digest(capture.model_dump_json()) if capture else None
    scope = "capture" if capture else "bookmarks"
    while True:
        archive, branch, head, state = _snapshot(repo)
        if not args.agent and not args.request and not args.apply:
            print(json.dumps(_report(state, head)))
            return
        legacy = state and not state.account.startswith("@")
        if not args.owner and (legacy or (not state and archive.tips)):
            raise SourceError("Use --owner @handle to confirm the account for this legacy archive")
        if legacy and state.cursor and not restart:
            raise SourceError("Start the browser import with --restart to replace the old cursor")
        if state and args.owner:
            if state.account.startswith("@") and state.account != args.owner:
                raise SourceError("The X account differs from the one used for this archive")
            state = state.model_copy(update={"account": args.owner})
        owner = state.account if state else args.owner
        if capture and owner and owner != capture.account:
            raise SourceError("X account mismatch. No posts sent to the curator")
        if (capture and args.agent and not restart and state and state.scope == "capture" and not state.cursor
                and not state.errors and not legacy and interval in (None, state.interval_minutes)
                and state.seen == {p.id for p in capture.posts} and state.seen <= known(archive, state)):
            print(json.dumps(_report(state, head)))
            return
        page = Page.model_validate_json(sys.stdin.buffer.read().removeprefix(codecs.BOM_UTF8)) if args.apply else None
        if page and page.capture_hash != digest:
            raise SourceError("Use the same --capture file for the request and the review")
        if page and state and _digest(page.model_dump_json()) == state.last_page:
            print(json.dumps(_report(state, head)))
            return
        if state and state.cursor and not restart and state.scope != scope:
            raise SourceError("Do not mix a live scan and a saved capture. Use --restart")
        if not page or capture:
            req = _request(archive, state, head, restart, bool(capture), args.page_size)
            req["account"] = owner
            if capture:
                page = _review_capture(args, req, capture, digest, page)
                if page is None:
                    return
            elif args.request:
                print(json.dumps(req, ensure_ascii=False))
                return
            else:
                page = Page.model_validate(runner.invoke(args.agent, req))
        if not capture and (page.capture_hash or (page.next_cursor and (
                not page.ids or page.next_cursor != f"after:{page.ids[-1]}"))):
            raise SourceError("Wrong page for this checkpoint. Refresh the sync request")
        if owner and page.account != owner:
            raise SourceError("The X account differs from the one used for this archive")
        if len(page.ids) > args.page_size:
            raise SourceError("The reviewed page exceeds --page-size")
        updated, progress = advance(archive, state, head, page, datetime.now(timezone.utc),
                                    interval=interval, restart=restart, scope=scope)
        if progress == state:
            print(json.dumps(_report(progress, head)))
            return
        url = sources._commit(repo, branch, head, updated, checkpoint=progress.model_dump_json() + "\n")
        result = _report(progress, url.rsplit("/", 1)[-1])
        result["commit"] = url
        print(json.dumps(result), flush=True)
        if args.apply or not progress.cursor:
            return
        restart = False


def run_sync(repo, args):
    if not repo:
        raise SourceError("Sync needs a private GitHub archive. Unset BMXV_ARCHIVE or use --repo")
    if args.page_size is None:
        args.page_size = 100 if args.apply and not args.capture else 10
    if not 1 <= args.page_size <= 100:
        raise SourceError("--page-size must be between 1 and 100")
    scheduled = args.watch or args.every is not None
    if args.owner is not None:
        try:
            args.owner = TypeAdapter(Handle).validate_python(args.owner)
        except ValueError:
            raise SourceError("Enter a valid X handle such as @reader") from None
    if args.capture and not (args.agent or args.request or args.apply):
        raise SourceError("A saved capture needs --request, --apply or --agent")
    if args.capture == "-" and (args.apply or scheduled):
        raise SourceError("Use a file path with --apply or repeated sync")
    if (args.owner or args.restart) and not (args.agent or args.request or args.apply):
        raise SourceError("Select --request, --apply or --agent first")
    if (scheduled or args.agent is not None) and not args.agent:
        raise SourceError("Provide the trusted --agent command last")
    if scheduled:
        if args.restart:
            raise SourceError("Use --restart for a single recovery run before scheduling")
        minutes = args.every
        if minutes is None:
            state = _snapshot(repo)[3]
            if not state or not state.interval_minutes:
                raise SourceError("Set the first interval with --every MINUTES")
            minutes = state.interval_minutes
        if not 1 <= minutes <= 525600:
            raise SourceError("The interval must be between 1 and 525600 minutes")
        return runner.loop(lambda: _scan(repo, args, minutes), minutes)
    return _scan(repo, args)
