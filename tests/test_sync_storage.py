"""Contract tests for sync storage: one snapshot query, one pinned commit."""

from base64 import b64decode

import pytest

from bmxv import sources
from bmxv.archive import Archive

REPO = "octo/BookmarXiv-archive"
OID = "a" * 40
URL = f"https://github.com/{REPO}/commit/1"
CHECKPOINT = '{"cursor":"page-2"}\n'
ARCHIVE_JSON = Archive().model_dump_json() + "\n"
FILES = {".bmxv/archive.json": ARCHIVE_JSON, "BookmarXiv.md": sources.GUIDE_HEADER + "\n"}


def blob(text):
    return {"oid": "c" * 40, "byteSize": len((text or "").encode()), "text": text, "isTruncated": False}


class GitHub:
    """Serve one repository, reject stale commits and record every request."""

    def __init__(self):
        self.calls = []
        self.result = {"commit": {"url": URL}}
        self.repository = {
            "nameWithOwner": REPO, "visibility": "PRIVATE",
            "defaultBranchRef": {"name": "main", "target": {"oid": OID}},
            "object": blob(ARCHIVE_JSON), "guideFile": None, "syncFile": None,
        }

    def __call__(self, query, variables):
        self.calls.append((query, variables))
        if "createCommitOnBranch" not in query:
            return {"repository": self.repository}
        if variables["input"]["expectedHeadOid"] != OID:
            raise sources.SourceError("GitHub request failed")
        return {"createCommitOnBranch": self.result}


@pytest.fixture
def github(monkeypatch):
    stub = GitHub()
    monkeypatch.setattr(sources, "gh", stub)
    return stub


@pytest.mark.parametrize("sync, expected", [(None, None), (blob(CHECKPOINT), CHECKPOINT)])
def test_snapshot_reads_everything_in_one_query(github, sync, expected):
    github.repository["syncFile"] = sync
    assert sources.sync_snapshot(REPO) == (Archive(), "main", OID, expected)
    [(query, _)] = github.calls
    assert 'syncFile: object(expression: "HEAD:.bmxv/sync.json")' in query


@pytest.mark.parametrize("change", [{"visibility": "PUBLIC"}, {"nameWithOwner": "octo/other"},
                                    {"guideFile": blob("mine")}, {"syncFile": blob(None)}, {"object": None}, None])
def test_invalid_snapshot_fails_safely(github, change):
    github.repository |= {"syncFile": blob(CHECKPOINT)} | (change or {})
    if change is None:
        del github.repository["syncFile"]
    with pytest.raises(sources.SourceError) as error:
        sources.sync_snapshot(REPO)
    assert "page-2" not in str(error.value) and len(github.calls) == 1


@pytest.mark.parametrize("options, extra", [  # Archive() has no tips, as after a zero-tip page.
    ({}, {}), ({"checkpoint": CHECKPOINT}, {".bmxv/sync.json": CHECKPOINT})])
def test_commit_writes_all_files_in_one_pinned_mutation(github, options, extra):
    assert sources._commit(REPO, "main", OID, Archive(), **options) == URL
    [(_, variables)] = github.calls
    sent = variables["input"]
    assert sent["branch"] == {"repositoryNameWithOwner": REPO, "branchName": "main"}
    assert sent["expectedHeadOid"] == OID and set(sent["fileChanges"]) == {"additions"}
    additions = sent["fileChanges"]["additions"]
    assert {a["path"]: b64decode(a["contents"]).decode() for a in additions} == FILES | extra


@pytest.mark.parametrize("oid, result", [("b" * 40, {"commit": {"url": URL}}), (OID, None)])
def test_stale_or_unconfirmed_commit_is_not_retried(github, oid, result):
    github.result = result
    with pytest.raises(sources.SourceError):
        sources._commit(REPO, "main", oid, Archive(), checkpoint=CHECKPOINT)
    assert len(github.calls) == 1


def test_legacy_reads_and_updates_still_work(github):
    assert sources.remote(REPO) == (Archive(), "main", OID)
    assert sources.update(REPO, lambda archive: archive) == "unchanged"
