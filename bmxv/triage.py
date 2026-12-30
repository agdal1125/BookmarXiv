"""Guess which captured posts to review first. A priority guess, never a fact check or a filter."""

import json
import re
from dataclasses import dataclass

from .capture import Post
from .i18n import tr
from .preview import UNSAFE

URL = re.compile(r"https?://[!-~]+", re.IGNORECASE)
SHORT = 15


def _rule(words: str, other: str = r"(?!)") -> re.Pattern:
    # ASCII words need boundaries ("rt" in "start") but may touch CJK particles.
    return re.compile(rf"(?<![a-z0-9_])(?:{words})(?![a-z0-9_])|{other}", re.IGNORECASE | re.MULTILINE)


HYPE = _rule(
    r"\d{1,9}x (?:better|faster|more|your|productivity)|\d{1,9}% (?:better|faster|more|free|guaranteed)"
    r"|insane|mind[- ]?blowing|game[- ]?changer|changes everything|you won['’]?t believe|blow your mind",
    r"\d{1,9}배\s*(?:더|빠|좋|향상|효율|생산|성장|쉽|나은|이상)|(?:생산성|효율|속도|매출)[이가을를]?\s*\d{1,9}배|\d{1,9}%\s*(?:무료|보장)"
    r"|미쳤|미친|충격|대박|역대급|소름"
    r"|(?:生産性|効率|速度|売上)[がをはも]?\s*\d{1,9}倍|\d{1,9}倍(?:速|効率|の生産性)|ヤバい|やばい|神ツール|革命的|衝撃"
    r"|(?:效率|速度|收入)(?:提升|提高|翻)?了?\s*\d{1,9}倍|炸裂|颠覆|震惊|神器|太强了|逆天",
)
# Label (also the tr() key), weight, pattern.
SIGNALS = (
    ("steps", 3, _rule(
        r"step[- ]by[- ]step|step ?\d{1,9}",
        r"\d{1,9}\s*단계|단계별|순서대로|ステップ\s*\d|手順|步骤|第[一二三1-3]步"
        r"|^[ \t]*(?:\d{1,2}[.)](?!\d)|[①②③]).+\n(?:.*\n){0,20}?[ \t]*(?:\d{1,2}[.)](?!\d)|[②③④])")),
    ("code or command", 3, _rule(
        r"(?:npm|npx|pip|uv|uvx|brew|docker|git|cargo|apt) (?:install|i|run|add|clone|pull|sync|tap|compose|create|build|test|exec|system|builder|commit|push|stash|rebase|checkout|switch|reset|log|diff|-\S+)"
        r"|curl -\S+",
        r"```|`[^`\n]+`|^[ \t]*\$ \S|(?<![\w-])[a-z][\w.]{1,20} -(?:[a-z]|\d)(?![\w-])|(?<![\w-])--[a-z][a-z0-9-]+|^[ \t]*(?:import|from|def|const) [\w{ ,}]+[ (=:]")),
    ("prompt", 2, _rule(r"prompts?", r"프롬프트|プロンプト|提示词|提示詞")),
    ("specific numbers or settings", 2, _rule(
        r"\d{1,9}(?:\.\d{1,9})? ?(?:px|ms|fps|mm|kb|mb|gb|tokens?|seconds?|minutes?)|\d{1,9}x\d{1,9}"
        r"|(?:temperature|top_p|top_k|seed|cfg|fov|opacity|roughness)\s*[:=]?\s*\d{1,9}(?:\.\d{1,9})?",
        r"\d{1,9}(?:\.\d{1,9})?\s?(?:°|度|℃|초|분|픽셀|토큰|秒|分钟|分間|像素|トークン|ピクセル)"
        r"|\d{1,3}\s?%\s?(?:으?로(?![가-힣])|に(?:設定|し|下げ|上げ))|(?:调|设|降|升|改)[到为至成]\s?\d{1,3}\s?%"
        r"|(?<![a-z])(?:to|at) \d{1,3}\s?%"
        r"|(?<![a-z])(?:ctrl|cmd|alt|option|shift|command)\s?\+\s?[a-z0-9]|[⌘⌥⌃]\s?[a-z0-9]"
        r"|(?:settings|preferences|설정|設定|设置)[^\n]{0,10}(?:>|→|›)")),
    ("promotion", -3, _rule(
        r"discount|coupon|promo code|sponsored|affiliate|limited[- ]time|buy now|sign up now|enroll (?:now|at|today)|\d{1,2}% off",
        r"#ad(?![a-z0-9_])|#PR(?![a-z0-9_])|할인|쿠폰|선착순|수강생|무료\s?강의|유료\s?광고|#광고|\[광고\]|협찬"
        r"|割引|半額|(?:本日|今日|人数|先着)[^\n]{0,4}限定|クーポン|期間限定|今なら無料|公式LINE|优惠|折扣|限时|扫码|加微信|报名|名额")),
    ("engagement bait", -4, _rule(
        r"comment\s+[^\n]{1,50}?(?:i['’]?ll|i will|and get)|comment\s+[\"“'‘]\w+[\"”'’]?|dm me"
        r"|follow (?:me|for more|and (?:rt|retweet|repost|comment))|like (?:and|&|\+) (?:rt|retweet|repost|follow)"
        r"|(?:rt|retweet|repost)\s*(?:and|&|\+|this|if|to)",
        r"댓글[^\n]{0,25}(?:보내|드려|드릴|드립|공유)|팔로우\s?(?:하고|하면|해주|부탁|필수)|리트윗\s?(?:하|부탁)|맞팔"
        r"|フォロー[」』]?\s?(?:[&＆+＋]|して|と)|いいね[」』]?\s?(?:[&＆+＋]|して|と)|(?:コメント|リプ)[^\n]{0,25}(?:送り|送る|DM|プレゼント)"
        r"|评论[^\n]{0,20}(?:发你|发给|送你|领取|私信)|关注(?:我|并)|(?<!报名)私信(?:我|领)|点赞[^\n]{0,4}(?:关注|收藏|转发)|转发(?:抽|给)|コメントして(?:くだ|ね)|保存推奨")),
    ("hype", -2, HYPE),
)
LINK, IMAGE, TOO_SHORT, DUPLICATE = 1, 1, -2, -5


