import subprocess
import sys
from unittest.mock import Mock, call

import pytest

from bmxv import runner
from bmxv.sources import SourceError

SECRET = "private-canary"


def fake(script, *args):
    prelude = "import json, os, sys; data = sys.stdin.read(); sys.stderr.write(data); "
    return [sys.executable, "-c", prelude + script, *args]


def assert_redacted(command, capfd):
    with pytest.raises(SourceError) as caught:
        runner.invoke(command, {"text": SECRET})
    error = caught.value
    assert error.__cause__ is None and (error.__suppress_context__ or error.__context__ is None)
    assert SECRET not in repr(error)
    assert not any(capfd.readouterr())


def test_invoke_round_trips_json_without_a_shell():
    argument = "$HOME; echo *"
    request = {"text": 'café\n"quoted"', "items": [1, None]}
    script = "print(json.dumps({'request': json.loads(data), 'args': sys.argv[1:]}))"
    response = runner.invoke(fake(script, argument), request)
    assert response == {"request": request, "args": [argument]}


def test_invoke_drops_tokens_and_disables_auto_memory(monkeypatch):
    expected = dict.fromkeys(["GH_TOKEN", "GITHUB_TOKEN", "BMXV_X_TOKEN", "BMXV_X_TOKEN_FILE"])
    expected["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    for key in expected:
        monkeypatch.setenv(key, SECRET)
    script = "print(json.dumps({key: os.environ.get(key) for key in sys.argv[1:]}))"
    assert runner.invoke(fake(script, *expected), {}) == expected


@pytest.mark.parametrize("command", [
    pytest.param(fake("print(data); sys.exit(3)"), id="nonzero"),
    pytest.param(fake("print('not json', data)"), id="malformed"),
    pytest.param(fake("print('[' + data + ']')"), id="non-object"),
    pytest.param(fake("sys.stdout.buffer.write(b'\\xff' + data.encode())"), id="non-utf8"),
    pytest.param(["/nonexistent/bmxv-fake"], id="missing"),
])
def test_invoke_failures_are_redacted(command, capfd):
    assert_redacted(command, capfd)


def test_invoke_timeout_is_redacted(monkeypatch, capfd):
    run = Mock(side_effect=subprocess.TimeoutExpired("fake", 1, SECRET, SECRET))
    monkeypatch.setattr(subprocess, "run", run)
    assert_redacted(["fake"], capfd)
    assert run.call_args.kwargs["timeout"] > 0


def test_loop_runs_first_then_retries_until_interrupted(monkeypatch, capsys):
    job = Mock(side_effect=[None, ValueError(SECRET), OSError(SECRET)])
    sleep = Mock(side_effect=[None, None, KeyboardInterrupt])
    monkeypatch.setattr("time.sleep", sleep)
    with pytest.raises(KeyboardInterrupt):
        runner.loop(job, 2)
    assert job.call_count == 3
    assert sleep.call_args_list == [call(120)] * 3
    out, err = capsys.readouterr()
    first, second = err.splitlines()
    assert first and first == second and SECRET not in out + err


def test_loop_propagates_unrecoverable_errors(monkeypatch):
    monkeypatch.setattr("time.sleep", Mock(side_effect=KeyboardInterrupt))
    with pytest.raises(RuntimeError):
        runner.loop(Mock(side_effect=RuntimeError), 1)


def test_loop_explains_recoverable_source_errors(monkeypatch, capsys):
    monkeypatch.setattr("time.sleep", Mock(side_effect=KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        runner.loop(Mock(side_effect=SourceError("Renew the X token")), 1)
    assert "Renew the X token" in capsys.readouterr().err


@pytest.mark.parametrize("minutes", [0, -1, True, 1.5, "5", None])
def test_loop_rejects_invalid_interval_before_running(minutes):
    with pytest.raises((TypeError, ValueError)):
        runner.loop(lambda: pytest.fail("job ran"), minutes)
