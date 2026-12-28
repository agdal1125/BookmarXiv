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
OWNER = "@reader"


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
    page = {"account": OWNER, "base": req["base"], "cursor": None, "next_cursor": "after:42",
            "ids": ["42"], "skipped": ["42"]}
    assert invoke(monkeypatch, "--apply", data=page) == 0
    assert invoke(monkeypatch, "--apply", data=page) == 0
    assert len(commits) == 1
    assert invoke(monkeypatch, "--status") == 0
    result = capsys.readouterr()
    assert CANARY not in result.out + result.err and "after:42" not in result.out + result.err
    assert json.loads(result.out.splitlines()[-1])["phase"] == "in_progress"
    assert invoke(monkeypatch, "--request") == 0
    request = json.loads(capsys.readouterr().out)
    assert request["cursor"] == "after:42" and request["known"] == ["42"]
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
        key, cursor = ("99", None) if request["cursor"] else ("42", "after:42")
        return {"account": OWNER, "ids": [key], "skipped": [key],
                "cursor": request["cursor"], "base": request["base"], "next_cursor": cursor}

    monkeypatch.setattr(runner, "invoke", agent)
    assert invoke(monkeypatch, "--agent", "my-agent", "--format", "json") == 1
    assert len(commits) == 1
    assert invoke(monkeypatch, "--agent", "my-agent") == 0
    assert calls == [None, "after:42", "after:42"] and len(commits) == 2
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["seen"] == 2


