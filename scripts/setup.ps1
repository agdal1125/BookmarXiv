# Windows counterpart of setup.sh. Only -GitHub may create a private archive.
param([string]$GitHub)
$ErrorActionPreference = 'Stop'

function Invoke-Checked([string]$Message, [scriptblock]$Command) {
    & $Command
    if ($LASTEXITCODE) { throw $Message }
}

function Get-Digest([string]$Path) {
    [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([IO.File]::ReadAllBytes($Path)))
}

$encoding = [Console]::OutputEncoding
try {
    [Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
    if ($PSBoundParameters.ContainsKey('GitHub')) {
        if ($GitHub -notmatch '\A[A-Za-z0-9_-]+\z') { throw 'GitHub 사용자명만 입력하세요. @나 주소는 빼 주세요.' }
        if ($env:BMXV_ARCHIVE) { throw 'BMXV_ARCHIVE가 설정돼 있습니다. 로컬 보관함과 GitHub 중 사용할 곳을 확인하세요.' }
    }

    $local = Join-Path $env:USERPROFILE '.local\bin'
    if (($env:Path -split ';') -notcontains $local) {
        $env:Path += ";$local"
        '새 터미널에서도 설치한 도구를 쓰려면 다음을 실행하세요.'
        '$env:Path += ";$env:USERPROFILE\.local\bin"'
    }
    $bootstrap = Join-Path $PSScriptRoot 'bootstrap.ps1'
    if (-not (Get-Command uv -CommandType Application -ErrorAction SilentlyContinue)) {
        Invoke-Checked 'uv를 준비하지 못했습니다. https://docs.astral.sh/uv/getting-started/installation/' { & $bootstrap uv }
    }
    $bin = uv tool dir --bin
    $tools = uv tool dir
    $bmxv = Join-Path $bin 'bmxv.exe'
    $python = Join-Path $tools 'bmxv\Scripts\python.exe'
    $wheel = 'https://github.com/agdal1125/BookmarXiv/releases/download/v0.5.0/bmxv-0.5.0-py3-none-any.whl#sha256=d9fb439e207e437be584b78ede577b44d05c0133a1002d6675fd1d4405e6e7d4'
    if (-not (Test-Path -LiteralPath $bmxv)) {
        Invoke-Checked 'BookmarXiv를 설치하지 못했습니다.' {
            uv tool install --quiet --python '>=3.11' $wheel
        }
    }
    $installed = Join-Path $tools 'bmxv\Scripts\bmxv.exe'
    if (-not (Test-Path -LiteralPath $python) -or -not (Test-Path -LiteralPath $installed) -or
        (Get-Digest $bmxv) -ne (Get-Digest $installed)) {
        throw '기존 bmxv가 uv로 설치한 도구와 다릅니다. 설치 경로를 확인하세요.'
    }
    & $python -I -c "import sys, bmxv.store; sys.exit(not hasattr(bmxv.store, 'lock'))"
    if ($LASTEXITCODE) {
        throw "설치된 bmxv가 Windows를 지원하지 않는 이전 버전입니다. 다음을 실행한 뒤 다시 시도하세요.`nuv tool install --force '$wheel'"
    }
    "실행 파일  $bmxv"
    $found = Get-Command bmxv -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $found -or $found.Source -ne $bmxv) {
        '새 터미널에서 bmxv 명령을 찾지 못하면 위의 전체 경로를 사용하세요.'
    }
    Invoke-Checked '데모를 실행하지 못했습니다.' { & $bmxv --lang ko demo '하얀 강아지 사진을 만들어 줘.' --choice accept }

    # Test the installed server over stdio, without opening a user's AI client.
    # Keep this ASCII: Windows PowerShell 5.1 pipes nothing else intact.
    Invoke-Checked '가상 보관함을 MCP로 읽지 못했습니다.' {
        @'
import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def check():
    server = StdioServerParameters(command=sys.argv[1], args=["--lang", "ko", "mcp", "--demo"])
    async with asyncio.timeout(60), stdio_client(server) as streams, ClientSession(*streams) as client:
        await client.initialize()
        topics = await client.call_tool("list_topics", {})
        guide = await client.call_tool("read_guide", {"topic": "rendering-stills"})
        if (topics.isError or "rendering-stills" not in topics.content[0].text.splitlines()
                or guide.isError or "https://threejs.org/manual/pages/tips.html" not in guide.content[0].text):
            raise RuntimeError("MCP demo failed")

asyncio.run(check())
'@ | & $python -I - $bmxv
    }
    '가상 보관함에서 주제와 출처를 확인했습니다. (MCP)'

    if ($GitHub) {
        if (-not (Get-Command gh -CommandType Application -ErrorAction SilentlyContinue)) {
            Invoke-Checked 'GitHub CLI를 설치하세요. https://cli.github.com/' { & $bootstrap gh }
        }
        $login = gh api user --hostname github.com --jq .login
        if ($LASTEXITCODE) { throw 'GitHub에 연결하지 못했습니다. 로그인하려면 gh auth login --hostname github.com --web 을 실행하세요.' }
        if ($login -cne $GitHub) { throw '로그인 계정과 지정한 GitHub 사용자명이 다릅니다. 대소문자도 확인하세요.' }
        $failed = '비공개 보관함을 확인하지 못했습니다. 위의 안내를 확인하세요.'
        Invoke-Checked $failed { & $bmxv --lang ko init }
        Invoke-Checked $failed { & $bmxv --lang ko --repo "$login/BookmarXiv-archive" sync --status }
        Invoke-Checked $failed { $null = & $bmxv --lang ko --repo "$login/BookmarXiv-archive" topics }
        '비공개 보관함에서 주제 목록을 읽었습니다. 이번 설치에서는 북마크를 추가하거나 변경하지 않았습니다.'
    }
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
} finally {
    [Console]::OutputEncoding = $encoding
}
