"""Merge saved captures and narrow them locally, before anything reaches an agent."""

from collections.abc import Iterable
from datetime import UTC, date, datetime
from unicodedata import normalize

from .capture import Capture, Post
from .preview import _contains
from .sources import SourceError

FIRST_SNOWFLAKE = 29700859247
EPOCH_MS = 1288834974657


def posted(post: Post) -> date | None:
    """Return the UTC date encoded in the post ID, if it has a plausible one."""
    number = int(post.id)
    if number < FIRST_SNOWFLAKE:
        return None
    when = datetime.fromtimestamp(((number >> 22) + EPOCH_MS) / 1000, UTC)
    return when.date() if when <= datetime.now(UTC) else None


def combine(captures: list[Capture]) -> Capture:
    """Merge captures of one account, keeping the fullest copy of each post."""
    if len({capture.account for capture in captures}) != 1:
        raise SourceError("Captures must come from the same account")
    seen: dict[str, Post] = {}
    for post in (post for capture in captures for post in capture.posts):
        if old := seen.get(post.id):
            post = old.model_copy(update={
                "text": max(old.text, post.text, key=len),
                "links": list(dict.fromkeys(old.links + post.links)),
                "images": list(dict.fromkeys(old.images + post.images)),
            })
        seen[post.id] = post
    return captures[0].model_copy(update={"posts": list(seen.values())})


def _plain(text: str) -> str:
    return " ".join(normalize("NFKC", text).split())


def _words(words: Iterable[str]) -> list[str]:
    plain = [_plain(word) for word in words]
    if not all(plain):
        raise SourceError("Filter words must not be blank")
    return plain


def narrow(capture: Capture, *, match: Iterable[str] = (), exclude: Iterable[str] = (),
           since: date | None = None, until: date | None = None, limit: int | None = None) -> Capture:
    """Keep posts matching any word, no excluded word and the inclusive UTC date range."""
    match, exclude = _words(match), _words(exclude)
    if since and until and since > until:
        raise SourceError("The since date must not be after the until date")
    if limit is not None and limit < 1:
        raise SourceError("The limit must be at least 1")

    def keep(post: Post) -> bool:
        text = _plain("\n".join(["@" + post.url.split("/")[3], post.text, *post.links]))
        if match and not any(_contains(text, word) for word in match):
            return False
        if any(_contains(text, word) for word in exclude):
            return False
        if since is None and until is None:
            return True
        day = posted(post)
        return day is not None and (since or day) <= day <= (until or day)

    posts = [post for post in capture.posts if keep(post)][:limit]
    if not posts:
        raise SourceError("No bookmarks match these filters")
    return capture.model_copy(update={"posts": posts})
