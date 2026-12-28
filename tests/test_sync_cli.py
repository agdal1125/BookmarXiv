"""The agent and the APIs are replaceable. Parsing, merging and resuming stay real."""

import io
import json
import sys
from base64 import b64decode

import pytest

from bmxv import cli, runner, sources
from bmxv.archive import Archive, Batch

REPO = "alice/BookmarXiv-archive"
CANARY = "private-user-canary"
OWNER = "1234"


def blob(text):
    return {"isTruncated": False, "text": text}


@pytest.fixture
def remote(monkeypatch):
    saved = {"object": blob(Archive(rules=CANARY).model_dump_json()), "guideFile": None, "syncFile": None}
    revisions = []
    names = {".bmxv/archive.json": "object", "BookmarXiv.md": "guideFile", ".bmxv/sync.json": "syncFile"}

    def gh(query, variables):
        oid = f"{len(revisions):040x}"
        if "createCommitOnBranch" not in query:
            return {"repository": {**saved, "nameWithOwner": REPO, "visibility": "PRIVATE",
                                   "defaultBranchRef": {"name": "main", "target": {"oid": oid}}}}
        change = variables["input"]
        assert change["expectedHeadOid"] == oid
        files = {item["path"]: b64decode(item["contents"]).decode()
                 for item in change["fileChanges"]["additions"]}
        assert files.keys() == names.keys()
        for path, text in files.items():
            saved[names[path]] = blob(text)
        revisions.append(files)
        return {"createCommitOnBranch": {"commit": {"url": f"https://github.com/{REPO}/commit/{len(revisions):040x}"}}}

    monkeypatch.setattr(sources, "gh", gh)
    return revisions, saved


def invoke(monkeypatch, *args, data=None):
    monkeypatch.setattr(sys, "argv", ["bmxv", "--repo", REPO, "sync", *args])
    if data is not None:
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(json.dumps(data).encode())))
    return cli.main()


def test_native_connector_handoff_saves_zero_tip_progress_and_resumes(remote, monkeypatch, capsys):
    commits, _ = remote
    assert invoke(monkeypatch) == 0
    assert json.loads(capsys.readouterr().out)["phase"] == "new"
    assert invoke(monkeypatch, "--request") == 0
    req = json.loads(capsys.readouterr().out)
    assert req["rules"] == CANARY and req["cursor"] is None and req["known"] == []
    page = {"account": OWNER, "base": req["base"], "cursor": None, "next_cursor": "private-next",
            "ids": ["42"], "skipped": ["42"]}
    assert invoke(monkeypatch, "--apply", data=page) == 0
    assert invoke(monkeypatch, "--apply", data=page) == 0
    assert len(commits) == 1
    assert invoke(monkeypatch, "--status") == 0
    result = capsys.readouterr()
    assert CANARY not in result.out + result.err and "private-next" not in result.out + result.err
    assert json.loads(result.out.splitlines()[-1])["phase"] == "in_progress"
    assert invoke(monkeypatch, "--request") == 0
    request = json.loads(capsys.readouterr().out)
    assert request["cursor"] == "private-next" and request["known"] == ["42"]
    assert invoke(monkeypatch, "--apply", data={**page, "base":request["base"], "cursor":request["cursor"],
                                                "next_cursor":None, "ids":["43"], "skipped":["43"]}) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["phase"] == "complete" and status["seen"] == 2 and status["skipped"] == 2


def test_agent_executes_all_pages_and_retries_only_the_uncommitted_page(remote, monkeypatch, capsys):
    commits, _ = remote
    calls = []

    def agent(command, request):
        calls.append(request["cursor"])
        if len(calls) == 2:
            raise sources.SourceError("Agent unavailable")
        key, cursor = ("99", None) if request["cursor"] else ("42", "p2")
        return {"account": OWNER, "ids": [key], "skipped": [key],
                "cursor": request["cursor"], "base": request["base"], "next_cursor": cursor}

    monkeypatch.setattr(runner, "invoke", agent)
    assert invoke(monkeypatch, "--agent", "my-agent", "--format", "json") == 1
    assert len(commits) == 1
    assert invoke(monkeypatch, "--agent", "my-agent") == 0
    assert calls == [None, "p2", "p2"] and len(commits) == 2
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["seen"] == 2


