"""Read and publish the archive in a private GitHub repository."""

import json
import re
import subprocess
from base64 import b64encode
from collections import Counter
from collections.abc import Callable

from .archive import Archive, Batch, apply, guide, visible

GUIDE_HEADER = "# BookmarXiv\n\n<!-- bmxv:generated-guide; do not edit -->"
SNAPSHOT = """
query($owner: String!, $name: String!, $sync: Boolean!) {
  repository(owner: $owner, name: $name) {
    nameWithOwner
    visibility
    defaultBranchRef { name target { oid } }
    object(expression: "HEAD:.bmxv/archive.json") { ... on Blob { oid byteSize text isTruncated } }
    guideFile: object(expression: "HEAD:BookmarXiv.md") { ... on Blob { oid byteSize text isTruncated } }
    syncFile: object(expression: "HEAD:.bmxv/sync.json") @include(if: $sync) {
      ... on Blob { oid byteSize text isTruncated }
    }
  }
}
"""
COMMIT = """
mutation($input: CreateCommitOnBranchInput!) {
  createCommitOnBranch(input: $input) { commit { url } }
}
"""


class SourceError(ValueError):
    """A fixed diagnostic safe to print without exposing remote data."""


def _decode(raw: bytes) -> dict:
    """Decode an API response, rejecting failures without echoing their contents."""
    try:
        payload = json.loads(raw)
    except ValueError:
        raise SourceError("GitHub returned malformed JSON") from None
    if not isinstance(payload, dict):
        raise SourceError("GitHub returned an unexpected response")
    if "errors" in payload:
        raise SourceError("GitHub reported errors")
    return payload


def _github(endpoint: str, *args: str, body: bytes | None = None) -> bytes:
    command = ["gh", "api", endpoint, "--hostname", "github.com", *args]
    try:
        result = subprocess.run(command, input=body, capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.SubprocessError):
        raise SourceError("GitHub CLI is unavailable or timed out") from None
    if result.returncode != 0:
        # GitHub returns the viewer with a single NOT_FOUND error on first setup.
        if endpoint == "graphql" and result.returncode == 1:
            try:
                match json.loads(result.stdout):
                    case {"data": {"viewer": {"repository": None}} as data,
                          "errors": [{"type": "NOT_FOUND", "path": ["viewer", "repository"]}]}:
                        return json.dumps({"data": data}).encode()
            except ValueError:
                pass
        raise SourceError("GitHub request failed. Check gh auth, repo access and the latest revision")
    return result.stdout


def gh(query: str, variables: dict) -> dict:
    """Run a GraphQL request through the GitHub CLI and return its data."""
    body = json.dumps({"query": query, "variables": variables}).encode()
    raw = _github("graphql", "--input", "-", body=body)
    data = _decode(raw).get("data")
    if not isinstance(data, dict):
        raise SourceError("GitHub returned no data")
    return data


def personal_repo(*, create: bool = False) -> str:
    """Return the signed-in user's private archive repository, creating it only if asked."""
    name = "BookmarXiv-archive"
    query = """
    query($name: String!) {
      viewer { login repository(name: $name) { nameWithOwner visibility } }
    }
    """
    match gh(query, {"name": name}):
        case {"viewer": {"login": str(login), "repository": found}} if re.fullmatch(
            r"[A-Za-z0-9_-]+", login
        ):
            repo = f"{login}/{name}"
        case _:
            raise SourceError("GitHub returned an invalid viewer")
    if found is None:
        if not create:
            raise SourceError("Personal archive repository does not exist. Run bmxv init")
        body = json.dumps({"name": name, "private": True, "auto_init": True}).encode()
        try:
            raw = _github("user/repos", "--input", "-", body=body)
        except SourceError as error:
            # The repo may already exist even if the response never arrived.
            try:
                confirmed = personal_repo()
            except SourceError:
                raise error from None
            if confirmed != repo:
                raise SourceError("GitHub account changed during setup") from None
            return repo
        created = _decode(raw)
        if created.get("full_name") != repo or created.get("private") is not True:
            raise SourceError("GitHub did not confirm the private repository")
        return repo
    if not isinstance(found, dict) or found.get("nameWithOwner") != repo:
        raise SourceError("Personal archive repository was not found under the expected name")
    if found.get("visibility") != "PRIVATE":
        raise SourceError("Personal archive repository must be private")
    return repo


def _text(repo: str, blob: object) -> str | None:
    match blob:
        case None:
            return None
        case {"text": str(text), "isTruncated": False}:
            return text
        case {"isTruncated": True, "oid": str(oid), "byteSize": int(size)}:
            # Pin the full download to the blob from the same private snapshot.
            if type(size) is not int or size <= 0 or not re.fullmatch("[0-9a-f]{40}", oid):
                raise SourceError("Invalid GitHub blob metadata")
            raw = _github(f"repos/{repo}/git/blobs/{oid}", "-H", "Accept: application/vnd.github.raw+json")
            if len(raw) != size:
                raise SourceError("Incomplete GitHub blob")
            try:
                return raw.decode("utf-8")
            except UnicodeDecodeError:
                raise SourceError("Remote blob is not UTF-8 text") from None
    raise SourceError("Remote file is not complete text")


