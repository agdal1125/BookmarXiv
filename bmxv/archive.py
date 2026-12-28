"""Reviewed tips from bookmarked posts: validation, merging, verdicts and guides."""

import re
from datetime import date
from hashlib import sha256
from html import escape
from typing import Annotated, Literal, Self
from unicodedata import category

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from .i18n import tr

PUBLIC_URL = re.compile(
    r"https://((?:[a-z0-9-]+\.)+[a-z]{2,})(?:[/?#][\w.~:/?#\[\]@!$&'()*+,;=%-]*)?",
    re.ASCII,
)
PRIVATE_SUFFIXES = (".internal", ".invalid", ".local", ".localhost")
X_SUFFIXES = (".x.com", ".twitter.com", ".t.co")
# Reviews of one tip are ranked by status, lowest first, then by check date.
STATUS_RANK = ("untested", "verified", "tested", "disputed")


def _is_clean(text: str, allowed: str = "") -> bool:
    """Keep visible text, typographic spaces and joiners without accepting bidi controls."""
    return any(c.isprintable() and c != " " for c in text) and all(
        c.isprintable() or c in allowed or c in "\u200c\u200d" or category(c) == "Zs"
        for c in text
    )


def _check_line(text: str) -> str:
    if not _is_clean(text):
        raise ValueError("must be one non-blank line without control characters")
    return text


def _check_text(text: str) -> str:
    if not _is_clean(text, "\n\t"):
        raise ValueError("must be non-blank with no controls except tab and newline")
    return text


def _check_evidence(url: str) -> str:
    match = PUBLIC_URL.fullmatch(url)
    if not match or match[1].endswith(PRIVATE_SUFFIXES):
        raise ValueError("must be a public HTTPS URL without credentials or a port")
    if f".{match[1]}".endswith(X_SUFFIXES):
        raise ValueError("must be independent of X posts")
    return url


def _fingerprint(text: str) -> str:
    """Identify a prompt regardless of case, spacing or line breaks."""
    return sha256(" ".join(text.split()).casefold().encode()).hexdigest()


def _topic_fingerprint(topic: str, text: str) -> str:
    """Identify a prompt within one topic only."""
    # Strip first: the topic prefix hides leading space from _fingerprint().
    return _fingerprint(f"{topic}\0{text.strip()}")


Slug = Annotated[
    str, StringConstraints(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=80)
]
Line = Annotated[str, AfterValidator(_check_line)]
Text = Annotated[str, AfterValidator(_check_text)]
SourceUrl = Annotated[
    str,
    StringConstraints(
        pattern=r"^https://(?:x\.com/[A-Za-z0-9_]{1,15}/status|example\.invalid/bookmark)/[0-9]+$"
    ),
]
EvidenceUrl = Annotated[str, AfterValidator(_check_evidence)]
Fingerprint = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class Tip(Record):
    id: Slug
    topic: Slug
    text: Text
    status: Literal["verified", "untested", "tested", "disputed"]
    sources: list[SourceUrl]
    locations: dict[SourceUrl, Line] = {}
    evidence: list[EvidenceUrl] = []
    checked: date
    when: list[Annotated[list[Line], Field(min_length=1)]] = []
    avoid: list[Line] = []
    related: list[Slug] = []
    conflict: Slug | None = None
    # The archive keeps earlier decisions when a tip enters another dispute.
    previously_tested: bool = False
    resolved_conflicts: list[Slug] = []

    @model_validator(mode="after")
    def check_support(self) -> Self:
        if not self.sources and not self.evidence:
            raise ValueError("a tip needs a source or independent evidence")
        if not self.locations.keys() <= set(self.sources):
            raise ValueError("locations must refer to listed sources")
        if self.status == "verified" and not self.evidence:
            raise ValueError("a verified tip needs independent evidence")
        if self.status == "disputed" and self.conflict is None:
            raise ValueError("a disputed tip needs a conflict key")
        if self.previously_tested and self.status != "disputed":
            raise ValueError("only an unresolved dispute can hold an earlier verdict")
        return self


class Archive(Record):
    rules: Text | None = None
    tips: dict[Slug, Tip] = {}
    rejected: set[Slug] = set()
    excluded: set[Slug] = set()
    failed: set[Fingerprint] = set()
    # Scoped by topic, unlike failed: a losing tip may still suit other topics.
    conflict_losers: set[Fingerprint] = set()

    @model_validator(mode="after")
    def check_keys(self) -> Self:
        if any(key != tip.id for key, tip in self.tips.items()):
            raise ValueError("archive keys must match tip ids")
        if any(self.blocks(tip) for tip in self.tips.values()):
            raise ValueError("archive tips must not be rejected or excluded")
        return self

    def blocks(self, tip: Tip) -> bool:
        """Report whether a recorded verdict keeps this tip out of the archive."""
        return tip.id in self.rejected or self.blocks_content(tip)

    def blocks_content(self, tip: Tip) -> bool:
        return (
            tip.topic in self.excluded
            or _fingerprint(tip.text) in self.failed
            or _topic_fingerprint(tip.topic, tip.text) in self.conflict_losers
        )


class Batch(Record):
    tips: list[Tip] = []
    removed: list[SourceUrl] = []

    @model_validator(mode="after")
    def check_statuses(self) -> Self:
        if any(tip.status == "tested" or tip.previously_tested or tip.resolved_conflicts for tip in self.tips):
            raise ValueError("only the archive can record earlier verdicts")
        if any(tip.conflict and tip.status != "disputed" for tip in self.tips):
            raise ValueError("only a disputed tip can have a conflict key")
        return self


