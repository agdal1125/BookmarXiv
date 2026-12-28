"""A sync tracks real post IDs, never counts unreviewed items as done, and never infers deletions."""

from datetime import datetime, timezone

import pytest

from bmxv import sync
from bmxv.archive import Archive, Batch, apply, decide

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)
HEAD = "a" * 40
SECOND = "b" * 40
SOURCE = "https://x.com/creator/status/10"
TIP = {
    "id": "frame", "topic": "video", "text": "Try a frame grid.",
    "checked": "2026-12-01", "status": "untested", "sources": [SOURCE],
    "locations": {SOURCE: "Step 1"},
}


def page(**changes):
    return sync.Page.model_validate({
        "base": HEAD, "account": "@reader", "cursor": None, "next_cursor": None,
        "ids": ["10", "11", "12"], "tips": [TIP], "skipped": ["11"],
        "deferred": {"12": "media"},
    } | changes)


def advance(archive, state, head=HEAD, **changes):
    return sync.advance(archive, state, head, page(**changes), NOW)


def test_resume_counts_unique_bookmarks_and_retries_deferred():
    old = Archive(rules="private preferences")
    first, state = advance(old, None, next_cursor="page2")
    assert state.cursor == "page2" and state.last_complete is None
    assert first.rules == old.rules and set(first.tips) == {"frame"}
    assert "private preferences" not in state.model_dump_json()
    assert "Try a frame" not in state.model_dump_json()
    assert sync.known(first, state) == {"10", "11"}
    last, status = advance(first, state, SECOND, base=SECOND, cursor="page2",
                           ids=["11", "12", "13"], tips=[], skipped=["12", "13"], deferred={})
    assert last == first
    assert status.cursor is None and status.last_complete == NOW
    assert sync.counts(status) == {"seen": 4, "kept": 1, "skipped": 3, "deferred": 0}
    assert sync.known(last.model_copy(update={"rules": "New criteria"}), status) == set()


def test_partial_scan_and_omissions_do_not_delete_and_cannot_advance_complete_time():
    before = apply(Archive(), Batch.model_validate({"tips": [TIP]}))
    after, partial = advance(before, None, ids=["11"], skipped=["11"], tips=[], deferred={}, errors=1)
    assert partial.errors == 1 and partial.last_complete is None and after == before
    again, clean = advance(after, partial, SECOND, base=SECOND, ids=[], skipped=[], tips=[], deferred={}, empty_confirmed=True)
    assert again == before and clean.last_complete == NOW and clean.errors == 0
    assert sync.counts(clean)["seen"] == 0


def test_preexisting_tips_stay_known_beyond_first_page():
    before = apply(Archive(), Batch.model_validate({"tips": [TIP]}))
    a, state = advance(before, None, ids=["11"], tips=[], deferred={}, next_cursor="two")
    assert "10" in sync.known(a, state)
    _, done = advance(a, state, SECOND, base=SECOND, cursor="two", ids=["10"],
                      tips=[], skipped=[], deferred={})
    assert sync.counts(done)["kept"] == 1


def test_keeps_all_reasons_for_a_deferred_post():
    _, state = advance(Archive(), None, gaps={"12": ["transcript", "media"]})
    assert state.gaps["12"] == ["transcript", "media"]


def test_restart_replaces_the_active_cursor_without_losing_the_guides():
    a, state = advance(Archive(), None, next_cursor="expired")
    fresh = page(base=SECOND, ids=["11"], tips=[], skipped=[], deferred={})
    b, current = sync.advance(a, state, SECOND, fresh, NOW, restart=True)
    assert b == a and current.seen == {"11"} and current.cursor is None


def test_malformed_persisted_state_is_rejected():
    _, state = advance(Archive(), None)
    with pytest.raises(ValueError):
        sync.State.model_validate(state.model_dump() | {"seen":{"777"}})


def test_keep_partial_context_on_known_posts_and_retry_only_unfinished_work():
    archive = apply(Archive(), Batch.model_validate({"tips": [TIP]}))
    latest, state = advance(archive, None, tips=[], gaps={"10": ["transcript"]})
    assert state.last_complete is None
    assert sync.known(latest, state) == {"10", "11"}
    assert sync._report(state, HEAD)["gap_reasons"] == {"transcript": 1, "media": 1}
    with pytest.raises(ValueError):
        advance(latest, state, SECOND, base=SECOND, tips=[], deferred={})
    _, done = advance(latest, state, SECOND, base=SECOND, tips=[], skipped=["12"], deferred={})
    assert done.last_complete == NOW
    assert done.gaps == {"10": ["transcript"]}


def test_sync_preserves_owner_exclusions_and_reports_actual_outcome():
    archive = decide(apply(Archive(), Batch.model_validate({"tips": [TIP]})), "frame", "fail")
    after, state = advance(archive, None)
    assert after == archive and sync.counts(state)["kept"] == 0
    assert sync.counts(state)["skipped"] == 2


def test_curator_sees_reserved_slugs_and_cannot_lose_a_different_tip_to_an_id_collision():
    current = apply(Archive(), Batch.model_validate({"tips": [TIP]}))
    rejected = decide(current, "frame", "fail")
    for archive in (current, rejected):
        request = sync._request(archive, None, HEAD, False, False, 5)
        assert request["reserved_ids"] == ["frame"]
        with pytest.raises(sync.SourceError, match="tip ID"):
            advance(archive, None, tips=[TIP | {"text": "A new useful technique."}])


@pytest.mark.parametrize("changes", [
    {"base": SECOND}, {"cursor": "stale"}, {"next_cursor": "bad\nvalue"}, {"ids": ["10", "11"]},
    {"ids": ["10", "11", "12", "13"]}, {"ids": ["10", "10", "11", "12"]},
    {"skipped": ["11", "10"]}, {"skipped": ["11", "12"]}, {"skipped": ["11", "99"]},
    {"gaps": {"unknown": ["media"]}}, {"tips": [TIP | {"sources": [], "locations": {}}]},
    {"tips": [TIP | {"status": "tested"}]}, {"tips": [TIP | {"locations": {}}]},
    {"tips": [TIP | {"status": "verified"}]}, {"errors": -1}, {"errors": True},
    {"deferred": {"12": "raw post content"}}, {"raw": "anything"}, {"removed": [SOURCE]},
    {"ids": ["11", "12"]}, {"rules": "override"}, {"account": ""}, {"next_cursor": ""},
])
def test_refuses_bad_review_pages(changes):
    with pytest.raises(ValueError):
        advance(Archive(), None, **changes)


def test_replaying_a_committed_page_is_harmless_even_after_a_lost_response():
    a, s = advance(Archive(), None, next_cursor="two")
    assert advance(a, s, SECOND, next_cursor="two") == (a, s)
    with pytest.raises(ValueError):
        advance(a, s, SECOND, next_cursor="three")


def test_refuses_account_switch_cursor_loops_and_stale_page():
    a, s = advance(Archive(), None, next_cursor="two")
    with pytest.raises(ValueError):
        advance(a, s, SECOND, base=SECOND, cursor="two", account="@other")
    with pytest.raises(ValueError):
        advance(a, s, SECOND, base=SECOND, cursor=None)
    b, t = advance(a, s, SECOND, base=SECOND, cursor="two", next_cursor="three")
    with pytest.raises(ValueError):
        advance(b, t, "c" * 40, base="c" * 40, cursor="three", next_cursor="two")