def test_watch_interval_travels_in_the_private_checkpoint(remote, monkeypatch):
    intervals = []

    def one_tick(job, minutes):
        intervals.append(minutes)
        job()

    monkeypatch.setattr(runner, "loop", one_tick)
    monkeypatch.setattr(runner, "invoke", lambda cmd, req: {
        "base": req["base"], "account": OWNER, "cursor": None, "next_cursor": None, "ids": [], "empty_confirmed": True})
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
result = {"base": r["base"], "cursor": r["cursor"], "account": "@reader",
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
    page = {"account": OWNER, "base": "0" * 40, "cursor": None, "next_cursor": "after:42",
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
    page = {"account": OWNER, "base": "0" * 40, "cursor": None, "next_cursor": "after:11",
            "ids": ["10", "11"], "tips": [tip], "skipped": ["11"], "gaps": {"10": ["quote"]}}
    assert invoke(monkeypatch, "--apply", data=page) == 0
    removal = Batch(removed=["https://x.com/renamed/status/10"])
    sources.publish(REPO, removal)
    assert sources.publish(REPO, removal) == "unchanged"
    assert len(commits) == 2
    assert source not in commits[-1]["BookmarXiv.md"] + commits[-1][".bmxv/archive.json"]
    assert invoke(monkeypatch, "--request") == 0
    request = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert request["known"] == ["11"] and request["cursor"] == "after:11"


def captured(tmp_path, handle="@Reader"):
    path = tmp_path / "input.json"
    path.write_text(json.dumps({"format": "bmxv-capture-1", "account": handle, "posts": [
        {"url": f"https://x.com/tips/status/{i}", "text": f"private-text-{i}"} for i in (11, 12, 13)
    ]}))
    return str(path)


def test_review_capture_resumes_skips_known_and_redacts_source(remote, tmp_path, monkeypatch, capsys):
    commits, _ = remote
    src = captured(tmp_path)
    calls = []

    def agent(cmd, request):
        assert request["language"] == "ko"
        assert "rules" in request and len(request["bookmarks"]) <= 2
        assert "known" not in request and "account" not in request
        calls.append([b["url"].split("/")[-1] for b in request["bookmarks"]])
        if len(calls) == 2:
            raise sources.SourceError("Curator command failed or timed out")
        return {"skipped": calls[-1]}

    monkeypatch.setattr(runner, "invoke", agent)
    args = ("--capture", src, "--page-size", "2", "--agent", "program")
    assert invoke(monkeypatch, *args) == 1
    assert invoke(monkeypatch, *args) == 0
    assert invoke(monkeypatch, *args) == 0
    assert calls == [["11", "12"], ["13"], ["13"]] and len(commits) == 2
    output = capsys.readouterr()
    assert "private-text" not in output.out + output.err + str(commits)
    report = json.loads(output.out.splitlines()[-1])
    assert report["seen"] == 3 and report["scope"] == "capture" and report["last_complete"] is None
    captured(tmp_path, "@unrelated")
    before = len(commits)
    assert invoke(monkeypatch, *args) == 1
    assert len(commits) == before and len(calls) == 3


def test_capture_requires_explicit_legacy_owner_and_checks_page(remote, tmp_path, monkeypatch, capsys):
    commits, saved = remote
    seed = {"account": OWNER, "base": "0" * 40, "cursor": None, "next_cursor": None,
            "ids": ["11"], "skipped": ["11"]}
    assert invoke(monkeypatch, "--apply", data=seed) == 0
    legacy = json.loads(saved["syncFile"]["text"])
    legacy.pop("scope")
    saved["syncFile"] = blob(json.dumps(legacy | {"account": "1234"}))
    path = captured(tmp_path)
    args = ("--capture", path, "--page-size", "2")
    assert invoke(monkeypatch, *args, "--request") == 1
    assert invoke(monkeypatch, *args, "--owner", "@wrong", "--request") == 1
    args += ("--owner", "@reader")
    assert invoke(monkeypatch, *args, "--request") == 0
    r = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert len(r["bookmarks"]) == 1 and r["bookmarks"][0]["text"] == "private-text-12"
    assert r["page"]["ids"] == ["11", "12"] and r["page"]["account"] == "@reader"
    page = r["page"] | {"skipped": ["12"]}
    assert invoke(monkeypatch, *args, "--apply", data=page | {"next_cursor": None}) == 1
    assert invoke(monkeypatch, *args, "--apply", data=page) == 0
    assert len(commits) == 2
    assert invoke(monkeypatch, "--request") == 1
    assert invoke(monkeypatch, "--request", "--restart") == 0
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["account"] == "@reader"
    original = json.loads(open(path).read())
    original["posts"][0]["text"] = "Updated"
    with open(path, "w") as stream:
        json.dump(original, stream)
    assert invoke(monkeypatch, "--request", "--capture", path) == 1
    assert len(commits) == 2


def test_browser_review_instructions_with_localized_request(remote, monkeypatch, capsys):
    for lang in ("ko", "en", "ja", "zh"):
        assert invoke(monkeypatch, "--request", "--lang", lang) == 0
        req = json.loads(capsys.readouterr().out)
        assert req["language"] == lang and "https://x.com/i/bookmarks" in req["instructions"]
        assert "BMXV_X_TOKEN" not in str(req)

def test_single_capture_cannot_be_applied_as_a_live_scan_or_after_edit(remote, tmp_path, monkeypatch, capsys):
    commits, _ = remote
    path = captured(tmp_path)
    assert invoke(monkeypatch, "--request", "--capture", path) == 0
    page = json.loads(capsys.readouterr().out)["page"]
    assert page["next_cursor"] is None
    response = page | {"skipped": page["ids"]}
    assert invoke(monkeypatch, "--apply", data=response) == 1
    with open(path) as stream:
        changed = json.load(stream)
    changed["posts"][0]["text"] = "replacement"
    with open(path, "w") as stream:
        json.dump(changed, stream)
    assert invoke(monkeypatch, "--apply", "--capture", path, data=response) == 1
    assert commits == []


def test_legacy_cursor_must_be_restarted_and_owner_confirmed(remote, monkeypatch, capsys):
    commits, saved = remote
    page = {"account": OWNER, "base": "0" * 40, "cursor": None, "next_cursor": "after:11",
            "ids": ["11"], "skipped": ["11"]}
    assert invoke(monkeypatch, "--apply", data=page) == 0
    legacy = json.loads(saved["syncFile"]["text"])
    saved["syncFile"] = blob(json.dumps(legacy | {"account": "1234"}))
    assert invoke(monkeypatch, "--request") == 1
    assert invoke(monkeypatch, "--request", "--owner", "@reader") == 1
    assert invoke(monkeypatch, "--request", "--owner", "@reader", "--restart") == 0
    req = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert req["account"] == OWNER and req["cursor"] is None
    assert len(commits) == 1


@pytest.mark.parametrize("bad", [
    {"next_cursor": "capture:abc:1"}, {"next_cursor": "after:41"}, {"account": "1234"},
    {"ids": [], "skipped": []}, {"ids": [], "skipped": [], "empty_confirmed": "yes"},
])
def test_browser_page_requires_handle_valid_cursor_and_confirmed_empty(remote, monkeypatch, bad):
    page = {"account": OWNER, "base": "0" * 40, "cursor": None, "next_cursor": None,
            "ids": ["11"], "skipped": ["11"]}
    assert invoke(monkeypatch, "--apply", data=page | bad) == 1
    assert not remote[0]


def test_curator_program_keeps_its_own_language_flags(remote, monkeypatch):
    def agent(cmd, request):
        assert cmd == ["program", "--lang", "en", "--help"]
        assert request["language"] == "zh"
        return {"account": OWNER, "base": request["base"], "cursor": None, "next_cursor": None,
                "ids": ["12"], "skipped": ["12"]}
    monkeypatch.setattr(runner, "invoke", agent)
    assert invoke(monkeypatch, "--lang", "zh", "--agent", "program", "--lang", "en", "--help") == 0
