"""Search the tips saved in an archive, locally."""

import json
import re
from unicodedata import normalize

from .archive import Archive, Tip, visible
from .i18n import tr
from .preview import UNSAFE, _source
from .sources import SourceError

STATUS_ORDER = ("tested", "verified", "untested", "disputed")
FIELDS = {"id", "topic", "text", "status", "checked", "sources", "locations", "evidence"}


def _fold(text: str) -> str:
    return normalize("NFKC", text).casefold()


def _posts(tip: Tip) -> list[str]:
    """Search author and post ID only, or "status" and "com" would match every tip."""
    return [f"@{url.split('/')[3]} {url.rsplit('/', 1)[-1]}" for url in tip.sources if url.startswith("https://x.com/")]


def _rank(tip: Tip, words: list[str]) -> int | None:
    """Rank by the narrowest fields holding every word; None means no match."""
    searched = ""
    fields = (
        [tip.text],
        [tip.id, tip.topic],
        [*(phrase for group in tip.when for phrase in group), *_posts(tip), *tip.locations.values()],
    )
    for rank, values in enumerate(fields):
        # A newline keeps a word from matching across two fields.
        searched += "\n" + _fold("\n".join(values))
        if all(word in searched for word in words):
            return rank
    return None


def _by(tip: Tip, author: str) -> bool:
    prefix = f"https://x.com/{author.strip().removeprefix('@')}/status/".casefold()
    return any(url.casefold().startswith(prefix) for url in tip.sources)


def find(
    archive: Archive,
    words: list[str],
    *,
    topic: str | None = None,
    status: str | None = None,
    author: str | None = None,
    limit: int | None = None,
) -> list[Tip]:
    """Return tips containing every word, best first; disputed tips only on request."""
    if limit is not None and limit < 1:
        raise SourceError("The limit must be at least 1")
    words = [folded for word in words if (folded := _fold(word).strip())]
    # A pasted post link means its ID.
    words = [re.sub(r"https?://\S+/status/([0-9]+)\S*", r"\1", word) for word in words]
    ranked = [
        (rank, STATUS_ORDER.index(tip.status), -tip.checked.toordinal(), tip)
        for tip in (archive.tips.values() if status == "disputed" else visible(archive))
        if (topic is None or tip.topic == topic)
        and (status is None or tip.status == status)
        and (author is None or _by(tip, author))
        and (rank := _rank(tip, words)) is not None
    ]
    return [tip for *_, tip in sorted(ranked, key=lambda item: item[:3])][:limit]


def render(tips: list[Tip]) -> str:
    """Render tips as plain text that is safe to print in a terminal."""
    if not tips:
        return tr("No saved tips match.")
    blocks = []
    for tip in tips:
        lines = [f"{tip.topic} / {tip.id} [{tr(tip.status)}] {tr('checked {date}', date=tip.checked)}"]
        lines += [f"  {line}" for line in tip.text.split("\n")]
        for url in tip.sources:
            location = f" ({tip.locations[url]})" if url in tip.locations else ""
            lines.append(f"  {tr('Source')}: {_source(url)}{location}")
        lines += [f"  {tr('Evidence')}: {url}" for url in tip.evidence]
        blocks.append("\n".join(lines))
    return UNSAFE.sub("", "\n\n".join(blocks))


def as_json(tips: list[Tip]) -> str:
    return json.dumps([tip.model_dump(mode="json", include=FIELDS) for tip in tips], ensure_ascii=False, indent=2)
