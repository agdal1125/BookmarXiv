"""Read user-saved X bookmark pages offline. Never forward a whole document."""

import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urljoin, urlsplit

from pydantic import AfterValidator, Field, StringConstraints, field_validator

from .archive import PRIVATE_SUFFIXES, PUBLIC_URL, Record, Text
from .sources import SourceError

Handle = Annotated[str, StringConstraints(pattern=r"^@[a-zA-Z0-9_]{1,15}$"), AfterValidator(str.lower)]
PostURL = Annotated[str, StringConstraints(pattern=r"^https://x\.com/[a-zA-Z0-9_]{1,15}/status/[1-9][0-9]{0,18}$")]
BOOKMARKS = "https://x.com/i/bookmarks"
HISTORY = "https://x.com/i/history"
TAB_NAMES = {"Bookmarks", "북마크", "ブックマーク", "书签", "書籤"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
        "param", "source", "track", "wbr"}


def _public(url: str) -> str:
    match = PUBLIC_URL.fullmatch(url)
    if not match or match[1].endswith(PRIVATE_SUFFIXES):
        raise ValueError("Invalid public link")
    return url


class Post(Record):
    url: PostURL
    text: Text | Literal[""] = ""
    links: list[Annotated[str, AfterValidator(_public)]] = []
    images: list[Annotated[str, AfterValidator(_public)]] = []

    @field_validator("images")
    @classmethod
    def public_media(cls, urls):
        if any(not url.startswith("https://pbs.twimg.com/media/") for url in urls):
            raise ValueError("Unexpected image host")
        return urls

    @property
    def id(self) -> str:
        return self.url.rsplit("/", 1)[-1]


class Capture(Record):
    format: Literal["bmxv-capture-1"]
    account: Handle
    posts: list[Post] = Field(min_length=1)

    @field_validator("posts")
    @classmethod
    def unique(cls, posts):
        seen = {}
        for post in posts:
            seen.setdefault(post.id, post)
        return list(seen.values())


class _Bookmarks(HTMLParser):
    """Only read timestamp permalinks, post text, links and media inside tweet cards."""

    def __init__(self):
        super().__init__()
        self.owners = set()
        self.pages = set()
        self.posts = []
        self.stack = []
        self.card = None
        self.href = ""
        self.tabs = []
        self.all_saved = True
        self.skip = None

    def _page(self, value):
        self.pages.add(re.split(r"[?#]", value)[0].rstrip("/"))

    def handle_comment(self, data):
        if match := re.fullmatch(r"\s*saved from url=\(\d+\)(https://\S+)\s*", data):
            self._page(match[1])

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        kind = a.get("data-testid")
        href = a.get("href") or ""
        if tag not in VOID:
            self.stack.append((tag, kind))
        if self.skip is not None:
            return
        if (tag in {"aside", "script", "style", "template"} or kind == "sidebarColumn"
                or (self.card is not None and (tag == "article" or (tag == "div" and a.get("role") == "link")))):
            self.skip = len(self.stack)
            return
        if tag == "link" and a.get("rel") == "canonical":
            self._page(href)
        if tag == "a" and kind == "AppTabBar_Profile_Link":
            profile = urljoin(BOOKMARKS, href)
            if match := re.fullmatch(r"https://x\.com/([A-Za-z0-9_]{1,15})/?", profile):
                self.owners.add("@" + match[1].lower())
        if not any(t == "main" for t, _ in self.stack):
            return
        if a.get("role") == "tab" and a.get("aria-selected") == "true":
            self.stack[-1] = (tag, "selected-tab")
            self.tabs.append("")
        if tag == "article" and kind == "tweet":
            self.card = {"text": "", "links": [], "images": []}
            self.saved = False
        if self.card is None:
            return
        if kind == "removeBookmark":
            self.saved = True
        if tag == "a":
            self.href = href
            if self._inside("tweetText") and href.startswith("https://") and urlsplit(href).hostname != "x.com":
                self.card["links"].append(href)
        if tag == "time" and self.href and "url" not in self.card:
            self.card["url"] = re.split(r"[?#]", urljoin(BOOKMARKS, self.href))[0]
        if tag == "img" and self._inside("tweetPhoto"):
            src = a.get("src") or ""
            if src.startswith("https://pbs.twimg.com/media/"):
                self.card["images"].append(src)
        if tag == "br":
            self.handle_data("\n")
        if tag == "img":
            self.handle_data(a.get("alt") or "")
        if kind == "tweetText" and self.card["text"]:
            self.card["text"] += "\n"

    def _inside(self, name):
        return any(kind == name for _, kind in self.stack)

    def handle_data(self, data):
        if self.skip is not None:
            return
        if self.tabs and self._inside("selected-tab"):
            self.tabs[-1] += data
        if self.card is not None and self._inside("tweetText"):
            self.card["text"] += data

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1][0] != tag:
            return
        self.stack.pop()
        if self.skip is not None:
            if len(self.stack) < self.skip:
                self.skip = None
            return
        if tag == "a":
            self.href = ""
        if self.card is not None and tag == "article":
            self.all_saved &= self.saved
            self.card["text"] = self.card["text"].strip()
            self.posts.append(Post.model_validate(self.card))
            self.card = None


def parse_capture(raw: bytes) -> Capture:
    page = raw.decode("utf-8-sig").lstrip()
    if not page.startswith("<"):
        return Capture.model_validate_json(page)
    parser = _Bookmarks()
    parser.feed(page)
    parser.close()
    # History shares its URL with Likes. Require both the selected tab and saved controls.
    history = (parser.pages == {HISTORY} and len(parser.tabs) == 1
               and parser.tabs[0].strip() in TAB_NAMES and parser.all_saved)
    if (parser.pages != {BOOKMARKS} and not history) or len(parser.owners) != 1 or parser.card is not None:
        raise ValueError("Expected one saved bookmarks page")
    return Capture(format="bmxv-capture-1", account=parser.owners.pop(), posts=parser.posts)


def read_capture(file: str) -> Capture:
    try:
        raw = sys.stdin.buffer.read() if file == "-" else Path(file).read_bytes()
        return parse_capture(raw)
    except FileNotFoundError:
        raise SourceError("Capture file not found. Check the file name") from None
    except (ValueError, OSError, AssertionError):
        raise SourceError("Cannot read capture. Use the saved X bookmarks page or a valid capture file") from None
