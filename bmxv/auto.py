"""Unattended sync: X's official read API, a GitHub Actions schedule and a Claude review."""

import json
import re
import secrets
import sys
import tempfile
import time
import webbrowser
from argparse import Namespace
from base64 import b64decode, b64encode, urlsafe_b64encode
from getpass import getpass
from hashlib import sha256
from html import unescape
from http.client import HTTPException, HTTPSConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from importlib.resources import files
from os import environ
from pathlib import Path
from subprocess import SubprocessError, run as execute
from urllib.parse import parse_qs, urlencode, urlsplit

from cryptography.fernet import Fernet, InvalidToken

from . import sources, sync
from .capture import Capture, Post
from .i18n import language, tr
from .sources import SourceError

CODE = "agdal1125/BookmarXiv"
BRANCH = "bmxv-auto"
WORKFLOW = "bmxv-auto.yml"
CALLBACK = "http://127.0.0.1:8765/callback"
SCOPES = "bookmark.read tweet.read users.read offline.access"
MAX_BODY = 16 * 1024 * 1024
MAX_ATTEMPTS = 3
FIELDS = {
    "post.fields": "note_post,article,entities,attachments,referenced_posts",
    "expansions": "author_id,referenced_posts,attachments.media_keys",
    "user.fields": "username",
    "media.fields": "type,url,preview_image_url",
}


# X API

def _x(method, path, *, token=None, form=None):
    """Make one TLS-verified request. Never follow a redirect with a credential."""
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if form:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    conn = HTTPSConnection("api.x.com", timeout=30)
    try:
        conn.request(method, path, body=urlencode(form) if form else None, headers=headers)
        response = conn.getresponse()
        status, body = response.status, response.read(MAX_BODY + 1)
    except (HTTPException, OSError):
        raise SourceError("X request failed") from None
    finally:
        conn.close()
    if status in (400, 401) and form:
        raise SourceError("X connection expired. Run bmxv auto connect again")
    if status == 402:
        raise SourceError("X API credits ran out. Add credits in the X developer console")
    if status == 403:
        raise SourceError("X refused access. Check the app permissions and credits in the X developer console")
    if status == 429:
        raise SourceError("X rate limit reached. The next run will continue")
    if status != 200:
        raise SourceError("X request failed")
    try:
        result = json.loads(body)
    except ValueError:
        result = None
    if not isinstance(result, dict):
        raise SourceError("X returned an unexpected response")
    return result


def _tokens(form):
    match _x("POST", "/2/oauth2/token", form=form):
        case {"access_token": str(access), "refresh_token": str(refresh)}:
            return access, refresh
    raise SourceError("X returned an unexpected response")


def _me(token):
    match _x("GET", "/2/users/me", token=token):
        case {"data": {"id": str(user), "username": str(name)}} if (
                re.fullmatch(r"[0-9]{1,19}", user) and re.fullmatch(r"[A-Za-z0-9_]{1,15}", name)):
            return user, "@" + name.lower()
    raise SourceError("X returned an unexpected response")


def _clean(text):
    return "".join(c for c in unescape(text) if c.isprintable() or c in "\n\t").strip()


def _text(post):
    note, article = post.get("note_post") or {}, post.get("article") or {}
    parts = [note.get("text") or post.get("text") or "", article.get("title") or "", article.get("plain_text") or ""]
    return _clean("\n\n".join(p for p in parts if p))


