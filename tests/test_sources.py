import json
import subprocess
from base64 import b64decode
from pathlib import Path

import pytest

from bmxv.archive import Archive, Batch
from bmxv.sources import GUIDE_HEADER, publish, remote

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
    assert "관련 주제: [interview-notes](#interview-notes)" in guide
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
    assert "비공개" in capsys.readouterr().err
    assert not commits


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
