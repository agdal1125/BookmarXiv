"""Match saved tips to a task and preview a suggested rewrite."""

import re
import sys
from urllib.parse import urlsplit

from .archive import Archive, Tip, visible
from .i18n import tr

EXAMPLE_PROMPT = "Generate an image of a white Maltese using Three.js."
CHOICES = ("accept", "edit", "original")
# Terminal control and text-direction characters that saved text could use to disguise output.
UNSAFE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


def _contains(text: str, phrase: str) -> bool:
    # CJK words and particles can touch both each other and names like Three.js.
    left = r"(?<![a-zA-Z0-9_])" if phrase[0].isascii() else ""
    right = r"(?![a-zA-Z0-9_])" if phrase[-1].isascii() else ""
    return re.search(left + re.escape(phrase) + right, text, re.IGNORECASE) is not None


def matches(archive: Archive, prompt: str) -> list[Tip]:
    """Return visible tips that apply to the prompt and are not already covered by it."""
    text = " ".join(prompt.split())
    return [
        tip
        for tip in visible(archive)
        if tip.when
        and all(any(_contains(text, phrase) for phrase in group) for group in tip.when)
        and not any(_contains(text, phrase) for phrase in [*tip.avoid, tip.text.rstrip(".。")])
    ]


def _show(text: str) -> None:
    print(UNSAFE.sub("", text))


def _source(url: str) -> str:
    parts = urlsplit(url)
    if parts.hostname == "example.invalid":
        return tr("fictional bookmark {number}", number=parts.path.rsplit("/", 1)[-1])
    return url


def _rewrite(prompt: str, tips: list[Tip]) -> str:
    task = prompt.rstrip()
    separator = " " if task.endswith((".", "!", "?", "。", "！", "？")) else "\n"
    return task + separator + " ".join(tip.text for tip in tips)


def _ask() -> str:
    while True:
        answer = input(tr("Your choice [a/e/o]") + " ").strip().lower()
        for choice in CHOICES:
            if answer in (choice, choice[0]):
                return choice
        print(tr("Please enter a, e or o."))


def read_prompt(label: str) -> str:
    """Read until a lone "." in a terminal, or all of piped input."""
    if not sys.stdin.isatty():
        return sys.stdin.read()
    print(label, tr("Blank lines do not end input. Finish with a single period (.) on its own line."), sep="\n")
    lines = []
    while (line := input()) != ".":
        lines.append(line)
    return "\n".join(lines)


def preview(archive: Archive, prompt: str, choice: str | None) -> None:
    """Print a suggested rewrite and, when chosen, the final prompt. Never runs it."""
    tips = matches(archive, prompt)
    _show("BookmarXiv\n==========\n")
    original = f"{tr('Original task')}\n{prompt}"
    if not tips:
        _show(tr("No relevant tips found.") + "\n\n" + original)
        return

    rewrite = _rewrite(prompt, tips)
    _show(f"{original}\n\n{tr('Suggested rewrite')}\n{rewrite}\n\n{tr('Tips used')}")
    for number, tip in enumerate(tips, 1):
        _show(f"{number}. {tip.id} [{tr(tip.status)}]\n   {tip.text}")
        for url in tip.sources:
            location = f" ({tip.locations[url]})" if url in tip.locations else ""
            _show(f"   {tr('Source')}: {_source(url)}{location}")
        for url in tip.evidence:
            _show(f"   {tr('Evidence')}: {url}")
    print("\n" + tr("Choices: (a) accept rewrite, (e) edit, (o) keep original"))

    interactive = sys.stdin.isatty()
    if choice is None and not interactive:
        print(tr("Preview only. Use --choice accept, edit or original to select a prompt."))
        return
    try:
        choice = choice or _ask()
        if choice == "edit":
            edited = read_prompt(tr("Edited prompt (leave empty to keep the rewrite)"))
            if not (edited or interactive):
                raise EOFError
            selected = edited.strip() or rewrite
        else:
            selected = rewrite if choice == "accept" else prompt
    except EOFError:
        print("\n" + tr("No prompt selected."))
        return
    _show(f"\n{tr('Selected prompt')}\n{selected}")
