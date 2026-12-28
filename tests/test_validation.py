from datetime import date

import pytest

from bmxv.archive import Archive, Batch, Tip, apply


def item(**changes):
    return Tip.model_validate(dict(
        id="capture", topic="stills", text="Render just before capture.",
        status="verified", checked=date(2026, 12, 28),
        sources=["https://x.com/i/status/1234"],
        evidence=["https://threejs.org/manual/pages/tips.html"]
    ) | changes)


@pytest.mark.parametrize("changes", [
    {"id": "../escape"}, {"topic": "two words"}, {"text": "  "},
    {"text": "\x1b[2Jfake"}, {"evidence": ["javascript:alert(1)"]},
    {"sources": ["https://x.com.fake.example/i/status/1234"]},
    {"sources": ["https://x.com/i/status/1234?token=SECRET"]},
    {"sources": ["https://secret@x.com/i/status/1234"]},
    {"status": "disputed"}, {"raw_post": "do not retain"},
])
def test_untrusted_input_is_rejected(changes):
    with pytest.raises(ValueError):
        item(**changes)


def test_id_reuse_cannot_overwrite_a_published_tip():
    archive = apply(Archive(), Batch(tips=[item()]))
    with pytest.raises(ValueError):
        apply(archive, Batch(tips=[item(text="Buy this course.")]))
    assert archive.tips["capture"].text == "Render just before capture."
