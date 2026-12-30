import json

import pytest

from bmxv.archive import Archive, Tip
from bmxv.find import as_json, find, render
from bmxv.i18n import language
from bmxv.sources import SourceError
from bmxv.store import example


def tip(key, text="Plain advice.", **fields):
    fields = {"topic": "misc", "status": "untested", "checked": "2026-01-01",
              "sources": ["https://x.com/Some_One/status/1"]} | fields
    return Tip.model_validate({"id": key, "text": text} | fields)


def archive(*tips):
    return Archive(tips={t.id: t for t in tips})


def ids(*args, **kwargs):
    return [t.id for t in find(*args, **kwargs)]


@pytest.fixture
def english():
    token = language.set("en")
    yield
    language.reset(token)


def test_every_word_must_match_in_any_field():
    saved = example()
    assert ids(saved, ["CAPTUR", "canvas"]) == ["capture-frame"]
    assert ids(saved, ["말티즈"]) == ["side-light"]
    assert ids(saved, ["interview-notes"]) == ["trace-quotes"]
    assert ids(saved, ["ｑｕｏｔｅ", " "]) == ["trace-quotes"]
    assert not find(saved, ["canvas", "absent"])
    located = tip("a", locations={"https://x.com/Some_One/status/1": "Second reply"})
    assert ids(archive(located), ["second REPLY"]) == ["a"]
    assert not find(archive(located), ["advice.a"])


def test_rank_then_status_then_date():
    saved = archive(
        tip("elsewhere", when=[["glow"]], status="tested"),
        tip("glow-id", status="tested"),
        tip("old", "Glow."),
        tip("new", "Glow!", checked="2026-02-01"),
        tip("same", "Glow?", checked="2026-02-01"),
        tip("proven", "More glow.", status="verified", evidence=["https://example.com/a"]),
        tip("passed", "Less glow.", status="tested"),
    )
    assert ids(saved, ["glow"]) == ["passed", "proven", "new", "same", "old", "glow-id", "elsewhere"]
    assert ids(saved, []) == ["elsewhere", "glow-id", "passed", "proven", "new", "same", "old"]
    assert ids(saved, ["glow"], limit=2) == ["passed", "proven"]


def test_filters_and_hidden_disputes():
    saved = archive(
        tip("a"),
        tip("b", topic="other", sources=["https://x.com/Some/status/2"]),
        tip("c", status="disputed", conflict="key"),
    )
    assert ids(saved, []) == ["a", "b"]
    assert ids(saved, [], status="disputed") == ["c"]
    assert ids(saved, [], topic="other") == ["b"]
    assert ids(saved, [], author="@some_ONE") == ids(saved, [], author="Some_One") == ["a"]
    assert not find(saved, [], status="tested")


@pytest.mark.parametrize("limit", [0, -1])
def test_limit_must_be_positive(limit):
    with pytest.raises(SourceError, match="^The limit must be at least 1$"):
        find(example(), [], limit=limit)


def test_render(english):
    url = "https://x.com/Some_One/status/1"
    shown = tip("a", "First\nSecond", locations={url: "Reply"}, evidence=["https://example.com/a"])
    assert render([shown]) == (
        "misc / a [untested] checked 2026-01-01\n  First\n  Second\n"
        f"  Source: {url} (Reply)\n  Evidence: https://example.com/a"
    )
    assert "Source: fictional bookmark 3" in render(find(example(), ["verbatim"]))
    assert render([shown.model_copy(update={"text": "a\x1b\u202eb"})]).count("  ab\n") == 1
    assert render([]) == "No saved tips match."


def test_json():
    [item] = json.loads(as_json(find(example(), ["trace-quotes"])))
    assert set(item) == {"id", "topic", "text", "status", "checked", "sources", "locations", "evidence"}
    assert item["checked"] == "2026-12-28"
    assert "한글" in as_json([tip("a", "한글")])
    assert as_json([]) == "[]"


def test_url_boilerplate_does_not_match():
    from bmxv.archive import Archive, Tip
    tip = Tip(id="soft", topic="light", text="Use soft shadows.", status="untested",
              sources=["https://x.com/alice/status/123"], checked="2026-12-28")
    archive = Archive(tips={"soft": tip})
    assert not find(archive, ["status"]) and not find(archive, ["com"])
    assert find(archive, ["@alice"]) == find(archive, ["https://x.com/alice/status/123?s=20"]) == [tip]