def _posts(page):
    """Reduce an API page to the same fields as a saved capture."""
    includes = page.get("includes") or {}
    names = {u["id"]: u["username"] for u in includes.get("users", [])}
    media = {m["media_key"]: m.get("url") or m.get("preview_image_url") for m in includes.get("media", [])}
    others = {p["id"]: p for p in includes.get("posts", [])}
    result = []
    for post in page.get("data") or []:
        text = _text(post)
        for ref in post.get("referenced_posts") or []:
            if ref.get("type") == "quoted" and (quoted := others.get(ref.get("id"))):
                author = names.get(quoted.get("author_id"), "i")
                text += f"\n\n[quoted https://x.com/{author}/status/{quoted['id']}]\n{_text(quoted)}"
        urls = [*((post.get("entities") or {}).get("urls") or []),
                *(((post.get("note_post") or {}).get("entities") or {}).get("urls") or [])]
        links = [u.get("unwound_url") or u.get("expanded_url") or "" for u in urls]
        links = [u for u in links if urlsplit(u).hostname not in {"x.com", "twitter.com"}]
        images = [media.get(k) or "" for k in (post.get("attachments") or {}).get("media_keys") or []]
        fields = {"url": f"https://x.com/{names.get(post.get('author_id'), 'i')}/status/{post['id']}",
                  "text": text.strip(), "links": [], "images": []}
        # One unusual link must not block the post that contains it.
        for key, values in (("links", links), ("images", images)):
            for value in dict.fromkeys(values):
                try:
                    Post(url=fields["url"], **{key: [value]})
                except ValueError:
                    continue
                fields[key].append(value)
        result.append(Post.model_validate(fields))
    return result


def _page(user, token, cursor):
    params = FIELDS | {"max_results": "20"} | ({"pagination_token": cursor} if cursor else {})
    page = _x("GET", f"/2/users/{user}/bookmarks?{urlencode(params)}", token=token)
    try:
        following = (page.get("meta") or {}).get("next_token")
        if "data" not in page and (page.get("meta") or {}).get("result_count") != 0:
            raise ValueError
        return _posts(page), following
    except (AttributeError, KeyError, TypeError, ValueError):
        raise SourceError("X returned an unexpected response") from None


def _lookup(ids, token):
    if not ids:
        return []
    try:
        return _posts(_x("GET", f"/2/tweets?{urlencode(FIELDS | {'ids': ','.join(ids)})}", token=token))
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        if isinstance(error, SourceError):
            raise
        raise SourceError("X returned an unexpected response") from None


def _collect(user, token, handled, state, limit):
    """Read new posts from the top, then continue the older backlog. Return posts and its next position."""
    found = {}

    def scan(cursor, *, until_known):
        visited = set()
        while True:
            posts, following = _page(user, token, cursor)
            new = [p for p in posts if p.id not in handled and p.id not in found]
            found.update((p.id, p) for p in new)
            if following in visited:
                raise SourceError("The bookmark cursor repeated")
            visited.add(following)
            if not following or (until_known and not new):
                return None, True
            if len(found) >= limit:
                return following, False
            cursor = following

    # After an interrupted run, only a scan without an early stop proves nothing was missed.
    backlog, reached = scan(None, until_known=not state["dirty"])
    if reached and not state["dirty"] and state["backlog"]:
        backlog = state["backlog"]
        if len(found) < limit:
            backlog, _ = scan(backlog, until_known=False)
    return list(found.values()), backlog


# Encrypted state on a one-commit branch, because Actions cannot rotate its own secrets.

def _api(path, body=None, method=None):
    args = ["--method", method] if method else []
    if body is not None:
        args += ["--input", "-"]
    raw = sources._github(path, *args, body=json.dumps(body).encode() if body is not None else None)
    return json.loads(raw) if raw.strip() else {}


def _load(repo, key):
    try:
        found = _api(f"repos/{repo}/contents/state?ref={BRANCH}")
        state = json.loads(Fernet(key).decrypt(b64decode(found["content"])))
        if state.keys() != {"client", "refresh", "backlog", "dirty", "attempts"}:
            raise ValueError
        return state
    except SourceError:
        raise
    except (InvalidToken, KeyError, TypeError, ValueError, AttributeError):
        raise SourceError("Cannot read the saved X connection. Run bmxv auto connect again") from None


