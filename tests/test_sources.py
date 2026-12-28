import json
import subprocess
from base64 import b64decode
from pathlib import Path

import httpx
import pytest

from bmxv.archive import Archive, Batch
from bmxv.sources import GUIDE_HEADER, publish, remote, x_pages

TOKEN = "secret-token"
ME = {"data": {"id": "42"}}
FIRST = {"data": [{"id": "1", "text": "one"}], "meta": {"next_token": "a"}}
LAST = {"data": [{"id": "2", "text": "two"}], "meta": {}}
ERRORS = {"errors": [{"title": "Forbidden"}]}

REPO = "owner/private"
OID = "a" * 40
URL = f"https://github.com/{REPO}/commit/{OID}"
BATCH = Batch.model_validate_json(Path("bmxv/example.json").read_text())
REPOSITORY = {
    "nameWithOwner": REPO,
    "visibility": "PRIVATE",
    "defaultBranchRef": {"name": "main", "target": {"oid": OID}},
    "object": None,
    "guideFile": None,
}


def reply(payload, status=200):
    return httpx.Response(status, json=payload)


def mock_x(monkeypatch, *responses):
    client, queue, requests = httpx.Client, iter(responses), []

    def handler(request):
        requests.append(request)
        return next(queue)

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(httpx, "Client", lambda **kw: client(transport=transport, **kw))
    return requests


def blob(text, truncated=False):
    return {"object": {"text": text, "isTruncated": truncated}}


def mock_gh(monkeypatch, repository):
    commits = []

    def gh(query, variables):
        if "createCommitOnBranch" in query:
            commits.append(variables["input"])
            return {"createCommitOnBranch": {"commit": {"url": URL}}}
        return {"repository": repository}

    monkeypatch.setattr("bmxv.sources.gh", gh)
    return commits


def test_x_pages_paginates_read_only(monkeypatch):
    requests = mock_x(monkeypatch, reply(ME), reply(FIRST), reply(LAST))
    pages = list(x_pages(TOKEN, "start"))
    assert all(p["account"] == "42" for p in pages)
    assert [page["data"] for page in pages] == [FIRST["data"], LAST["data"]]
    assert [r.url.path for r in requests] == ["/2/users/me"] + ["/2/users/42/bookmarks"] * 2
    assert [r.url.params.get("pagination_token") for r in requests] == [None, "start", "a"]
    params = requests[1].url.params
    fields = set(params["post.fields"].split(","))
    assert {"note_post", "article", "attachments"} <= fields
    assert fields.isdisjoint({"author_id", "referenced_posts"})
    assert {"author_id", "referenced_posts", "attachments.media_keys", "article.media_entities"} <= set(
        params["expansions"].split(",")
    )
    assert {(r.method, r.url.host) for r in requests} == {("GET", "api.x.com")}
    assert {r.headers["Authorization"] for r in requests} == {f"Bearer {TOKEN}"}


@pytest.mark.parametrize("bad", [
    reply(LAST, 302), reply(LAST, 429), httpx.Response(200, content=b"{"), reply([]),
    reply({"data": {}, "meta": {}}), reply(ERRORS), reply(FIRST),
], ids=["redirect", "status", "not-json", "not-object", "bad-data", "errors", "repeated-cursor"])
def test_x_pages_never_yields_failing_page(monkeypatch, bad):
    mock_x(monkeypatch, reply(ME), reply(FIRST), bad)
    pages = x_pages(TOKEN)
    assert next(pages)["data"] == FIRST["data"]
    with pytest.raises((ValueError, OSError)) as error:
        next(pages)
    assert TOKEN not in str(error.value)


@pytest.mark.parametrize("bad", [reply(ME, 401), reply({"data": {}}), reply(ME | ERRORS)],
                         ids=["status", "missing-id", "errors"])
def test_x_pages_stops_when_user_lookup_fails(monkeypatch, bad):
    requests = mock_x(monkeypatch, bad)
    with pytest.raises((ValueError, OSError)):
        list(x_pages(TOKEN))
    assert len(requests) == 1


@pytest.mark.parametrize("page", [
    {"data": [{}], "meta": {}},
    {"data": [{"id": 2}], "meta": {}},
    {"data": [{"id": "bad"}], "meta": {}},
    {"data": [{"id": "1"}], "meta": {"result_count": 2}},
])
def test_x_does_not_yield_malformed_post_or_inconsistent_count(monkeypatch, page):
    mock_x(monkeypatch, reply(ME), reply(page))
    with pytest.raises(ValueError):
        list(x_pages(TOKEN))


def test_remote_without_archive_is_empty(monkeypatch):
    mock_gh(monkeypatch, REPOSITORY)
    assert remote(REPO) == (Archive(), "main", OID)


