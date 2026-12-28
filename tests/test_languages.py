"""The CLI, user-facing previews and canonical protocol can use different languages."""

import json
import os
import subprocess
import sys

import pytest


def execute(*args, env_lang=None):
    env = os.environ.copy()
    env.pop("BMXV_LANG", None)
    if env_lang:
        env["BMXV_LANG"] = env_lang
    return subprocess.run([sys.executable, "-m", "bmxv", *args], env=env, timeout=20,
                          capture_output=True, text=True, input="")


@pytest.mark.parametrize("lang, prompt, word, status", [
    ("ko", "Three.js로 흰색 말티즈 이미지를 만들어 줘.", "프롬프트", "검증"),
    ("ja", "Three.jsで白いマルチーズの画像を生成して。", "プロンプト", "検証"),
    ("zh", "用Three.js生成一张白色马尔济斯犬的图片。", "提示词", "验证"),
    ("en", "Generate an image of a white Maltese using Three.js.", "prompt", "verified"),
])
def test_demo_and_user_input(lang, prompt, word, status):
    for result in (execute("--lang", lang, "demo", "--choice", "accept"),
                   execute("demo", prompt, "--lang", lang, "--choice", "original")):
        assert result.returncode == 0, result.stderr
        assert all(x in result.stdout for x in (word, status, "load-assets", "capture-frame", "side-light"))
    assert result.stdout.rstrip().endswith(prompt)


def test_defaults_to_korean_and_lang_overrides_environment():
    assert "북마크" in execute("--help").stdout
    assert "말티즈" in execute("demo").stdout
    assert "Maltese" in execute("demo", env_lang="en").stdout
    assert "マルチーズ" in execute("--lang=ja", "demo", env_lang="zh").stdout
    assert execute("--lang", "xx", "demo").returncode == 2


@pytest.mark.parametrize("lang", ["ko", "ja", "zh", "en"])
def test_protocol_keys_remain_stable(lang):
    result = execute("--lang", lang, "schema")
    assert set(json.loads(result.stdout)["properties"]) == {"tips", "removed"}


def test_retired_cli_surfaces_do_not_start_a_network_call():
    assert execute("x").returncode == 2
    assert execute("sync", "--x-api", "--agent", "missing").returncode == 2
    assert "--x-api" not in execute("sync", "--help").stdout


def test_bad_language_uses_valid_environment_and_blank_means_default():
    assert "Use --lang" in execute("--lang", "bad", "demo", env_lang="en").stderr
    assert "ko" in execute("--lang", "bad", "demo", env_lang="ja").stderr
    assert "말티즈" in execute("demo", env_lang="").stdout


def test_noninteractive_edit_is_actionable(tmp_path):
    args = ("--archive", str(tmp_path / "archive.json"))
    assert execute(*args, "init").returncode == 0
    result = execute(*args, "preview", "--choice", "edit")
    assert result.returncode == 1 and "터미널" in result.stderr


def test_translations_preserve_placeholders():
    from string import Formatter
    from bmxv.i18n import _catalog

    def fields(value):
        return sorted(field for _, field, _, _ in Formatter().parse(value) if field)

    for lang in ("ko", "ja", "zh"):
        assert set(_catalog(lang)) == set(_catalog("ko"))
        for key, value in _catalog(lang).items():
            assert value.strip()
            if key not in _catalog("en"):
                assert fields(key) == fields(value), key


@pytest.mark.parametrize("prompt", [
    "Three.js로 투명한 배경에 흰색 말티즈 이미지를 만들어 줘.",
    "Three.jsで白いマルチーズの画像を透明な背景で生成。",
    "用Three.js创建白色马尔济斯犬的透明背景图片。",
])
def test_background_constraints_in_cjk(prompt):
    result = execute("demo", prompt)
    assert "load-assets" in result.stdout and "side-light" not in result.stdout
    assert "load-assets" not in execute("demo", prompt.replace("Three.js", "NotThree.js")).stdout