def _save(repo, key, state):
    """Replace the branch with a single commit, so old tokens do not pile up in history."""
    content = Fernet(key).encrypt(json.dumps(state).encode()).decode()
    for attempt in range(4):
        try:
            tree = _api(f"repos/{repo}/git/trees", {"tree": [
                {"path": "state", "mode": "100644", "type": "blob", "content": content}]})["sha"]
            commit = _api(f"repos/{repo}/git/commits", {"message": "BookmarXiv auto state", "tree": tree,
                                                         "parents": []})["sha"]
            try:
                _api(f"repos/{repo}/git/refs/heads/{BRANCH}", {"sha": commit, "force": True}, "PATCH")
            except SourceError:
                _api(f"repos/{repo}/git/refs", {"ref": f"refs/heads/{BRANCH}", "sha": commit})
            return
        except (SourceError, KeyError, TypeError, ValueError):
            time.sleep(2 ** attempt)
    raise SourceError("Could not save the X connection. Run bmxv auto connect again if the next run fails")


# Commands

def run(repo, limit):
    """One scheduled pass. Posts are reviewed in pages and each page is committed on its own."""
    key = environ.pop("BMXV_X_KEY", "")
    try:
        Fernet(key)
    except ValueError:
        raise SourceError("Set BMXV_X_KEY. Run bmxv auto connect first") from None
    # Check privacy, the archive and the account before spending a one-time token.
    archive, _, _, progress = sync._snapshot(repo)
    state = _load(repo, key)
    access, refresh = _tokens({"grant_type": "refresh_token", "refresh_token": state["refresh"],
                               "client_id": state["client"]})
    pending = state | {"refresh": refresh, "dirty": True}
    _save(repo, key, pending)

    user, account = _me(access)
    if progress and progress.account.startswith("@") and progress.account != account:
        raise SourceError("The X account differs from the one used for this archive")
    known = sync.known(archive, progress)
    deferred = {k for k, v in progress.results.items() if v == "deferred"} if progress else set()
    attempts = {k: n for k, n in state["attempts"].items() if k in deferred}
    retry = sorted(k for k in deferred if attempts.get(k, 1) < MAX_ATTEMPTS)[:5]
    posts, backlog = _collect(user, access, known | deferred, state, limit)
    posts += _lookup(retry, access)
    for item in retry:
        attempts[item] = attempts.get(item, 1) + 1
    _save(repo, key, pending | {"attempts": attempts})
    print(tr("New bookmarks to review: {count}", count=len(posts)), file=sys.stderr)
    if posts:
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder, "capture.json")
            file.write_text(Capture(format="bmxv-capture-1", account=account, posts=posts).model_dump_json(),
                            encoding="utf-8")
            agent = [sys.executable, "-I", str(Path(__file__).with_name("reviewer.py"))]
            sync._scan(repo, Namespace(capture=str(file), agent=agent, request=False, apply=False,
                                       restart=True, owner=account, page_size=5))
    _save(repo, key, pending | {"attempts": attempts, "backlog": backlog, "dirty": False})
    if backlog:
        print(tr("Older bookmarks remain. The next run continues."), file=sys.stderr)


