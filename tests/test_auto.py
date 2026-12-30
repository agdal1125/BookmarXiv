"""X, GitHub and Claude are replaced. Collection, encryption, review and archive writes stay real."""

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen

import pytest
from cryptography.fernet import Fernet
from test_sync_cli import OWNER, REPO, remote  # noqa: F401

from bmxv import auto, cli, sources, sync
from bmxv.sources import SourceError

KEY = Fernet.generate_key().decode()
REVIEWER = """#!{python}
import json, sys
request = json.load(sys.stdin)
with open({log!r}, "a") as log:
    log.write(json.dumps([sys.argv[1:], request]) + "\\n")
ids = [p["url"].rsplit("/", 1)[-1] for p in request["bookmarks"]]
print(json.dumps({{"is_error": False, "structured_output": {{
    "skipped": [i for i in ids if i != "7"], "deferred": {{i: "link" for i in ids if i == "7"}}}}}}))
"""


class X:
    """Newest-first bookmarks with one-time refresh tokens."""

    def __init__(self):
        self.ids, self.refresh, self.calls = [], "r0", []
        self.size = 3

    def __call__(self, method, path, *, token=None, form=None):
        url = urlsplit(path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        self.calls.append((url.path, query))
        if form:
            if form["grant_type"] == "refresh_token" and form["refresh_token"] != self.refresh:
                raise SourceError("X connection expired. Run bmxv auto connect again")
            self.refresh = f"r{len(self.calls)}"
            return {"access_token": "access", "refresh_token": self.refresh}
        assert token == "access"
        users = {"users": [{"id": "1", "username": "Writer"}]}
        if url.path == "/2/users/me":
            return {"data": {"id": "9", "username": "Reader"}}
        if url.path == "/2/tweets":
            return {"data": [self.post(i) for i in query["ids"].split(",")], "includes": users}
        assert url.path == "/2/users/9/bookmarks"
        start = self.ids.index(query["pagination_token"][1:]) if "pagination_token" in query else 0
        page, rest = self.ids[start:start + self.size], self.ids[start + self.size:]
        meta = {"result_count": len(page)} | ({"next_token": "t" + rest[0]} if rest else {})
        return ({"data": [self.post(i) for i in page], "includes": users} if page else {}) | {"meta": meta}

    def post(self, key):
        return {"id": key, "author_id": "1", "text": f"tip {key}"}


@pytest.fixture
def world(remote, monkeypatch, tmp_path):  # noqa: F811
    if os.name == "nt":
        pytest.skip("auto run is for the Linux runner on GitHub Actions")
    x, trees = X(), {}
    branch = {}

    def github(path, *args, body=None):
        data = json.loads(body) if body else None
        if path.endswith("/git/trees"):
            trees["tree"] = data["tree"][0]["content"]
            return b'{"sha": "tree"}'
        if path.endswith("/git/commits"):
            assert data["parents"] == []
            return b'{"sha": "commit"}'
        if "/git/refs" in path:
            branch["state"] = trees["tree"]
            return b"{}"
        assert path == f"repos/{REPO}/contents/state?ref=bmxv-auto"
        from base64 import b64encode
        return json.dumps({"content": b64encode(branch["state"].encode()).decode()}).encode()

    log = tmp_path / "log"
    fake = tmp_path / "bin" / "claude"
    fake.parent.mkdir()
    fake.write_text(REVIEWER.format(python=sys.executable, log=str(log)))
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", str(fake.parent), prepend=":")
    monkeypatch.setenv("BMXV_X_KEY", KEY)
    monkeypatch.setattr(sources, "_github", github)
    monkeypatch.setattr(auto, "_x", x)
    monkeypatch.setattr(time, "sleep", lambda _: None)
    auto._save(REPO, KEY, {"client": "client", "refresh": "r0", "backlog": None, "dirty": True, "attempts": {}})

    def run(limit=4):
        monkeypatch.setenv("BMXV_X_KEY", KEY)
        monkeypatch.setattr(sys, "argv", ["bmxv", "--repo", REPO, "auto", "run", "--limit", str(limit)])
        before = len(log.read_text().splitlines()) if log.exists() else 0
        status = cli.main()
        lines = log.read_text().splitlines()[before:] if log.exists() else []
        return status, [p["url"].rsplit("/", 1)[-1] for line in lines for p in json.loads(line)[1]["bookmarks"]]

    run.x, run.branch, run.log, run.fake = x, branch, log, fake
    return run


def ids(*numbers):
    return [str(n) for n in numbers]


def test_backlog_new_posts_and_quiet_runs(world):
    world.x.ids = ids(*range(110, 100, -1))
    assert world() == (0, ids(*range(110, 104, -1)))
    world.x.ids = ids(112, 111, *range(110, 100, -1))
    # Two new posts at the top, then the older ones left from last time.
    assert world() == (0, ids(112, 111, 104, 103, 102))
    assert world() == (0, ids(101))
    world.x.calls.clear()
    assert world() == (0, [])
    assert len([p for p, _ in world.x.calls if p.endswith("/bookmarks")]) == 1
    assert set(sync._snapshot(REPO)[3].results) == set(world.x.ids)


def test_failed_review_misses_nothing(world):
    world.x.ids = ids(*range(110, 100, -1))
    real = world.fake.read_text()
    assert world()[0] == 0
    world.x.ids = ids(*range(120, 100, -1))
    world.fake.write_text("#!/bin/sh\nexit 1\n")
    assert world()[0] == 1
    world.fake.write_text(real)
    seen = set()
    for _ in range(8):
        status, reviewed = world()
        assert status == 0 and not seen & set(reviewed)
        seen |= set(reviewed)
    assert set(sync._snapshot(REPO)[3].results) == set(world.x.ids)


def test_deferred_posts_are_retried_a_limited_number_of_times(world):
    world.x.ids = ids(8, 7, 6)
    assert [world()[1] for _ in range(4)] == [ids(8, 7, 6), ids(7), ids(7), []]


def test_token_is_rotated_encrypted_and_hidden_from_the_reviewer(world, capfd):
    world.x.ids = ids(5)
    assert world()[0] == 0 and world()[0] == 0
    assert world.x.refresh not in world.branch["state"]
    assert auto._load(REPO, KEY)["refresh"] == world.x.refresh
    args, request = json.loads(world.log.read_text().splitlines()[0])
    assert args[args.index("--tools") + 1] == args[args.index("--allowedTools") + 1] == "WebSearch,WebFetch"
    assert OWNER not in json.dumps(request)
    out = "".join(capfd.readouterr())
    assert KEY not in out and world.x.refresh not in out and "tip 5" not in out


def test_wrong_account_stops_before_reading_bookmarks(world, monkeypatch):
    world.x.ids = ids(5)
    assert world()[0] == 0
    monkeypatch.setattr(auto, "_me", lambda token: ("8", "@other"))
    world.x.calls.clear()
    world.x.ids = ids(6, 5)
    assert world() == (1, [])
    assert not any("bookmarks" in p for p, _ in world.x.calls)


def test_wrong_key_does_not_spend_the_token(world, monkeypatch):
    monkeypatch.setenv("BMXV_X_KEY", Fernet.generate_key().decode())
    with pytest.raises(SourceError, match="Cannot read"):
        auto.run(REPO, 4)
    assert not world.x.calls


def test_api_page_becomes_capture_fields():
    page = {
        "data": [{"id": "5", "author_id": "1", "text": "short", "note_post": {"text": "long &amp; full\u202e"},
                  "attachments": {"media_keys": ["m", "v"]}, "referenced_posts": [{"type": "quoted", "id": "4"}],
                  "entities": {"urls": [{"expanded_url": "https://example.com/a"}, {"expanded_url": "http://bad"},
                                        {"expanded_url": "https://x.com/writer/status/5/photo/1"}]}}],
        "includes": {"users": [{"id": "1", "username": "writer"}],
                     "posts": [{"id": "4", "author_id": "1", "text": "quoted text"}],
                     "media": [{"media_key": "m", "url": "https://pbs.twimg.com/media/a.jpg"},
                               {"media_key": "v", "preview_image_url": "https://pbs.twimg.com/video/b.jpg"}]}}
    [post] = auto._posts(page)
    assert post.url == "https://x.com/writer/status/5"
    assert post.text == "long & full\n\n[quoted https://x.com/writer/status/4]\nquoted text"
    assert post.links == ["https://example.com/a"] and post.images == ["https://pbs.twimg.com/media/a.jpg"]


@pytest.mark.parametrize("genuine", [True, False])
def test_browser_callback_requires_the_matching_state(genuine, monkeypatch):
    forms = []
    monkeypatch.setattr(auto, "_x", lambda *a, form: forms.append(form) or {"access_token": "a", "refresh_token": "r"})
    clock = iter(range(0, 10000, 100))
    monkeypatch.setattr(auto.time, "monotonic", lambda: next(clock))

    def browse(url):
        query = parse_qs(urlsplit(url).query)
        assert query["code_challenge_method"] == ["S256"]
        state = query["state"][0] if genuine else "forged"

        def visit():
            try:
                urlopen(f"{auto.CALLBACK}?code=secret&state={state}", timeout=10).read()
            except OSError:
                pass
        threading.Thread(target=visit, daemon=True).start()

    monkeypatch.setattr(auto.webbrowser, "open", browse)
    if genuine:
        assert auto._authorize("client") == ("a", "r")
        assert forms[0]["code"] == "secret" and len(forms[0]["code_verifier"]) >= 43
    else:
        with pytest.raises(SourceError, match="not completed"):
            auto._authorize("client")
        assert not forms


def test_connect_installs_a_pinned_workflow_and_keeps_secrets_out_of_arguments(remote, monkeypatch, capsys):  # noqa: F811
    calls, stored = [], {}
    sha = "a" * 40

    def github(path, *args, body=None):
        calls.append((path, args, body))
        if "contents/.github" in path and body is None:
            raise SourceError("missing")
        return json.dumps({"sha": sha}).encode()

    def execute(argv, **options):
        assert options["input"].decode() not in " ".join(argv)
        stored[argv[3]] = options["input"].decode()
        return subprocess.CompletedProcess(argv, 0)

    token = "sk-ant-oat01-" + "z" * 40
    monkeypatch.setattr(sources, "_github", github)
    monkeypatch.setattr(auto, "execute", execute)
    monkeypatch.setattr(auto, "_authorize", lambda client: ("access", "refresh-canary"))
    monkeypatch.setattr(auto, "_x", X())
    monkeypatch.setattr(auto, "getpass", lambda _: token)
    monkeypatch.setattr(time, "sleep", lambda _: None)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    auto.connect(REPO, "client-id-123", "main")
    assert stored["CLAUDE_CODE_OAUTH_TOKEN"] == token and Fernet(stored["BMXV_X_KEY"])
    from base64 import b64decode
    [workflow] = [b64decode(json.loads(b)["content"]).decode() for p, _, b in calls if b and "contents/.github" in p]
    assert f"revision={sha}\n" in workflow and "--lang ko " in workflow
    assert not re.search(r"@[A-Z]+@", workflow)
    assert calls[-1][0].endswith("/dispatches")
    everything = repr(calls) + capsys.readouterr().out
    assert token not in everything and "refresh-canary" not in everything


def test_workflow_ships_with_the_package():
    text = Path(auto.__file__).with_name(auto.WORKFLOW).read_text()
    assert "repository.private == true" in text and "contents: write" in text


def test_connect_command_creates_the_default_archive(monkeypatch):
    seen = []
    monkeypatch.delenv("BMXV_ARCHIVE", raising=False)
    monkeypatch.setattr(sources, "personal_repo", lambda *, create=False: seen.append(create) or REPO)
    monkeypatch.setattr(auto, "connect", lambda *args: seen.append(args))
    monkeypatch.setattr(sys, "argv", ["bmxv", "auto", "connect", "--ref", "abc"])
    assert cli.main() == 0
    assert seen == [True, (REPO, None, "abc")]
