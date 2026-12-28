import json

import pytest

from bmxv.capture import Capture, parse_capture

POST_URL = "https://x.com/example/status/101"
LINK = "https://example.com/story"
IMAGE = "https://pbs.twimg.com/media/synthetic.jpg"


def article(href="/example/status/101", text="One", extra=""):
    return (
        '<article data-testid="tweet">'
        f'<a href="{href}"><time datetime="2025-01-01T00:00:00.000Z">Jan 1</time></a>'
        f'<div data-testid="tweetText">{text}</div>{extra}'
        "</article>"
    )


def page(*articles, owner="/Reader", canonical="https://x.com/i/bookmarks", aside=""):
    profile = f'<a data-testid="AppTabBar_Profile_Link" href="{owner}">Profile</a>'
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        f'<link rel="canonical" href="{canonical}"></head><body>'
        f"<nav>{profile if owner else ''}</nav>"
        f"<main>{''.join(articles)}</main>{aside}</body></html>"
    ).encode()


def json_capture(post=None, **top):
    base = {"url": POST_URL, "text": "One", "links": [], "images": []}
    data = {
        "format": "bmxv-capture-1",
        "account": "@Reader",
        "posts": [base | (post or {})],
    }
    return json.dumps(data | top, ensure_ascii=False).encode()


def urls(capture):
    return [post.url for post in capture.posts]


def test_json_capture():
    capture = parse_capture(
        json_capture({"text": "Olá 世界 🚀", "links": [LINK], "images": [IMAGE]})
    )

    assert isinstance(capture, Capture)
    assert capture.account == "@reader"
    [post] = capture.posts
    assert post.url == POST_URL
    assert post.text == "Olá 世界 🚀"
    assert post.links == [LINK]
    assert post.images == [IMAGE]


def test_html_capture():
    extra = (
        f'<div data-testid="tweetPhoto"><img src="{IMAGE}" alt=""></div>'
    )
    capture = parse_capture(page(article(text=f'Olá 世界 🚀 <a href="{LINK}">Story</a>', extra=extra)))

    assert isinstance(capture, Capture)
    assert capture.account == "@reader"
    [post] = capture.posts
    assert post.url == POST_URL
    assert "Olá 世界 🚀" in post.text
    assert LINK in post.links
    assert IMAGE in post.images


def test_html_ignores_scripts_and_adjacent_navigation():
    aside = (
        '<nav><a href="/other/status/999"><time>Now</time>Trending</a></nav>'
        f"<script>const fake = '{article('/other/status/998')}';</script>"
    )
    capture = parse_capture(
        page(article(extra="<script>hiddenScript()</script>"), aside=aside)
    )

    assert urls(capture) == [POST_URL]
    assert "One" in capture.posts[0].text
    assert "hiddenScript" not in capture.posts[0].text
    assert "Trending" not in capture.posts[0].text


def test_html_permalink_is_the_link_wrapping_time():
    other = '<a href="/other/status/123">Related</a>'
    capture = parse_capture(page(article(text=f"One {other}", extra=other)))

    assert urls(capture) == [POST_URL]


@pytest.mark.parametrize("href", ["/example/status/101?s=20", f"{POST_URL}?s=20"])
def test_html_strips_query_from_post_url(href):
    assert urls(parse_capture(page(article(href)))) == [POST_URL]


def test_html_deduplicates_articles_in_order():
    capture = parse_capture(
        page(
            article(),
            article("/example/status/102", "Two"),
            article("/example/status/101?s=20"),
        )
    )

    assert urls(capture) == [POST_URL, "https://x.com/example/status/102"]


@pytest.mark.parametrize(
    "build",
    [lambda url: page(article(url)), lambda url: json_capture({"url": url})],
    ids=["html", "json"],
)
@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/example/status/101",
        "https://x.com.evil.example/example/status/101",
        "https://x.com@evil.example/example/status/101",
        "https://user:secret@x.com/example/status/101",
        "https://x.com/example/status/not-digits",
    ],
)
def test_rejects_unsafe_or_invalid_post_url(build, url):
    with pytest.raises(ValueError):
        parse_capture(build(url))


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b" \n", id="blank"),
        pytest.param(b"not a capture", id="plain-text"),
        pytest.param(page(article()).replace(b"One", b"\xff"), id="invalid-utf8"),
        pytest.param(page(), id="no-articles"),
        pytest.param(page(article(), owner=None), id="missing-owner"),
        pytest.param(page(article(), canonical=""), id="missing-canonical"),
        pytest.param(page(article(), canonical="https://x.com/home"), id="wrong-page"),
        pytest.param(
            page(article(), canonical="https://evil.example/i/bookmarks"),
            id="off-site-page",
        ),
    ],
)
def test_rejects_invalid_html(raw):
    with pytest.raises(ValueError):
        parse_capture(raw)


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(b'{"format":', id="truncated"),
        pytest.param(b"{}", id="missing-keys"),
        pytest.param(json_capture(format="bmxv-capture-2"), id="wrong-format"),
        pytest.param(json_capture(account=""), id="missing-owner"),
        pytest.param(json_capture(posts=[]), id="no-posts"),
        pytest.param(json_capture(posts="One"), id="posts-not-a-list"),
        pytest.param(json_capture({"links": LINK}), id="links-not-a-list"),
        pytest.param(json_capture(html="<p>raw</p>"), id="extra-top-level-key"),
        pytest.param(json_capture({"html": "<p>raw</p>"}), id="extra-post-key"),
    ],
)
def test_rejects_invalid_json(raw):
    with pytest.raises(ValueError):
        parse_capture(raw)

def history(tab, marked=True):
    button = '<button data-testid="removeBookmark">Saved</button>' if marked else ""
    return page(
        f'<a role="tab" aria-selected="true"><span>{tab}</span></a>',
        article(extra=button),
        canonical="https://x.com/i/history",
    )


@pytest.mark.parametrize("tab", ["Bookmarks", "북마크", "ブックマーク", "书签"])
def test_history_requires_bookmarks_tab_and_saved_items(tab):
    assert urls(parse_capture(history(tab))) == [POST_URL]


@pytest.mark.parametrize("raw", [history("Likes"), history("Bookmarks", False), history(""), history("좋아요")])
def test_rejects_likes_and_uncertain_history(raw):
    with pytest.raises(ValueError):
        parse_capture(raw)


def test_html_ignores_quotes_sidebar_and_extra_links():
    quote = '<div role="link">' + article("/quote/status/42", "Hidden") + '</div>'
    sidebar = '<div data-testid="sidebarColumn">' + article("/other/status/43") + '</div>'
    outside = '<a href="https://example.com/private">outside</a>'
    text = 'One<br/>Two<img alt="🐾"/><script>nope</script>'
    raw = page(article(text=text, extra=quote + outside), sidebar)
    [post] = parse_capture(raw).posts
    assert post.url == POST_URL and post.text == "One\nTwo🐾"
    assert post.links == []


def test_chrome_saved_page_marker_and_self_closing_elements():
    raw = page(article()).replace(b'<link rel="canonical" href="https://x.com/i/bookmarks">',
                                  b'<!-- saved from url=(0025)https://x.com/i/bookmarks -->')
    assert urls(parse_capture(raw)) == [POST_URL]
