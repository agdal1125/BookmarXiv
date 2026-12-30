"""Default GitHub archive discovery and private-only creation."""

import json

import pytest

from bmxv import sources

REPO = "alice/BookmarXiv-archive"


def viewer(repository):
    return {"viewer": {"login": "alice", "repository": repository}}


def repository(name=REPO, visibility="PRIVATE"):
    return viewer({"nameWithOwner": name, "visibility": visibility})


@pytest.fixture
def mock_github(monkeypatch):
    def install(data, created=None):
        posts = []

        def gh(query, variables=None):
            assert "viewer" in query
            return data

        def _github(*args, body=None):
            posts.append((args, body))
            return json.dumps(created).encode()

        monkeypatch.setattr(sources, "gh", gh)
        monkeypatch.setattr(sources, "_github", _github)
        return posts

    return install


@pytest.mark.parametrize("create", [False, True])
def test_returns_existing_private_repo(mock_github, create):
    posts = mock_github(repository())

    assert sources.personal_repo(create=create) == REPO
    assert posts == []


@pytest.mark.parametrize(
    "data",
    [
        pytest.param({}, id="no-viewer"),
        pytest.param({"viewer": None}, id="null-viewer"),
        pytest.param({"viewer": []}, id="malformed-viewer"),
        pytest.param({"viewer": {"repository": None}}, id="no-login"),
        pytest.param({"viewer": {"login": None, "repository": None}}, id="null-login"),
        pytest.param({"viewer": {"login": "", "repository": None}}, id="empty-login"),
        pytest.param({"viewer": {"login": "alice"}}, id="no-repository-field"),
        pytest.param(viewer({}), id="empty-repository"),
        pytest.param(repository(visibility="PUBLIC"), id="public"),
        pytest.param(repository(visibility="INTERNAL"), id="internal"),
        pytest.param(repository(name="mallory/BookmarXiv-archive"), id="wrong-owner"),
        pytest.param(repository(name="alice/other"), id="wrong-name"),
    ],
)
def test_rejects_bad_lookup_without_creating(mock_github, data):
    posts = mock_github(data)

    with pytest.raises(ValueError):
        sources.personal_repo(create=True)
    assert posts == []


def test_rejects_missing_repo_by_default(mock_github):
    posts = mock_github(viewer(None))

    with pytest.raises(ValueError):
        sources.personal_repo()
    assert posts == []


def test_creates_missing_private_repo(mock_github):
    posts = mock_github(viewer(None), {"full_name": REPO, "private": True})

    assert sources.personal_repo(create=True) == REPO

    [(args, body)] = posts
    assert args == ("user/repos", "--input", "-")
    assert isinstance(body, bytes)
    payload = json.loads(body)
    assert payload["name"] == "BookmarXiv-archive"
    assert payload["private"] is True
    assert payload["auto_init"] is True


def test_interrupted_setup_rereads_visibility_without_reposting(monkeypatch):
    reads = iter([viewer(None), repository()])
    writes = []

    def interrupted(*args, **kwargs):
        writes.append(args)
        raise sources.SourceError("GitHub disconnected")

    monkeypatch.setattr(sources, "gh", lambda query, variables: next(reads))
    monkeypatch.setattr(sources, "_github", interrupted)
    assert sources.personal_repo(create=True) == REPO
    assert len(writes) == 1


def test_denied_creation_preserves_the_original_diagnostic(monkeypatch):
    def refused(*args, **kwargs):
        raise sources.SourceError("Check GitHub permissions")

    monkeypatch.setattr(sources, "gh", lambda *args: viewer(None))
    monkeypatch.setattr(sources, "_github", refused)
    with pytest.raises(sources.SourceError, match="Check GitHub permissions"):
        sources.personal_repo(create=True)


@pytest.mark.parametrize(
    "created",
    [
        pytest.param({}, id="empty"),
        pytest.param({"full_name": REPO}, id="no-private-field"),
        pytest.param({"full_name": REPO, "private": False}, id="public"),
        pytest.param({"private": True}, id="no-full-name"),
        pytest.param({"full_name": "alice/other", "private": True}, id="wrong-name"),
    ],
)
def test_rejects_bad_creation_response(mock_github, created):
    posts = mock_github(viewer(None), created)

    with pytest.raises(ValueError):
        sources.personal_repo(create=True)
    assert len(posts) == 1


@pytest.mark.parametrize("kind", ["NOT_FOUND", "FORBIDDEN"])
def test_only_an_explicit_missing_repo_allows_creation(monkeypatch, kind):
    import subprocess

    calls = []

    def invoke(args, **kwargs):
        calls.append(args[2])
        if args[2] == "graphql":
            missing = {"data": viewer(None), "errors": [{"type": kind, "path": ["viewer", "repository"]}]}
            return subprocess.CompletedProcess(args, 1, json.dumps(missing).encode(), b"gh: failed")
        created = {"full_name": REPO, "private": True}
        return subprocess.CompletedProcess(args, 0, json.dumps(created).encode(), b"")

    monkeypatch.setattr(subprocess, "run", invoke)
    if kind == "NOT_FOUND":
        assert sources.personal_repo(create=True) == REPO
        assert calls == ["graphql", "user/repos"]
    else:
        with pytest.raises(sources.SourceError):
            sources.personal_repo(create=True)
        assert calls == ["graphql"]


def test_remote_is_the_default_and_setup_is_explicit(monkeypatch, tmp_path, capsys):
    import sys
    from bmxv.cli import main
    from bmxv.store import example

    resolutions = []
    reads = []
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.delenv("BMXV_ARCHIVE", raising=False)
    monkeypatch.setattr(sources, "personal_repo",
                        lambda *, create=False: resolutions.append(create) or REPO)
    monkeypatch.setattr(sources, "remote",
                        lambda name: reads.append(name) or (example(), "main", "a"*40))
    for args in (["init"], ["topics"], ["show", "rendering-stills"], ["demo"], ["schema"]):
        monkeypatch.setattr(sys, "argv", ["bmxv", *args])
        assert main() == 0
    assert resolutions == [True, False, False]
    assert reads == [REPO] * 3
    assert not list(tmp_path.iterdir())
    assert REPO in capsys.readouterr().out


def test_personal_rules_commit_without_entering_the_readable_guide(monkeypatch, capsys):
    import io
    import sys
    from base64 import b64decode
    from bmxv.cli import main
    from bmxv.store import example

    monkeypatch.delenv("BMXV_ARCHIVE", raising=False)
    monkeypatch.setattr(sources, "personal_repo", lambda **kwargs: REPO)
    monkeypatch.setattr(sources, "remote", lambda name: (example(), "main", "b"*40))
    saved = {}

    def commit(query, variables):
        change = variables["input"]
        assert change["branch"]["repositoryNameWithOwner"] == REPO
        for item in change["fileChanges"]["additions"]:
            saved[item["path"]] = b64decode(item["contents"]).decode()
        return {"createCommitOnBranch": {"commit": {"url": "https://example.org/commit"}}}

    monkeypatch.setattr(sources, "gh", commit)
    monkeypatch.setattr(sys, "stdin", io.StringIO("personal-canary"))
    monkeypatch.setattr(sys, "argv", ["bmxv", "rules", "--set"])
    assert main() == 0
    assert json.loads(saved[".bmxv/archive.json"])["rules"] == "personal-canary"
    assert "personal-canary" not in saved["BookmarXiv.md"] + capsys.readouterr().out
