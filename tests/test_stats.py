import json
from datetime import date

import pytest

from bmxv.archive import Archive, Batch, Tip, apply
from bmxv.i18n import language
from bmxv.sources import SourceError
from bmxv.stats import render, summarize
from bmxv.store import example

TODAY = date(2026, 12, 30)
DOCS = "https://docs.python.org/3/"


@pytest.fixture(autouse=True)
def english():
    token = language.set("en")
    yield
    language.reset(token)


def tip(id, **changes):
    fields = {"id": id, "topic": "hooks", "text": f"Try {id}", "status": "untested",
              "sources": ["https://x.com/dev/status/1"], "checked": TODAY, "when": [["hook"]]}
    return Tip(**(fields | changes))


def load(*tips):
    return apply(Archive(), Batch(tips=list(tips)))


def test_example_summary():
    summary = summarize(example(), today=TODAY)
    assert json.loads(json.dumps(summary)) == summary
    assert summary == {
        "tips": 4,
        "topics": {"rendering-stills": 3, "interview-notes": 1},
        "statuses": {"verified": 2, "untested": 2, "tested": 0, "disputed": 0},
        "sources": 3,
        "authors": [],
        "stale_days": 180,
        "stale": [],
        "untested": ["side-light", "trace-quotes"],
        "conflicts": [],
        "never_suggested": [],
    }
    assert "Top authors" not in render(summary)


def test_posts_and_authors_are_counted_once():
    summary = summarize(load(
        tip("a", sources=["https://x.com/Dev/status/1", "https://x.com/i/status/3"]),
        tip("b", sources=["https://x.com/dev/status/1", "https://x.com/dev/status/2"]),
        tip("c", sources=["https://x.com/renamed/status/1"]),
    ), today=TODAY)
    assert summary["sources"] == 3
    assert summary["authors"] == [["dev", 2], ["renamed", 1]]


def test_attention_categories():
    summary = summarize(load(
        tip("edge", checked=date(2026, 12, 20)),
        tip("old", checked=date(2026, 12, 19)),
        tip("older", checked=date(2026, 1, 1), when=[]),
        tip("yes", status="disputed", conflict="order", when=[]),
        tip("no", status="disputed", conflict="order"),
    ), stale_days=10, today=TODAY)
    assert summary["stale"] == [
        {"id": "older", "topic": "hooks", "checked": "2026-01-01"},
        {"id": "old", "topic": "hooks", "checked": "2026-12-19"},
    ]
    assert summary["conflicts"] == [{"topic": "hooks", "conflict": "order", "ids": ["yes", "no"]}]
    assert summary["never_suggested"] == ["older"]
    page = render(summary)
    assert "Conflicting tips (2): yes, no" in page
    assert "older (hooks), old (hooks)" in page
    assert "bmxv review" in page and "bmxv show TOPIC" in page


def test_long_lists_are_shortened():
    page = render(summarize(load(*(tip(f"tip-{n}") for n in range(7))), today=TODAY))
    assert "tip-4, +2 more" in page
    assert "tip-5" not in page


def test_quiet_and_empty_archives():
    page = render(summarize(load(tip("a", status="verified", evidence=[DOCS])), today=TODAY))
    assert "Nothing needs attention." in page and "Needs attention" not in page
    assert len(render(summarize(Archive(), today=TODAY)).splitlines()) == 1


def test_stale_days_must_be_positive():
    with pytest.raises(SourceError):
        summarize(Archive(), stale_days=0)
