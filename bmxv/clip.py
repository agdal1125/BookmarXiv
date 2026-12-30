"""Add one hand-copied X post to a local capture file. Never open the network."""

import os
import re
import tempfile
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import TypeAdapter

from .capture import Capture, Handle, Post, _public
from .sources import SourceError
from .store import lock, save

SHARED = re.compile(
    r"https?://(?:(?:www|mobile)\.)?(?:x|twitter)\.com/([a-z0-9_]{1,15})/status/([1-9][0-9]{0,18})"
    r"(?:/(?:photo|video)/[0-9]+)?/?(?:[?#].*)?",
    re.ASCII | re.IGNORECASE,
)
# X shortens long links with an ellipsis. Such a link is not usable.
LINK = re.compile(r"https://[!-~]+(?![!-~…])")


def _links(text: str) -> list[str]:
    found = {}
    for url in LINK.findall(text):
        while url[-1] in ".,;:!?'\"*>]}" or (url[-1] == ")" and url.count(")") > url.count("(")):
            url = url[:-1]
        try:
            host = urlsplit(_public(url)).hostname
        except ValueError:
            continue
        if not f".{host}".endswith((".x.com", ".twitter.com")):
            found[url] = None
    return list(found)


def _post(url: str, text: str) -> Post:
    match = SHARED.fullmatch(url.strip())
    if not match or match[1].lower() == "i":
        raise SourceError("Use a post link such as https://x.com/USER/status/ID")
    text = text.replace("\r\n", "\n").strip()
    try:
        return Post(url=f"https://x.com/{match[1]}/status/{match[2]}", text=text, links=_links(text))
    except ValueError:
        raise SourceError("Post text contains unsupported characters") from None


def _read(file: Path) -> Capture | None:
    if file.is_symlink():
        raise SourceError("Refusing a linked capture file")
    if not file.exists():
        return None
    if not file.is_file():
        raise SourceError("Existing file is not a BookmarXiv JSON capture. Choose another file")
    raw = file.read_bytes()
    try:
        return Capture.model_validate_json(raw.decode("utf-8-sig"))
    except ValueError:
        raise SourceError("Existing file is not a BookmarXiv JSON capture. Choose another file") from None


def _add(current: Capture | None, post: Post, account: str | None) -> tuple[Capture, str]:
    if current is None:
        if account is None:
            raise SourceError("A new capture file needs --account @handle")
        return Capture(format="bmxv-capture-1", account=account, posts=[post]), "added"
    if account not in {None, current.account}:
        raise SourceError("The capture file belongs to a different account")
    posts = list(current.posts)
    for i, old in enumerate(posts):
        if old.id == post.id:
            # A shortened copy must not replace the full text.
            if post.text in old.text:
                return current, "unchanged"
            links = list(dict.fromkeys(old.links + post.links))
            posts[i] = old.model_copy(update={"text": post.text, "links": links})
            return current.model_copy(update={"posts": posts}), "updated"
    return current.model_copy(update={"posts": [*posts, post]}), "added"


def _open_guard(folder: Path) -> int:
    """Open what clip locks, leaving no lock file beside the user's capture."""
    if os.name != "nt":
        return os.open(folder, os.O_RDONLY)
    # Windows cannot open a folder, so lock a file in the user's own temporary folder.
    name = sha256(os.path.normcase(folder.resolve()).encode()).hexdigest()
    return os.open(Path(tempfile.gettempdir(), f"bmxv-{name}.lock"), os.O_WRONLY | os.O_CREAT, 0o600)


def clip(url: str, text: str, account: str | None, file: Path) -> tuple[int, str]:
    post = _post(url, text)
    if account is not None:
        try:
            account = TypeAdapter(Handle).validate_python(account)
        except ValueError:
            raise SourceError("Account must be an X handle such as @me") from None
    try:
        # Reject bad input before creating the folder.
        _add(_read(file), post, account)
        file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = _open_guard(file.parent)
        try:
            lock(fd)
            capture, result = _add(_read(file), post, account)
            if result != "unchanged":
                save(file, capture)
        finally:
            os.close(fd)
    except OSError:
        raise SourceError("Cannot read or write the capture file") from None
    return len(capture.posts), result