def _merge(old: Tip, new: Tip) -> Tip:
    if (old.topic, old.text) != (new.topic, new.text):
        raise ValueError(f"id {new.id!r} already belongs to a different tip")
    # decide() keeps the conflict key, so a key without a dispute means chosen.
    chosen = old.conflict is not None and old.status != "disputed"
    resolved = old.resolved_conflicts + ([old.conflict] if chosen else [])
    # On a tie, max() returns its first argument, the new review.
    best = max(new, old, key=lambda tip: (STATUS_RANK.index(tip.status), tip.checked))
    # Importing a dispute again must not reopen the user's choice.
    review = old if new.conflict in resolved else best
    disputed = review.status == "disputed"
    return review.model_copy(
        update={
            "id": old.id,
            "conflict": review.conflict or old.conflict,
            "previously_tested": disputed and (old.status == "tested" or old.previously_tested),
            "resolved_conflicts": resolved if disputed else old.resolved_conflicts,
            "sources": list(dict.fromkeys(old.sources + new.sources)),
            "locations": old.locations | new.locations,
            "evidence": list(dict.fromkeys(old.evidence + new.evidence)),
        }
    )


def _post_key(url: str) -> tuple[str, str]:
    """Identify a post by site and ID, since X handles can change."""
    parts = url.split("/")
    return parts[2], parts[-1]


def apply(archive: Archive, batch: Batch) -> Archive:
    """Merge reviewed tips, then drop withdrawn sources and unsupported tips."""
    tips = dict(archive.tips)
    by_text = {(tip.topic, tip.text): key for key, tip in tips.items()}
    for new in batch.tips:
        if archive.blocks(new):
            continue
        # Keep the first ID even if a later curator names the same advice differently.
        key = new.id if new.id in tips else by_text.setdefault((new.topic, new.text), new.id)
        tips[key] = _merge(tips.get(key, new), new)

    removed = {_post_key(url) for url in batch.removed}
    kept = {}
    for key, tip in tips.items():
        sources = [url for url in tip.sources if _post_key(url) not in removed]
        locations = {url: line for url, line in tip.locations.items() if url in sources}
        if sources or tip.evidence:
            kept[key] = tip.model_copy(update={"sources": sources, "locations": locations})
    return Archive(
        rules=archive.rules,
        tips=kept,
        rejected=archive.rejected,
        excluded=archive.excluded,
        failed=archive.failed,
        conflict_losers=archive.conflict_losers,
    )


def decide(archive: Archive, key: str, action: str) -> Archive:
    """Record a verdict; key is a topic for 'remove-topic' and a tip id otherwise."""
    tips = dict(archive.tips)
    rejected = set(archive.rejected)
    excluded = set(archive.excluded)
    failed = set(archive.failed)
    conflict_losers = set(archive.conflict_losers)

    if action == "remove-topic":
        if all(tip.topic != key for tip in tips.values()):
            raise KeyError(key)
        excluded.add(key)
    else:
        tip = tips[key]
        match action, tip.status:
            case "pass", "untested":
                tips[key] = tip.model_copy(update={"status": "tested"})
            case "fail", _:
                rejected.add(key)
                failed.add(_fingerprint(tip.text))
            case "choose", "disputed":
                status = "verified" if tip.evidence else "untested"
                if tip.previously_tested:
                    status = "tested"
                tips[key] = tip.model_copy(update={"status": status, "previously_tested": False})
                losers = [
                    other
                    for other in archive.tips.values()
                    if other.id != key
                    and (other.topic, other.conflict) == (tip.topic, tip.conflict)
                ]
                rejected.update(loser.id for loser in losers)
                conflict_losers.update(
                    _topic_fingerprint(loser.topic, loser.text) for loser in losers
                )
                # A loser may share the winner's text, which must stay importable.
                conflict_losers.discard(_topic_fingerprint(tip.topic, tip.text))
            case _:
                raise ValueError(f"cannot apply {action!r} to a {tip.status} tip")

    verdicts = Archive(
        rules=archive.rules,
        rejected=rejected,
        excluded=excluded,
        failed=failed,
        conflict_losers=conflict_losers,
    )
    kept = {tip.id: tip for tip in tips.values() if not verdicts.blocks(tip)}
    return verdicts.model_copy(update={"tips": kept})


def visible(archive: Archive) -> list[Tip]:
    """Return undisputed tips in insertion order."""
    return [tip for tip in archive.tips.values() if tip.status != "disputed"]


def _escape(text: str) -> str:
    escaped = re.sub(r"([\\`*_\[\]~!])", r"\\\1", escape(text, quote=False))
    # One physical line keeps later lines of a tip from starting Markdown blocks.
    return escaped.replace("\n", "<br>")


def guide(archive: Archive, topic: str, *, linked: bool = False) -> str:
    """Render a topic's visible tips as Markdown with their status and citations."""
    tips = [tip for tip in visible(archive) if tip.topic == topic]
    if not tips:
        raise KeyError(topic)
    topics = {tip.topic for tip in visible(archive)}
    lines = [f"# {topic}", ""]
    for tip in tips:
        # The status prefix keeps tip text from starting a Markdown block.
        checked = tr("checked {date}", date=tip.checked)
        lines.append(f"- **{tr(tip.status)}** ({checked}): {_escape(tip.text)}")
        lines.append(f"  - {tr('Tip ID')}: `{tip.id}`")
        for url in tip.sources:
            location = f" ({_escape(tip.locations[url])})" if url in tip.locations else ""
            lines.append(f"  - {tr('Source')}: <{url}>{location}")
        lines += [f"  - {tr('Evidence')}: <{url}>" for url in tip.evidence]
        if related := [slug for slug in tip.related if slug in topics]:
            if linked:
                related = [f"[{slug}](#{slug})" for slug in related]
            lines.append(f"  - {tr('Related topics')}: {', '.join(related)}")
    return "\n".join(lines) + "\n"