def test_direct_x_api_never_rechecks_unchanged_rows_or_persists_raw_content(remote, monkeypatch, capsys):
    commits, _ = remote
    monkeypatch.setenv("BMXV_X_TOKEN", "token-canary")
    pages = []
    received = []

    def fetch(token, cursor, *, page_size):
        pages.append((cursor, page_size))
        yield {"data": [{"id":"80", "text":"raw-canary"}], "meta": {}, "includes": {}, "account":OWNER}

    def review(command, request):
        received.append(request["bookmarks"]["data"])
        return {"skipped": ["80"]}

    monkeypatch.setattr(sources, "x_pages", fetch)
    monkeypatch.setattr(runner, "invoke", review)
    for _ in range(2):
        assert invoke(monkeypatch, "--x-api", "--page-size", "5", "--agent", "read-only") == 0
    assert pages == [(None, 5)] * 2
    assert received == [[{"id":"80", "text":"raw-canary"}]]
    output = capsys.readouterr()
    assert all(s not in str(commits) + output.out + output.err for s in ("raw-canary", "token-canary"))


def test_watch_interval_travels_in_the_private_checkpoint(remote, monkeypatch):
    intervals = []

    def one_tick(job, minutes):
        intervals.append(minutes)
        job()

    monkeypatch.setattr(runner, "loop", one_tick)
    monkeypatch.setattr(runner, "invoke", lambda cmd, req: {
        "base": req["base"], "account": OWNER, "cursor": None, "next_cursor": None, "ids": []})
    assert invoke(monkeypatch, "--every", "65", "--agent", "program") == 0
    assert invoke(monkeypatch, "--watch", "--agent", "program") == 0
    assert intervals == [65, 65]


def test_second_scheduled_scan_picks_up_a_new_bookmark_without_reimporting_the_first(
    remote, monkeypatch, capsys
):
    commits, _ = remote
    curator = """
import json, sys
r = json.load(sys.stdin)
ids = ["10"] if not r["known"] else ["11", "10"]
result = {"base": r["base"], "cursor": r["cursor"], "account": "42",
          "next_cursor": None, "ids": ids, "tips": []}
for key in set(ids) - set(r["known"]):
    url = "https://x.com/example/status/" + key
    result["tips"].append({"id": "tip-" + key, "topic": "art", "text": "Step " + key,
                           "checked": r["date"], "status": "untested", "sources": [url],
                           "locations": {url: "Figure 1"}})
print(json.dumps(result))
"""
    expected = iter((1, 2))

    def tick(seconds):
        assert seconds == 60 and len(commits) == next(expected)
        if len(commits) == 2:
            raise KeyboardInterrupt

    monkeypatch.setattr(runner.time, "sleep", tick)
    assert invoke(monkeypatch, "--every", "1", "--agent", sys.executable, "-I", "-c", curator) == 130
    out, err = capsys.readouterr()
    reports = list(map(json.loads, out.splitlines()))
    assert not err and [r["kept"] for r in reports] == [1, 2]
    assert all(r["phase"] == "complete" and r["interval_minutes"] == 1 for r in reports)
    archive = sources.remote(REPO)[0]
    assert set(archive.tips) == {"tip-10", "tip-11"}
    assert CANARY not in out + commits[-1]["BookmarXiv.md"]


def test_corrupt_state_or_untrusted_page_never_writes(remote, monkeypatch, capsys):
    commits, saved = remote
    assert invoke(monkeypatch, "--apply", data={"rules": CANARY}) == 1
    saved["syncFile"] = blob('{"irrelevant":"' + CANARY + '"}')
    assert invoke(monkeypatch, "--status") == 1
    assert not commits
    output = capsys.readouterr()
    assert CANARY not in output.err + output.out


def test_page_size_applies_to_native_requests_and_responses(remote, monkeypatch, capsys):
    commits, _ = remote
    assert invoke(monkeypatch, "--request", "--page-size", "3") == 0
    assert json.loads(capsys.readouterr().out)["page_size"] == 3

    def oversized(cmd, request):
        assert request["page_size"] == 1
        return {"account": OWNER, "base": request["base"], "cursor": None,
                "next_cursor": None, "ids": ["1", "2"], "skipped": ["1", "2"]}

    monkeypatch.setattr(runner, "invoke", oversized)
    for size in ("1", "0", "101"):
        assert invoke(monkeypatch, "--page-size", size, "--agent", "program") == 1
    assert not commits


