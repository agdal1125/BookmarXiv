"""Summarize an archive and point out what needs attention."""

from collections import Counter, defaultdict
from datetime import UTC, date, datetime

from .archive import STATUS_RANK, Archive, _post_key, visible
from .i18n import tr
from .preview import UNSAFE
from .sources import SourceError

SHOWN = 5


def _ranked(counts: dict[str, int]) -> list[tuple[str, int]]:
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))


def summarize(archive: Archive, *, stale_days: int = 180, today: date | None = None) -> dict:
    """Return JSON-safe counts and the tips that need attention."""
    if stale_days < 1:
        raise SourceError("Stale days must be at least 1")
    today = today or datetime.now(UTC).date()
    tips = list(archive.tips.values())
    statuses = Counter(tip.status for tip in tips)
    posts = set()
    authors = defaultdict(set)
    for url in (url for tip in tips for url in tip.sources):
        posts.add(_post_key(url))
        site, handle = url.split("/")[2:4]
        # x.com/i/status links do not name their author.
        if site == "x.com" and handle.lower() != "i":
            authors[handle.lower()].add(_post_key(url))
    conflicts = defaultdict(list)
    for tip in tips:
        if tip.status == "disputed":
            conflicts[tip.topic, tip.conflict].append(tip.id)
    stale = sorted((tip for tip in visible(archive) if (today - tip.checked).days > stale_days),
                   key=lambda tip: (tip.checked, tip.id))
    return {
        "tips": len(tips),
        "topics": dict(_ranked(Counter(tip.topic for tip in tips))),
        "statuses": {status: statuses[status] for status in ("verified", "untested", "tested", "disputed")},
        "sources": len(posts),
        "authors": [list(item) for item in _ranked({name: len(ids) for name, ids in authors.items()})[:5]],
        "stale_days": stale_days,
        "stale": [{"id": tip.id, "topic": tip.topic, "checked": tip.checked.isoformat()} for tip in stale],
        "untested": [tip.id for tip in tips if tip.status == "untested"],
        "conflicts": [{"topic": topic, "conflict": key, "ids": ids} for (topic, key), ids in conflicts.items()],
        "never_suggested": [tip.id for tip in visible(archive) if not tip.when],
    }


def _short(items: list[str]) -> str:
    more = [tr("+{count} more", count=len(items) - SHOWN)] if len(items) > SHOWN else []
    return ", ".join(items[:SHOWN] + more)


def render(summary: dict) -> str:
    """Render a summary as short plain text."""
    if not summary["tips"]:
        return tr("Your archive is empty. Sync or import some bookmarks first.")
    lines = [
        tr("Tips: {tips} · Topics: {topics}", tips=summary["tips"], topics=len(summary["topics"])),
        tr("Bookmarked posts: {count}", count=summary["sources"]),
        " · ".join(f"{tr(status)} {count}" for status, count in summary["statuses"].items()),
    ]
    if summary["authors"]:
        authors = ", ".join(f"@{name} ({count})" for name, count in summary["authors"])
        lines.append(tr("Top authors: {authors}", authors=authors))
    lines += ["", tr("Tips per topic")]
    lines += [f"  {topic}: {count}" for topic, count in summary["topics"].items()]

    disputed = [key for conflict in summary["conflicts"] for key in conflict["ids"]]
    stale = [f"{tip['id']} ({tip['topic']})" for tip in summary["stale"]]
    attention = [
        (tr("Conflicting tips ({count})", count=len(disputed)), disputed, "bmxv review"),
        (tr("Untested tips ({count})", count=len(summary["untested"])), summary["untested"], "bmxv review"),
        (tr("Not checked for over {days} days ({count})", days=summary["stale_days"], count=len(stale)),
         stale, "bmxv show TOPIC"),
        (tr("Never matched by preview, no search phrases ({count})", count=len(summary["never_suggested"])),
         summary["never_suggested"], None),
    ]
    lines.append("")
    if not any(items for _, items, _ in attention):
        lines.append(tr("Nothing needs attention."))
    else:
        lines.append(tr("Needs attention"))
    for label, items, command in attention:
        if items:
            lines.append(f"  {label}: {_short(items)}")
            if command:
                lines.append("    " + tr("Next: {command}", command=command))
    return UNSAFE.sub("", "\n".join(lines))