@pytest.mark.parametrize("missing", ["object", "guideFile"])
def test_incomplete_snapshot_cannot_replace_an_existing_archive(monkeypatch, missing):
    commits = mock_gh(monkeypatch, {k: v for k, v in REPOSITORY.items() if k != missing})
    with pytest.raises(ValueError):
        publish(REPO, BATCH)
    assert not commits


def test_will_not_overwrite_guide_if_archive_is_missing(monkeypatch):
    commits = mock_gh(monkeypatch, REPOSITORY | {
        "guideFile": {"text": GUIDE_HEADER + "\nprevious data", "isTruncated": False}
    })
    with pytest.raises(ValueError):
        publish(REPO, BATCH)
    assert not commits


@pytest.mark.parametrize("field", ["object", "guideFile"])
def test_large_private_archive_reads_the_exact_blob_when_graphql_truncates(monkeypatch, field):
    from bmxv.store import example

    data = example().model_dump_json()
    body = (data if field == "object" else GUIDE_HEADER + "\n안녕").encode()
    partial = {"text": "cut off", "isTruncated": True, "oid": OID, "byteSize": len(body)}
    repo = REPOSITORY | blob(data) | {field: partial}
    commands = []

    def fetch(command, **kwargs):
        commands.append(command)
        if "graphql" in command:
            query = json.loads(kwargs["input"])["query"]
            assert "byteSize" in query and query.count("oid") >= 3
            output = json.dumps({"data": {"repository": repo}}).encode()
        else:
            assert f"repos/{REPO}/git/blobs/{OID}" in command
            assert "application/vnd.github.raw+json" in " ".join(command)
            output = body
        return subprocess.CompletedProcess(command, 0, output, b"")

    monkeypatch.setattr(subprocess, "run", fetch)
    assert remote(REPO)[0] == example()
    assert len(commands) == 2


@pytest.mark.parametrize(("response", "size"), [(b"{}", 100), (b"\xff", 1)])
def test_partial_or_invalid_raw_blob_never_replaces_the_archive(monkeypatch, response, size):
    partial = {"isTruncated": True, "text": "", "oid": OID, "byteSize": size}
    commits = mock_gh(monkeypatch, REPOSITORY | {"object": partial})
    calls = []

    def short_read(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, response, b"")

    monkeypatch.setattr(subprocess, "run", short_read)
    with pytest.raises(ValueError):
        publish(REPO, BATCH)
    assert len(calls) == 1 and not commits
    partial["oid"] = "../other"
    with pytest.raises(ValueError):
        publish(REPO, BATCH)
    assert len(calls) == 1 and not commits


def test_untrusted_destination_never_triggers_blob_fetch(monkeypatch):
    partial = {"isTruncated": True, "oid": OID, "byteSize": 1024}
    mock_gh(monkeypatch, REPOSITORY | {"visibility": "PUBLIC", "object": partial})
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("unexpected read"))
    with pytest.raises(ValueError, match="private"):
        remote(REPO)


@pytest.mark.parametrize("repository", [
    None, REPOSITORY | {"visibility": "PUBLIC"}, REPOSITORY | {"nameWithOwner": "other/repo"},
    REPOSITORY | {"defaultBranchRef": None}, REPOSITORY | blob("{"), REPOSITORY | blob(None),
    REPOSITORY | blob(Archive().model_dump_json(), truncated=True),
], ids=["missing", "public", "renamed", "no-branch", "bad-json", "no-text", "truncated"])
def test_publish_refuses_unsafe_remote(monkeypatch, repository):
    commits = mock_gh(monkeypatch, repository)
    with pytest.raises((ValueError, OSError)):
        publish(REPO, BATCH)
    assert commits == []


def test_published_guide_links_only_to_visible_sections(monkeypatch):
    commits = mock_gh(monkeypatch, REPOSITORY)
    tip = BATCH.tips[0].model_copy(update={"related": ["interview-notes", "missing"]})
    publish(REPO, Batch(tips=[tip, BATCH.tips[-1]]))
    additions = commits[0]["fileChanges"]["additions"]
    guide = next(b64decode(item["contents"]).decode() for item in additions if item["path"] == "BookmarXiv.md")
    index = guide.split("# interview-notes\n", 1)[0]
    assert "[interview-notes](#interview-notes)" in index
    assert "[rendering-stills](#rendering-stills)" in index
    assert "Related topics: [interview-notes](#interview-notes)" in guide
    assert "# interview-notes\n" in guide and "](#missing)" not in guide