@dataclass(frozen=True)
class Ranked:
    post: Post
    score: int
    reasons: list[str]


def _score(post: Post) -> Ranked:
    body = URL.sub("", post.text).strip()
    found = []
    for label, weight, pattern in SIGNALS:
        # "300% faster" is a claim, not a setting.
        text = HYPE.sub("", body) if label == "specific numbers or settings" else body
        if pattern.search(text):
            found.append((label, weight))
    link = bool(post.links or URL.search(post.text))
    if len("".join(body.split())) < SHORT and not any(weight > 0 for _, weight in found):
        # The content may be in the attachment, which these rules cannot read.
        found.append(("needs context", 0) if link or post.images else ("too short", TOO_SHORT))
    else:
        found += [("link", LINK)] * link + [("image", IMAGE if any(w > 0 for _, w in found) else 0)] * bool(post.images)
    return Ranked(post, sum(weight for _, weight in found), [label for label, _ in found])


def rank(posts: list[Post]) -> list[Ranked]:
    """Return every post, highest score first. Ties keep their captured order."""
    ranked, seen = [], set()
    for post in posts:
        item = _score(post)
        key = "".join(URL.sub("", post.text).casefold().split())
        if len(key) >= SHORT:
            if key in seen:
                item = Ranked(post, item.score + DUPLICATE, [*item.reasons, "near duplicate"])
            seen.add(key)
        ranked.append(item)
    return sorted(ranked, key=lambda item: -item.score)


def render(ranked: list[Ranked]) -> str:
    lines = []
    for number, item in enumerate(ranked, 1):
        text = UNSAFE.sub("", " ".join(item.post.text.split()))
        reasons = " · ".join(tr(reason) for reason in item.reasons)
        lines.append(f"{number}. [{item.score:+d}] {reasons}".rstrip())
        lines.append(f"   {item.post.url}")
        if text:
            lines.append("   " + (text[:100] + "…" if len(text) > 100 else text))
    return "\n".join(lines)


def as_json(ranked: list[Ranked]) -> str:
    return json.dumps(
        [{"url": item.post.url, "score": item.score, "reasons": item.reasons, "text": item.post.text}
         for item in ranked],
        ensure_ascii=False, indent=2)
