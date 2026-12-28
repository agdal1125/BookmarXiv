from datetime import date

import pytest
from pydantic import ValidationError

from bmxv.archive import Archive, Batch, Tip, apply, decide, guide

SOURCE = "https://x.com/dev/status/1"
OTHER = "https://x.com/dev/status/2"
DOCS = "https://docs.python.org/3/"


def tip(id="alpha", **changes):
    fields = {"id": id, "topic": "hooks", "text": f"Try {id}", "status": "untested",
              "sources": [SOURCE], "checked": date(2026, 1, 2)}
    return Tip(**(fields | changes))


def load(*tips):
    return apply(Archive(), Batch(tips=list(tips)))


@pytest.mark.parametrize("changes", [
    {"status": "verified"},
    {"status": "disputed"},
    {"sources": []},
    {"evidence": ["http://docs.python.org/3/"]},
    {"id": "Not a slug"},
    {"surprise": True},
])
def test_invalid_tips_are_rejected(changes):
    with pytest.raises(ValidationError):
        tip(**changes)


def test_guide_cites_urls_and_status():
    page = guide(load(tip(status="verified", evidence=[DOCS])), "hooks")
    assert all(part in page for part in ("Try alpha", SOURCE, DOCS))
    assert "verified" in page.lower()


def test_empty_archive_has_no_guide():
    with pytest.raises(KeyError):
        guide(Archive(), "hooks")


def test_apply_merges_urls_and_is_idempotent():
    batch = Batch(tips=[tip(sources=[OTHER], evidence=[DOCS])])
    merged = apply(load(tip()), batch)
    assert sorted(merged.tips["alpha"].sources) == [SOURCE, OTHER]
    assert merged.tips["alpha"].evidence == [DOCS]
    assert apply(merged, batch) == merged


def test_identical_text_from_two_agents_merges_under_the_first_id_per_topic():
    existing = load(tip())
    duplicate = tip("renamed", text="Try alpha", sources=[OTHER], evidence=[DOCS], status="verified")
    elsewhere = tip("extra", text="Try alpha", topic="other")
    batch = Batch(tips=[duplicate, elsewhere])
    combined = apply(existing, batch)
    assert list(combined.tips) == ["alpha", "extra"]
    assert combined.tips["alpha"].sources == [SOURCE, OTHER]
    assert combined.tips["alpha"].status == "verified"
    assert apply(combined, batch) == combined
    assert apply(Archive(), Batch(tips=[tip(), duplicate, elsewhere])) == combined


@pytest.mark.parametrize("changes", [{"text": "Something else"}, {"topic": "skills"}])
def test_reused_id_with_different_content_is_refused(changes):
    with pytest.raises(ValueError):
        apply(load(tip()), Batch(tips=[tip(**changes)]))


def test_pass_survives_reimport_without_mutating_input():
    archive = load(tip())
    passed = decide(archive, "alpha", "pass")
    assert archive.tips["alpha"].status == "untested"
    assert passed.tips["alpha"].status == "tested"
    assert apply(passed, Batch(tips=[tip()])) == passed


def test_failed_tip_stays_removed_on_reimport():
    failed = decide(load(tip(), tip("beta")), "alpha", "fail")
    assert set(failed.tips) == {"beta"}
    assert "alpha" in failed.rejected
    assert apply(failed, Batch(tips=[tip(), tip("beta")])) == failed


def test_removed_topic_blocks_new_tips():
    archive = load(tip("hooks"), tip("beta"), tip("gamma", topic="skills"))
    removed = decide(archive, "hooks", "remove-topic")
    assert "hooks" in removed.excluded
    assert set(apply(removed, Batch(tips=[tip("delta")])).tips) == {"gamma"}


def test_disputed_tips_stay_hidden_until_one_is_chosen():
    choices = [tip(id, status="disputed", conflict="timing") for id in ("alpha", "beta")]
    archive = load(*choices, tip("gamma"))
    page = guide(archive, "hooks")
    assert "Try gamma" in page and "Try alpha" not in page and "Try beta" not in page
    chosen = decide(archive, "alpha", "choose")
    assert chosen.tips["alpha"].status == "untested"
    assert "Try alpha" in guide(chosen, "hooks")
    assert "beta" not in chosen.tips and "beta" in chosen.rejected
    assert apply(chosen, Batch(tips=choices)) == chosen


@pytest.mark.parametrize("previous", ["tested", "chosen"])
@pytest.mark.parametrize("winner", ["alpha", "beta"])
def test_new_conflict_withholds_even_a_previously_accepted_tip(previous, winner):
    if previous == "tested":
        current = decide(load(tip()), "alpha", "pass")
    else:
        current = decide(load(tip(status="disputed", conflict="old")), "alpha", "choose")
    fresh = Batch(tips=[tip(key, status="disputed", conflict="new") for key in ("alpha", "beta")])
    pending = apply(current, fresh)
    assert all(t.status == "disputed" and t.conflict == "new" for t in pending.tips.values())
    with pytest.raises(KeyError):
        guide(pending, "hooks")
    pending = Archive.model_validate_json(pending.model_dump_json())
    resolved = decide(apply(pending, fresh), winner, "choose")
    assert list(resolved.tips) == [winner]
    expected = "tested" if previous == "tested" and winner == "alpha" else "untested"
    assert resolved.tips[winner].status == expected
    assert apply(resolved, fresh) == resolved
    if previous == "chosen" and winner == "alpha":
        earlier = Batch(tips=[tip(status="disputed", conflict="old")])
        assert apply(pending, earlier) == pending
        assert apply(resolved, earlier) == resolved