def test_publish_commits_once_then_is_unchanged(monkeypatch):
    commits = mock_gh(monkeypatch, REPOSITORY)
    assert publish(REPO, BATCH) == URL
    [commit] = commits
    assert commit["expectedHeadOid"] == OID
    assert commit["branch"] == {"repositoryNameWithOwner": REPO, "branchName": "main"}
    additions = commit["fileChanges"]["additions"]
    files = {f["path"]: b64decode(f["contents"]).decode() for f in additions}
    assert files.keys() == {".bmxv/archive.json", "BookmarXiv.md"} and all(files.values())

    text = files[".bmxv/archive.json"]
    commits = mock_gh(monkeypatch, REPOSITORY | blob(text))
    assert remote(REPO)[0] == Archive.model_validate_json(text)
    assert publish(REPO, BATCH) == "unchanged"
    assert commits == []


def invoke(monkeypatch, *args):
    import sys
    from bmxv.cli import main

    monkeypatch.setattr(sys, "argv", ["bmxv", *args])
    return main()


def test_public_destination_explains_refusal(monkeypatch, capsys):
    commits = mock_gh(monkeypatch, REPOSITORY | {"visibility": "PUBLIC"})
    assert invoke(monkeypatch, "--repo", REPO, "topics") == 1
    assert "private" in capsys.readouterr().err.lower()
    assert not commits


def test_x_reader_can_stop_after_one_page_and_resume(monkeypatch, capsys):
    monkeypatch.setenv("BMXV_X_TOKEN", TOKEN)
    requests = mock_x(monkeypatch, reply(ME), reply(FIRST), reply(ME), reply(LAST))
    assert invoke(monkeypatch, "x") == 0
    assert len(requests) == 2
    first = capsys.readouterr()
    assert json.loads(first.out)["meta"]["next_token"] == "a"
    assert TOKEN not in first.out + first.err
    assert invoke(monkeypatch, "x", "--cursor", "a") == 0
    assert requests[-1].url.params["pagination_token"] == "a"


def test_small_real_sample_can_use_the_api_without_a_bot(monkeypatch, capsys):
    monkeypatch.setenv("BMXV_X_TOKEN", TOKEN)
    requests = mock_x(monkeypatch, reply(ME), reply(FIRST))
    assert invoke(monkeypatch, "x", "--page-size", "3") == 0
    assert len(requests) == 2
    assert requests[-1].url.params["max_results"] == "3"
    assert json.loads(capsys.readouterr().out)["data"] == FIRST["data"]
    for invalid in [0, 101]:
        with pytest.raises(ValueError):
            next(x_pages(TOKEN, page_size=invalid))
    assert len(requests) == 2


@pytest.mark.parametrize("args", [[], ["--all"]])
def test_partial_x_expansion_keeps_posts_and_next_cursor(monkeypatch, capsys, args):
    monkeypatch.setenv("BMXV_X_TOKEN", TOKEN)
    requests = mock_x(monkeypatch, reply(ME), reply(FIRST | ERRORS), reply(LAST))
    assert invoke(monkeypatch, "x", *args) == 1
    out, err = capsys.readouterr()
    pages = list(map(json.loads, out.splitlines()))
    assert pages[0] == FIRST | {"includes": {}, "partial_errors": 1}
    assert "incomplete" in err.lower() and "Forbidden" not in out + err
    assert TOKEN not in out + err
    if args:
        assert pages[1] == LAST | {"includes": {}}
        assert requests[-1].url.params["pagination_token"] == "a"
    else:
        assert len(requests) == 2


@pytest.mark.parametrize("errors", [True, "error", [123], [{}, 1]])
def test_malformed_errors_stop_read(monkeypatch, errors):
    mock_x(monkeypatch, reply(ME), reply(FIRST | {"errors": errors}))
    with pytest.raises(ValueError):
        next(x_pages(TOKEN))


def test_partial_x_cli_reports_incomplete_without_leaking(monkeypatch, capsys):
    monkeypatch.setenv("BMXV_X_TOKEN", TOKEN)
    mock_x(monkeypatch, reply(ME), reply(FIRST), reply({"title": "private-error"}, 429))
    assert invoke(monkeypatch, "x", "--all") == 1
    out, err = capsys.readouterr()
    assert len(out.splitlines()) == 1 and "incomplete" in err.lower()
    assert TOKEN not in out + err and "private-error" not in out + err