def remote(repo: str) -> tuple[Archive, str, str]:
    """Return the archive, default branch and HEAD oid of a private repository."""
    archive, branch, oid, _ = sync_snapshot(repo, checkpoint=False)
    return archive, branch, oid


def sync_snapshot(repo: str, *, checkpoint: bool = True) -> tuple[Archive, str, str, str | None]:
    """Read the archive and optional curator checkpoint from the same private snapshot."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9._-]+", repo):
        raise SourceError("Repository must be OWNER/REPO")
    owner, name = repo.split("/")
    found = gh(SNAPSHOT, {"owner": owner, "name": name, "sync": checkpoint}).get("repository")
    if not isinstance(found, dict) or found.get("nameWithOwner") != repo:
        raise SourceError("Repository was not found under the requested name")
    if found.get("visibility") != "PRIVATE":
        raise SourceError("Repository must be private")
    match found.get("defaultBranchRef"):
        case {"name": str(branch), "target": {"oid": str(oid)}}:
            pass
        case _:
            raise SourceError("Repository has no default branch commit")
    if "object" not in found or "guideFile" not in found or (checkpoint and "syncFile" not in found):
        raise SourceError("GitHub returned an incomplete repository snapshot")
    state = _text(repo, found["syncFile"]) if checkpoint else None
    guide_text = _text(repo, found["guideFile"])
    if guide_text is not None and not guide_text.startswith(GUIDE_HEADER):
        raise SourceError("BookmarXiv.md exists but was not generated by bmxv")
    text = _text(repo, found["object"])
    if text is None and (guide_text is not None or state is not None):
        raise SourceError("The guide or sync checkpoint exists without .bmxv/archive.json")
    try:
        archive = Archive() if text is None else Archive.model_validate_json(text)
    except ValueError:
        raise SourceError("Remote archive is invalid") from None
    return archive, branch, oid, state


def _render(archive: Archive) -> str:
    totals = Counter(tip.topic for tip in visible(archive))
    topics = sorted(totals)
    sections = [GUIDE_HEADER]
    if topics:
        sections.append("\n".join(f"- [{t}](#{t}) ({totals[t]})" for t in topics))
    sections.extend(guide(archive, t, linked=True).strip() for t in topics)
    return "\n\n".join(sections) + "\n"


def update(repo: str, change: Callable[[Archive], Archive]) -> str:
    """Apply a change to the remote archive; return the commit URL or 'unchanged'."""
    archive, branch, oid = remote(repo)
    updated = change(archive.model_copy(deep=True))
    if updated == archive:
        return "unchanged"
    return _commit(repo, branch, oid, updated)


def _commit(repo: str, branch: str, oid: str, updated: Archive, *, checkpoint: str | None = None) -> str:
    """Write to an already validated private snapshot, refusing concurrent changes."""
    files = {
        ".bmxv/archive.json": updated.model_dump_json() + "\n",
        "BookmarXiv.md": _render(updated),
    }
    if checkpoint is not None:
        files[".bmxv/sync.json"] = checkpoint
    additions = [
        {"path": path, "contents": b64encode(text.encode()).decode()}
        for path, text in files.items()
    ]
    commit = {
        "branch": {"repositoryNameWithOwner": repo, "branchName": branch},
        "expectedHeadOid": oid,
        "message": {"headline": "Update BookmarXiv"},
        "fileChanges": {"additions": additions},
    }
    match gh(COMMIT, {"input": commit}):
        case {"createCommitOnBranch": {"commit": {"url": str(url)}}}:
            return url
    raise SourceError("GitHub did not confirm the commit")


def publish(repo: str, batch: Batch) -> str:
    """Publish a curated batch; only the designated curator should call this."""
    removed = {url.rsplit("/", 1)[-1] for url in batch.removed if url.startswith("https://x.com/")}
    if not removed:
        return update(repo, lambda archive: apply(archive, batch))

    from .sync import _snapshot
    archive, branch, head, state = _snapshot(repo)
    updated = apply(archive, batch)
    checkpoint = None
    # A later re-bookmark must get a fresh review, even if today's post was skipped.
    if state and removed & state.results.keys():
        state = state.model_copy(update={
            "seen": state.seen - removed,
            "results": {k: v for k, v in state.results.items() if k not in removed},
            "gaps": {k: v for k, v in state.gaps.items() if k not in removed},
        })
        checkpoint = state.model_dump_json() + "\n"
    if not checkpoint and updated == archive:
        return "unchanged"
    return _commit(repo, branch, head, updated, checkpoint=checkpoint)