def test_preserves_spacing_and_joined_emoji_but_refuses_bidi_overrides():
    original = "개발자\u3000👩\u200d💻\nWrite\u00a0this exactly"
    archived = load(tip(text=original, when=[["a\u00a0b"]]))
    assert Archive.model_validate_json(archived.model_dump_json()).tips["alpha"].text == original
    with pytest.raises(ValidationError):
        tip(text=original + "\u202e")
    with pytest.raises(ValidationError):
        tip(text="\u200d\u00a0")


@pytest.mark.parametrize("support", [{"sources": [SOURCE, OTHER]}, {"evidence": [DOCS]}])
def test_unbookmark_prunes_only_unsupported_tips(support):
    archive = load(tip(**support), tip("beta"))
    kept = apply(archive, Batch(removed=[SOURCE]))
    assert set(kept.tips) == {"alpha"}
    assert SOURCE not in kept.tips["alpha"].sources


def test_withdrawal_follows_post_id_after_handle_change():
    archived = load(tip())
    assert not apply(archived, Batch(removed=["https://x.com/i/status/1"])).tips


def test_multiline_prompt_is_preserved_without_active_markdown():
    text = "Extract a quote.\n\n![image](https://example.com/pixel)"
    archive = load(tip(text=text))
    assert archive.tips["alpha"].text == text
    assert "![image](" not in guide(archive, "hooks")


def test_guide_has_stable_ids_and_only_live_related_topics():
    linked = load(tip(related=["skills", "deleted"]), tip("beta", topic="skills"))
    page = guide(linked, "hooks")
    assert "`alpha`" in page
    assert "skills" in page and "deleted" not in page
    assert "skills" not in guide(decide(linked, "skills", "remove-topic"), "hooks")


def test_archive_cannot_resurface_excluded_guidance():
    with pytest.raises(ValidationError):
        Archive(tips={"alpha": tip()}, rejected={"alpha"})


@pytest.mark.parametrize("host", ["www.x.com", "mobile.twitter.com", "t.co"])
def test_x_mirrors_cannot_corroborate_an_x_post(host):
    with pytest.raises(ValidationError):
        tip(status="verified", evidence=[f"https://{host}/dev/status/1"])


def test_failed_prompt_cannot_be_reintroduced_by_renaming_it():
    failed = decide(load(tip()), "alpha", "fail")
    replacement = tip("renamed", text="TRY  alpha", sources=[OTHER])
    assert not apply(failed, Batch(tips=[replacement])).tips
    assert "Try alpha" not in failed.model_dump_json()


def test_import_cannot_self_certify_a_test():
    with pytest.raises(ValidationError):
        Batch(tips=[tip(status="tested")])
    with pytest.raises(ValidationError):
        Batch(tips=[tip(status="disputed", conflict="timing", previously_tested=True)])
    with pytest.raises(ValidationError):
        Batch(tips=[tip(resolved_conflicts=["timing"])])


def test_import_cannot_choose_a_conflict_for_the_user():
    with pytest.raises(ValidationError):
        Batch(tips=[tip(conflict="mode")])


def test_refresh_updates_a_chosen_tip_without_reopening_the_dispute():
    disputed = tip(status="disputed", conflict="mode")
    chosen = decide(load(disputed), "alpha", "choose")
    fresh = tip(status="verified", evidence=[DOCS], checked=date(2026, 8, 3),
                when=[["git"]], avoid=["hg"], related=["commit"])
    refreshed = apply(chosen, Batch(tips=[fresh]))
    assert refreshed.tips["alpha"] == fresh.model_copy(update={"conflict": "mode"})
    assert apply(refreshed, Batch(tips=[disputed])) == refreshed


def test_newer_checks_update_dates_and_match_phrases_without_regression():
    old = tip(when=[["hooks"]])
    reviewed = tip(status="verified", evidence=[DOCS], when=[["hooks", "git hooks"]],
                   checked=date(2026, 6, 2))
    merged = apply(load(old), Batch(tips=[reviewed]))
    assert merged.tips["alpha"].checked == reviewed.checked
    assert merged.tips["alpha"].when == reviewed.when
    assert apply(merged, Batch(tips=[old])) == merged


def test_renamed_losing_choice_is_blocked_in_its_topic_only():
    pair = [tip(i, status="disputed", conflict="mode") for i in ("alpha", "beta")]
    chosen = decide(load(*pair), "alpha", "choose")
    new = tip("other", text="Try beta")
    assert "other" not in apply(chosen, Batch(tips=[new])).tips
    different = tip("other", text="Try beta", topic="unrelated")
    assert "other" in apply(chosen, Batch(tips=[different])).tips


def test_check_date_belongs_to_evidence_or_test_verdict():
    later = tip(checked=date(2026, 8, 1))
    earlier = tip(status="verified", evidence=[DOCS])
    item = apply(load(later), Batch(tips=[earlier])).tips["alpha"]
    assert item.status == "verified" and item.checked == earlier.checked
    passed = decide(load(tip()), "alpha", "pass")
    assert apply(passed, Batch(tips=[later])) == passed


def test_citations_preserve_only_live_passages():
    first = tip(locations={SOURCE: "section 4"})
    second = tip(sources=[OTHER], locations={OTHER: "slide 2 <script>"})
    combined = apply(load(first), Batch(tips=[second]))
    assert combined.tips["alpha"].locations == first.locations | second.locations
    assert "&lt;script&gt;" in guide(combined, "hooks")
    after = apply(combined, Batch(removed=[SOURCE]))
    assert after.tips["alpha"].locations == second.locations
    assert "section 4" not in guide(after, "hooks")
    with pytest.raises(ValidationError):
        tip(locations={OTHER: "unlinked"})
