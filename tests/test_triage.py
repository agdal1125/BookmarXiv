import json

import pytest

from bmxv.capture import Post
from bmxv.i18n import language
from bmxv.triage import as_json, rank, render

IMAGE = "https://pbs.twimg.com/media/synthetic.jpg"


def post(text="", number=1, **values):
    return Post(url=f"https://x.com/example/status/{number}", text=text, **values)


def one(text="", **values):
    return rank([post(text, **values)])[0]


@pytest.mark.parametrize("text, reason", [
    ("1. Install the tool\n2. Open the settings page", "steps"),
    ("Run npx create-app to start the project", "code or command"),
    ("이 프롬프트를 그대로 붙여넣어 보세요", "prompt"),
    ("1단계: 배경을 지우고 2단계: 조명을 추가하세요", "steps"),
    ("불투명도를 85%로 낮추면 그림자가 자연스러워요", "specific numbers or settings"),
    ("このプロンプトを使うと構図が安定します", "prompt"),
    ("手順：最初に背景を消して照明を足します", "steps"),
    ("第一步：先删除背景，然后添加两个光源", "steps"),
    ("把这个提示词直接复制到对话框里就可以", "prompt"),
])
def test_useful(text, reason):
    result = one(text)
    assert reason in result.reasons
    assert result.score > 0


@pytest.mark.parametrize("text, reason", [
    ("Comment GUIDE and I’ll DM you the full list", "engagement bait"),
    ("RT & follow to win the complete collection", "engagement bait"),
    ("Limited time offer, 50 seats for my course", "promotion"),
    ("This tool makes you 10x better at everything", "hype"),
    ("댓글 남기면 자료 전부 보내드려요", "engagement bait"),
    ("선착순 할인 중이니 지금 바로 신청하세요", "promotion"),
    ("이걸 쓰면 생산성이 10배 올라갑니다 여러분", "hype"),
    ("フォロー＆いいねした方に資料をプレゼント", "engagement bait"),
    ("期間限定クーポンを配布しています、お早めに", "promotion"),
    ("评论区留言，我把完整资料发给你们所有人", "engagement bait"),
    ("限时优惠，扫码加入我们的学习社群吧", "promotion"),
])
def test_low_priority(text, reason):
    result = one(text)
    assert reason in result.reasons
    assert result.score < 0


@pytest.mark.parametrize("text", [
    "Start by adding a support layer to the chart",
    "Follow these steps in the comment section of the file",
    "Reload the page and read the loaded config",
    "Render at 1024x1024 with opacity 85%",
    "用 ssh 设置端口转发，然后连接到服务器",
    "광고 카피를 쓸 때 고객의 말을 그대로 인용하세요",
])
def test_false_positives(text):
    assert not {"engagement bait", "promotion", "hype"} & set(one(text).reasons)


def test_claim_is_not_a_setting():
    assert "specific numbers or settings" not in one("Your workflow is now 300% faster than before").reasons
    assert "specific numbers or settings" in one("Set roughness to 85% before you render it").reasons


def test_missing_text():
    for item in (one(images=[IMAGE]), one(links=["https://example.com/a"]), one("https://t.co/abc")):
        assert (item.score, item.reasons) == (0, ["needs context"])
    assert one("Wow").reasons == one().reasons == ["too short"]
    assert "too short" not in one("`uv sync`").reasons


def test_order_and_duplicates():
    text = "Keep the camera low for a calmer scene"
    posts = [post(text, 1), post("Another plain remark about the scene", 2),
             post(text.upper() + "\n https://t.co/x", 3), post("Use this prompt for the scene", 4),
             post("", 5, images=[IMAGE]), post("", 6, images=[IMAGE])]
    ranked = rank(posts)
    assert [item.post.id for item in ranked] == ["4", "1", "2", "5", "6", "3"]
    assert ranked[-1].reasons == ["link", "near duplicate"]


def test_output():
    # Post already rejects control characters, so skip validation to check the second guard.
    unsafe = Post.model_construct(
        url="https://x.com/example/status/1", text="Use this prompt\n\x1b[31m\u202enow " + "가" * 200,
        links=[], images=[IMAGE])
    ranked = rank([unsafe])
    token = language.set("en")
    try:
        lines = render(ranked).splitlines()
    finally:
        language.reset(token)
    assert lines[:2] == ["1. [+3] prompt · image", "   https://x.com/example/status/1"]
    assert len(lines) == 3 and lines[2].endswith("…")
    assert "\x1b" not in lines[2] and "\u202e" not in lines[2]
    assert json.loads(as_json(ranked)) == [
        {"url": ranked[0].post.url, "score": 3, "reasons": ["prompt", "image"], "text": ranked[0].post.text}]
    assert "가" in as_json(ranked)
    assert render([]) == "" and as_json([]) == "[]"


@pytest.mark.parametrize("text", ["1" * 20000, "１" * 20000, "①a\n" * 6600])
def test_long_input_stays_fast(text):
    from time import perf_counter
    start = perf_counter()
    rank([Post(url="https://x.com/writer/status/2000000000000000001", text=text)])
    assert perf_counter() - start < 3
