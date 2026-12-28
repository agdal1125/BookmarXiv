"""Keep user text and protocol values separate from interface translations."""

import json
from contextvars import ContextVar
from functools import lru_cache
from importlib.resources import files

LANGUAGES = ("ko", "en", "ja", "zh")
language = ContextVar("language", default="ko")


@lru_cache
def _catalog(lang: str) -> dict[str, str]:
    return json.loads(files("bmxv").joinpath("locales", lang + ".json").read_text(encoding="utf-8"))


def tr(message: str, **values) -> str:
    text = _catalog(language.get()).get(message, message)
    return text.format(**values) if values else text


def document(name: str) -> str:
    suffix = "" if language.get() == "ko" else "." + language.get()
    return files("bmxv").joinpath(name + suffix + ".md").read_text(encoding="utf-8")