def test_rules_change_identifies_existing_tips_for_rereview(remote, monkeypatch, capsys):
    _, saved = remote
    source = "https://x.com/author/status/42"
    tip = {"id": "side", "topic": "lights", "text": "Use side lighting.", "status": "untested",
           "checked": "2026-12-01", "sources": [source], "locations": {source: "Figure 2"}}
    page = {"account": OWNER, "base": "0" * 40, "cursor": None, "next_cursor": "next",
            "ids": ["42"], "tips": [tip]}
    assert invoke(monkeypatch, "--apply", data=page) == 0
    saved["object"]["text"] = saved["object"]["text"].replace(CANARY, "new rules")
    assert invoke(monkeypatch, "--request") == 0
    request = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert request["cursor"] is None and request["known"] == []
    assert request["existing"][0]["id"] == tip["id"]
    assert request["existing"][0]["text"] == tip["text"]


def test_confirmed_unbookmark_clears_checkpoint_and_allows_rebookmark(remote, monkeypatch, capsys):
    commits, _ = remote
    source = "https://x.com/creator/status/10"
    tip = {"id": "frame", "topic": "video", "text": "Try a grid.", "status": "untested",
           "checked": "2026-12-01", "sources": [source], "locations": {source: "Figure 2"}}
    page = {"account": OWNER, "base": "0" * 40, "cursor": None, "next_cursor": "page-2",
            "ids": ["10", "11"], "tips": [tip], "skipped": ["11"], "gaps": {"10": ["quote"]}}
    assert invoke(monkeypatch, "--apply", data=page) == 0
    removal = Batch(removed=["https://x.com/renamed/status/10"])
    sources.publish(REPO, removal)
    assert sources.publish(REPO, removal) == "unchanged"
    assert len(commits) == 2
    assert source not in commits[-1]["BookmarXiv.md"] + commits[-1][".bmxv/archive.json"]
    assert invoke(monkeypatch, "--request") == 0
    request = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert request["known"] == ["11"] and request["cursor"] == "page-2"


def test_direct_curator_only_receives_and_can_cite_new_rows(remote, monkeypatch, capsys):
    commits, _ = remote
    monkeypatch.setenv("BMXV_X_TOKEN", "token")
    initial = {"account": OWNER, "base": "0" * 40, "cursor": None, "next_cursor": None,
               "ids": ["1"], "skipped": ["1"]}
    assert invoke(monkeypatch, "--apply", data=initial) == 0
    known = {"id": "1", "author_id": "10", "text": "old-post"}
    new = {"id": "2", "author_id": "20", "attachments": {"media_keys": ["m2"]},
           "referenced_posts": [{"id": "3", "type": "quoted"}]}
    includes = {"users": [{"id": "10"}, {"id": "20"}], "media": [{"media_key": "m1"}, {"media_key": "m2"}],
                "posts": [{"id": "3"}, {"id": "4"}]}
    accounts = iter(["4567", OWNER, OWNER])

    def fetch(*args, **kwargs):
        yield {"account": next(accounts), "meta": {}, "data": [known, new], "includes": includes}

    received = []

    def agent(command, request):
        received.append(request)
        return {"skipped": ["1", "2"] if len(received) == 1 else ["2"]}

    monkeypatch.setattr(sources, "x_pages", fetch)
    monkeypatch.setattr(runner, "invoke", agent)
    args = ("--x-api", "--agent", "agent")
    assert invoke(monkeypatch, *args) == 1 and not received
    assert invoke(monkeypatch, *args) == 1 and len(commits) == 1
    request = received[0]
    assert not request.keys() & {"base", "account", "cursor", "known"}
    assert request["bookmarks"] == {"data": [new], "includes": {
        "users": [{"id": "20"}], "media": [{"media_key": "m2"}], "posts": [{"id": "3"}]}}
    assert invoke(monkeypatch, *args) == 0
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["skipped"] == 2
