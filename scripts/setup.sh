#!/bin/sh
# Run with sh on macOS or Linux. Only --github may create a private archive.
set -eu

fail() {
    printf '%s\n' "$1" >&2
    exit 1
}

case "$#:${1-}" in
    0:) ;;
    2:--github)
        case "$2" in
            ''|*[!A-Za-z0-9_-]*) fail 'GitHub 사용자명만 입력하세요. @나 주소는 빼 주세요.' ;;
        esac
        [ -z "${BMXV_ARCHIVE-}" ] || fail 'BMXV_ARCHIVE가 설정돼 있습니다. 로컬 보관함과 GitHub 중 사용할 곳을 확인하세요.'
        ;;
    *) fail '사용법  sh scripts/setup.sh [--github GITHUB_LOGIN]' ;;
esac

case ":$PATH:" in
    *":$HOME/.local/bin:"*) ;;
    *) export PATH="$PATH:$HOME/.local/bin"
       printf '%s\n' '새 터미널에서도 설치한 도구를 쓰려면 다음을 실행하세요.' 'export PATH="$PATH:$HOME/.local/bin"' ;;
esac
if ! command -v uv >/dev/null; then
    sh "$(dirname "$0")/bootstrap.sh" uv ||
        fail 'uv를 준비하지 못했습니다. https://docs.astral.sh/uv/getting-started/installation/'
fi
bin=$(uv tool dir --bin)
tools=$(uv tool dir)
bmxv="$bin/bmxv"
python="$tools/bmxv/bin/python"
if [ ! -x "$bmxv" ]; then
    uv tool install --quiet --python '>=3.11' \
        'https://github.com/agdal1125/BookmarXiv/releases/download/v0.5.0/bmxv-0.5.0-py3-none-any.whl#sha256=d9fb439e207e437be584b78ede577b44d05c0133a1002d6675fd1d4405e6e7d4'
fi
[ -x "$python" ] && [ "$bmxv" -ef "$tools/bmxv/bin/bmxv" ] ||
    fail '기존 bmxv가 uv로 설치한 도구와 다릅니다. 설치 경로를 확인하세요.'
printf '실행 파일  %s\n' "$bmxv"
if [ "$(command -v bmxv || true)" != "$bmxv" ]; then
    printf '%s\n' '새 터미널에서 bmxv 명령을 찾지 못하면 위의 전체 경로를 사용하세요.'
fi
"$bmxv" --lang ko demo '하얀 강아지 사진을 만들어 줘.' --choice accept

# Test the installed server over stdio, without opening a user's AI client.
"$python" -I - "$bmxv" <<'PY'
import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def check():
    server = StdioServerParameters(command=sys.argv[1], args=["--lang", "ko", "mcp", "--demo"])
    async with asyncio.timeout(30), stdio_client(server) as streams, ClientSession(*streams) as client:
        await client.initialize()
        topics = await client.call_tool("list_topics", {})
        guide = await client.call_tool("read_guide", {"topic": "rendering-stills"})
        if (topics.isError or "rendering-stills" not in topics.content[0].text.splitlines()
                or guide.isError or "https://threejs.org/manual/pages/tips.html" not in guide.content[0].text):
            raise RuntimeError("MCP demo failed")

asyncio.run(check())
print("가상 보관함에서 주제와 출처를 확인했습니다. (MCP)")
PY

[ "$#" -gt 0 ] || exit 0
command -v gh >/dev/null || sh "$(dirname "$0")/bootstrap.sh" gh || fail 'GitHub CLI를 설치하세요. https://cli.github.com/'
login=$(gh api user --hostname github.com --jq .login 2>/dev/null) ||
    fail 'GitHub에 연결하지 못했습니다. 로그인하려면 gh auth login --hostname github.com --web 을 실행하세요.'
[ "$login" = "$2" ] || fail '로그인 계정과 지정한 GitHub 사용자명이 다릅니다. 대소문자도 확인하세요.'
"$bmxv" --lang ko init
"$bmxv" --lang ko --repo "$login/BookmarXiv-archive" sync --status
"$bmxv" --lang ko --repo "$login/BookmarXiv-archive" topics >/dev/null
printf '%s\n' '비공개 보관함에서 주제 목록을 읽었습니다. 이번 설치에서는 북마크를 추가하거나 변경하지 않았습니다.'
