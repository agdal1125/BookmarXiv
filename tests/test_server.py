"""End-to-end tests for the read-only MCP server, run over real stdio."""

import asyncio
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryFile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
TIMEOUT = 30  # seconds, per server session or CLI command

STILLS = {"topic": "rendering-stills"}
NOTES = {"topic": "interview-notes"}
VERIFIED_URL = "https://threejs.org/manual/pages/tips.html"
WITHDRAWN_TEXT = "side lighting"


@asynccontextmanager
async def connect(*args, lang='en'):
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "bmxv", "--lang", lang, *args], cwd=ROOT
    )
    with TemporaryFile(mode="w+") as log:
        async with (
            asyncio.timeout(TIMEOUT),
            stdio_client(server, errlog=log) as (read, write),
            ClientSession(read, write) as session,
        ):
            init = await session.initialize()
            assert {"en": "Use original", "ko": "원문 사용", "ja": "元の依頼", "zh": "原始提示词"}[lang] in init.instructions
            yield session
        log.seek(0)
        assert "canary" not in log.read()


def call_demo(*calls):
    """Make each (tool, arguments) call in one demo session."""

    async def run():
        async with connect("mcp", "--demo") as session:
            return [await session.call_tool(tool, args) for tool, args in calls]

    return asyncio.run(run())


def run_cli(archive, *args):
    subprocess.run(
        [sys.executable, "-m", "bmxv", "--archive", str(archive), *args],
        cwd=ROOT,
        check=True,
        timeout=TIMEOUT,
    )


def text(result):
    return "\n".join(block.text for block in result.content if block.type == "text")


def test_only_the_two_read_tools_are_exposed():
    async def run():
        async with connect("mcp", "--demo") as session:
            return (await session.list_tools()).tools

    fields = {
        tool.name: set(tool.inputSchema.get("properties", {}))
        for tool in asyncio.run(run())
    }
    assert fields == {"list_topics": set(), "read_guide": {"topic"}}


def test_demo_lists_and_reads_visible_guides():
    topics, stills, notes = call_demo(
        ("list_topics", {}),
        ("read_guide", STILLS),
        ("read_guide", NOTES),
    )

    assert not topics.isError
    assert STILLS["topic"] in text(topics)
    assert NOTES["topic"] in text(topics)
    assert "private-canary" not in text(topics)

    for guide in (stills, notes):
        assert not guide.isError
        assert text(guide).strip()


def test_invalid_calls_share_one_fixed_error():
    results = call_demo(
        ("read_guide", {"topic": "private-canary"}),
        ("read_guide", {"topic": "unknown-canary"}),
        ("read_guide", {"topic": "../private-canary"}),
        ("read_guide", {"topic": "/tmp/private-canary"}),
        ("read_guide", {"topic": "file:///tmp/private-canary"}),
        ("unknown-canary", {}),
        ("read_guide", {"topic": 7}),
        ("read_guide", {"topic": ["rendering-stills"]}),
        ("read_guide", {}),
        ("read_guide", {**STILLS, "query": "canary"}),
        ("list_topics", {"query": "canary"}),
    )

    assert all(result.isError for result in results)
    # Identical results for different inputs mean nothing was echoed.
    assert all(result == results[0] for result in results)
    assert "canary" not in text(results[0])


def test_running_server_sees_withdrawal_by_another_process(tmp_path):
    archive = tmp_path / "archive"
    run_cli(archive, "import", "bmxv/example.json")
    imported = archive.read_bytes()

    async def run():
        async with connect("--archive", str(archive), "mcp") as session:
            before = await session.call_tool("read_guide", STILLS)
            after_reading = archive.read_bytes()
            run_cli(archive, "decide", "fail", "side-light")
            after = await session.call_tool("read_guide", STILLS)
            return before, after_reading, after

    # Assert outside the session so failures are not wrapped in ExceptionGroups.
    before, after_reading, after = asyncio.run(run())

    assert not before.isError
    assert VERIFIED_URL in text(before)
    assert WITHDRAWN_TEXT in text(before)
    assert after_reading == imported

    assert not after.isError
    assert VERIFIED_URL in text(after)
    assert WITHDRAWN_TEXT not in text(after)

def test_localized_stdio_guides_keep_tool_names_ids_and_sources():
    async def run():
        for lang, label in [("ko", "검증됨"), ("ja", "検証済み"), ("zh", "已验证")]:
            async with connect("mcp", "--demo", lang=lang) as session:
                tool_names = [t.name for t in (await session.list_tools()).tools]
                result = text(await session.call_tool("read_guide", STILLS))
                assert tool_names == ["list_topics", "read_guide"]
                assert label in result and "capture-frame" in result and VERIFIED_URL in result
    asyncio.run(run())