def test_cli_import_show_and_reject_in_a_private_repo(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("BMXV_ARCHIVE", str(tmp_path / "unused"))
    commits = mock_gh(monkeypatch, REPOSITORY)
    assert invoke(monkeypatch, "--repo", REPO, "import", "bmxv/example.json") == 0
    assert URL in capsys.readouterr().out
    data = b64decode(commits[0]["fileChanges"]["additions"][0]["contents"]).decode()
    commits = mock_gh(monkeypatch, REPOSITORY | blob(data))
    assert invoke(monkeypatch, "--repo", REPO, "show", "rendering-stills") == 0
    assert "side lighting" in capsys.readouterr().out
    assert not commits
    assert invoke(monkeypatch, "--repo", REPO, "decide", "fail", "side-light") == 0
    assert len(commits) == 1 and not list(tmp_path.iterdir())


def test_does_not_overwrite_an_unrelated_guide(monkeypatch):
    commits = mock_gh(monkeypatch, REPOSITORY | {
        "guideFile": {"text": "My private writing", "isTruncated": False}
    })
    with pytest.raises(ValueError):
        publish(REPO, BATCH)
    assert not commits


def test_published_withdrawal_removes_only_dependent_guidance(monkeypatch):
    from bmxv.store import example

    commits = mock_gh(monkeypatch, REPOSITORY | blob(example().model_dump_json()))
    url = "https://example.invalid/bookmark/2"
    assert publish(REPO, Batch(removed=[url])) == URL
    [commit] = commits
    for file in commit["fileChanges"]["additions"]:
        contents = b64decode(file["contents"]).decode()
        assert url not in contents and "side-light" not in contents
        assert "capture-frame" in contents and "threejs.org/manual/pages/tips.html" in contents


def test_publishing_stops_on_a_stale_head(monkeypatch, capsys):
    attempts = []

    def changed(command, **kwargs):
        assert command == ["gh", "api", "graphql", "--hostname", "github.com", "--input", "-"]
        body = json.loads(kwargs["input"])
        if "createCommitOnBranch" in body["query"]:
            attempts.append(body["variables"]["input"]["expectedHeadOid"])
            return subprocess.CompletedProcess(command, 1, b"private-head-mismatch", b"private-gh-error")
        payload = json.dumps({"data": {"repository": REPOSITORY}}).encode()
        return subprocess.CompletedProcess(command, 0, payload, b"")

    monkeypatch.setattr(subprocess, "run", changed)
    assert invoke(monkeypatch, "--repo", REPO, "import", "bmxv/example.json") == 1
    out, err = capsys.readouterr()
    assert "GitHub" in err and "private-" not in out + err
    assert attempts == [OID]


@pytest.mark.parametrize("text", [TOKEN, f"{TOKEN}\n"], ids=["bare", "newline"])
def test_x_token_reads_rotated_file_between_pages(monkeypatch, tmp_path, text):
    from bmxv.sources import x_token

    path = tmp_path / "secret-path"
    path.touch(mode=0o600)
    monkeypatch.delenv("BMXV_X_TOKEN", raising=False)
    monkeypatch.setenv("BMXV_X_TOKEN_FILE", str(path))
    path.write_text(text)
    assert x_token() == TOKEN
    path.write_text(f"rotated-{text}")
    assert x_token() == f"rotated-{TOKEN}"
    monkeypatch.setenv("BMXV_X_TOKEN", "env-token")
    assert x_token() == "env-token"


@pytest.mark.parametrize(("text", "mode", "relative"), [
    (None, 0o600, False), ("\n", 0o600, False), (TOKEN, 0o600, True),
    (TOKEN, 0o640, False), (TOKEN, 0o604, False),
], ids=["missing", "empty", "relative", "group-readable", "world-readable"])
def test_x_token_rejects_unsafe_file_without_leaking(monkeypatch, tmp_path, text, mode, relative):
    from bmxv.sources import SourceError, x_token

    path = tmp_path / "secret-path"
    if text is not None:
        path.write_text(text)
        path.chmod(mode)
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("BMXV_X_TOKEN", raising=False)
    monkeypatch.setenv("BMXV_X_TOKEN_FILE", path.name if relative else str(path))
    with pytest.raises(SourceError) as error:
        x_token()
    assert path.name not in str(error.value) and TOKEN not in str(error.value)


@pytest.mark.parametrize(("status", "args", "hint"), [
    (401, [], "renew"), (429, [], "rate limit"), (400, ["--cursor", "a"], "--restart"),
])
def test_x_cli_read_errors_give_safe_hints(monkeypatch, capsys, status, args, hint):
    monkeypatch.setenv("BMXV_X_TOKEN", TOKEN)
    mock_x(monkeypatch, reply(ME), reply({"title": "private-error"}, status))
    assert invoke(monkeypatch, "x", *args) == 1
    out, err = capsys.readouterr()
    assert hint in err.lower()
    assert TOKEN not in out + err and "private-error" not in out + err
