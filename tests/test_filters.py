from datetime import UTC, date, datetime, timedelta

import pytest

from bmxv.capture import Capture, Post
from bmxv.filters import EPOCH_MS, combine, narrow, posted
from bmxv.sources import SourceError


def snowflake(when):
    return (round(when.timestamp() * 1000) - EPOCH_MS) << 22


def post(number, text="", author="example", **extra):
    return Post(url=f"https://x.com/{author}/status/{number}", text=text, **extra)


def capture(*posts, account="@reader"):
    return Capture(format="bmxv-capture-1", account=account, posts=list(posts))


def ids(found):
    return [int(p.id) for p in found.posts]


def test_posted_decodes_only_plausible_snowflakes():
    assert posted(post(1212092628029698048)) == date(2019, 12, 31)
    assert posted(post(29700859246)) is None
    assert posted(post(29700859247)) == date(2010, 11, 4)
    assert posted(post(snowflake(datetime.now(UTC) + timedelta(days=2)))) is None


def test_combine_merges_duplicates_in_first_seen_order():
    a, b, c = (f"https://example.com/{x}" for x in "abc")
    image = "https://pbs.twimg.com/media/one.jpg"
    first = capture(post(1, "Short", links=[a, b]), post(2, "Two"))
    second = capture(post(3, "Three"), post(1, "Longer text", links=[b, c], images=[image]))
    before = first.model_copy(deep=True)
    merged = combine([first, second])
    assert merged == capture(post(1, "Longer text", links=[a, b, c], images=[image]),
                             post(2, "Two"), post(3, "Three"))
    assert first == before
    assert combine([first]) == first


def test_combine_requires_one_account():
    with pytest.raises(SourceError, match="same account"):
        combine([capture(post(1)), capture(post(1), account="@other")])


@pytest.mark.parametrize(("words", "expected"), [
    (["ai"], [2, 3]),
    (["ＡＩ"], [2, 3]),
    (["그림"], [3]),
    (["@bob"], [4]),
    (["story"], [4]),
    (["said", "@BOB"], [1, 4]),
])
def test_match_any_word(words, expected):
    source = capture(post(1, "She said so"), post(2, "New AI tool"), post(3, "ＡＩ로 그림을 그리기"),
                     post(4, "Four", "Bob", links=["https://example.com/story"]))
    assert ids(narrow(source, match=words)) == expected
    assert ids(narrow(source, exclude=words)) == [n for n in (1, 2, 3, 4) if n not in expected]


def test_dates_are_inclusive_and_limit_is_last():
    days = [snowflake(datetime(2025, 1, d, 23, 59, tzinfo=UTC)) for d in (1, 2, 3)]
    source = capture(post(101), *(post(n) for n in days))
    assert narrow(source) == source
    assert ids(narrow(source, since=date(2025, 1, 2))) == days[1:]
    assert ids(narrow(source, until=date(2025, 1, 2))) == days[:2]
    assert ids(narrow(source, since=date(2025, 1, 2), until=date(2025, 1, 2))) == [days[1]]
    assert ids(narrow(source, since=date(2025, 1, 2), limit=1)) == [days[1]]
    assert ids(narrow(source, limit=2)) == [101, days[0]]


@pytest.mark.parametrize(("options", "message"), [
    ({"match": [" "]}, "Filter words must not be blank"),
    ({"exclude": [""]}, "Filter words must not be blank"),
    ({"since": date(2025, 1, 2), "until": date(2025, 1, 1)}, "The since date must not be after the until date"),
    ({"limit": 0}, "The limit must be at least 1"),
    ({"match": ["secret"]}, "No bookmarks match these filters"),
])
def test_invalid_or_empty_filters(options, message):
    with pytest.raises(SourceError) as error:
        narrow(capture(post(1, "One")), **options)
    assert str(error.value) == message