def _authorize(client):
    """Sign in on X in the browser and receive the one-time code on this computer only."""
    verifier, nonce = secrets.token_urlsafe(64), secrets.token_urlsafe(24)
    challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    received = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            valid = url.path == "/callback" and secrets.compare_digest(
                query.get("state", "").encode(), nonce.encode())
            if valid:
                received.update(query)
            body = tr("Return to the terminal.").encode() if valid else b""
            self.send_response(200 if valid else 404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass  # The request line contains the code.

    url = "https://x.com/i/oauth2/authorize?" + urlencode({
        "response_type": "code", "client_id": client, "redirect_uri": CALLBACK, "scope": SCOPES,
        "state": nonce, "code_challenge": challenge, "code_challenge_method": "S256"})
    try:
        server = HTTPServer(("127.0.0.1", 8765), Handler)
    except OSError:
        raise SourceError("Port 8765 is in use. Close the other program and retry") from None
    with server:
        server.timeout = 5
        print(tr("Approve access in the browser. If it does not open, visit this address:"), url, sep="\n")
        webbrowser.open(url)
        deadline = time.monotonic() + 300
        while not received and time.monotonic() < deadline:
            server.handle_request()
    if "code" not in received:
        raise SourceError("X sign-in was not completed")
    return _tokens({"grant_type": "authorization_code", "code": received["code"], "client_id": client,
                    "redirect_uri": CALLBACK, "code_verifier": verifier})


def _secret(repo, name, value):
    # The value goes through stdin, never through arguments that other processes can see.
    try:
        execute(["gh", "secret", "set", name, "--repo", "github.com/" + repo], input=value.encode(),
                capture_output=True, timeout=60, check=True)
    except (OSError, SubprocessError):
        raise SourceError("Could not save a GitHub Actions secret. Check gh auth and repo access") from None


def _install(repo, branch, revision):
    text = files("bmxv").joinpath(WORKFLOW).read_text(encoding="utf-8")
    text = text.replace("@REVISION@", revision).replace("@LANG@", language.get())
    path = f"repos/{repo}/contents/.github/workflows/{WORKFLOW}"
    body = {"message": "Set up BookmarXiv auto sync", "branch": branch, "content": b64encode(text.encode()).decode()}
    try:
        body["sha"] = _api(f"{path}?ref={branch}")["sha"]
    except SourceError:
        pass  # First setup
    try:
        _api(path, body, "PUT")
    except SourceError:
        raise SourceError("Could not add the workflow. Run gh auth refresh -h github.com -s workflow and retry") from None


def connect(repo, client, ref):
    """Set everything up once. Nothing is scheduled until every login has been checked."""
    if not sys.stdin.isatty():
        raise SourceError("Run bmxv auto connect in your own terminal")
    archive, branch, _, progress = sync._snapshot(repo)
    try:
        revision = _api(f"repos/{CODE}/commits/{ref}")["sha"]
        _api(f"repos/{CODE}/contents/bmxv/{WORKFLOW}?ref={revision}")
    except (SourceError, KeyError):
        raise SourceError("This BookmarXiv version has no auto sync yet. Update or choose another --ref") from None
    print(tr("X app setup", callback=CALLBACK))
    client = client or input(tr("X Client ID") + ": ").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,200}", client):
        raise SourceError("Enter the OAuth 2.0 Client ID of a Native App")
    access, refresh = _authorize(client)
    _, account = _me(access)
    print(tr("Connected to X as {account}", account=account))
    if progress and progress.account.startswith("@") and progress.account != account:
        raise SourceError("The X account differs from the one used for this archive")
    print(tr("Claude setup"))
    token = getpass(tr("Claude token (hidden)") + ": ").strip()
    if not re.fullmatch(r"sk-ant-[A-Za-z0-9_-]{20,}", token):
        raise SourceError("Enter the token printed by claude setup-token")
    key = Fernet.generate_key().decode()
    _secret(repo, "ANTHROPIC_API_KEY" if token.startswith("sk-ant-api") else "CLAUDE_CODE_OAUTH_TOKEN", token)
    _secret(repo, "BMXV_X_KEY", key)
    _save(repo, key, {"client": client, "refresh": refresh, "backlog": None, "dirty": True, "attempts": {}})
    _install(repo, branch, revision)
    switch(repo, True)
    for delay in (2, 4, 8, 0):
        time.sleep(delay)
        try:
            _api(f"repos/{repo}/actions/workflows/{WORKFLOW}/dispatches", {"ref": branch})
            break
        except SourceError:
            continue
    else:
        print(tr("The first run did not start. The schedule will run it."))
    print(tr("Auto sync is on. Runs: {url}", url=f"https://github.com/{repo}/actions/workflows/{WORKFLOW}"))


def switch(repo, on):
    for delay in (2, 4, 8, None):
        try:
            _api(f"repos/{repo}/actions/workflows/{WORKFLOW}/{'enable' if on else 'disable'}", method="PUT")
            return
        except SourceError:
            # GitHub needs a moment to register a new workflow.
            if not on or delay is None:
                raise SourceError("Auto sync is not set up. Run bmxv auto connect") from None
            time.sleep(delay)
