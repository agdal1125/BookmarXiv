"""Exercise the example's stdin/stdout boundary without a real account or network."""

import io
import json
import runpy
import sys
from http.client import HTTPSConnection
from pathlib import Path
from unittest.mock import Mock

import pytest

from bmxv import runner
from bmxv.sources import SourceError

AGENT = Path(__file__).parents[1] / "examples" / "github-actions" / "agent.py"
REQUEST = {"account": "@reader", "rules": "private-rule"}


@pytest.fixture
def endpoint(monkeypatch):
    monkeypatch.setenv("BMXV_AGENT_URL", "https://curator.example/review")
    monkeypatch.setenv("BMXV_AGENT_TOKEN", "agent-secret")
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(json.dumps(REQUEST).encode())))
    client = Mock(spec=HTTPSConnection)
    monkeypatch.setattr("http.client.HTTPSConnection", client)
    response = client.return_value.getresponse.return_value
    response.status = 200
    response.headers.get_content_type.return_value = "application/json"
    response.read.return_value = b'{"ids":["101"]}'
    return client


def test_single_authenticated_post(endpoint, capsys):
    runpy.run_path(str(AGENT), run_name="__main__")
    endpoint.assert_called_once()
    assert endpoint.call_args.args[0] == "curator.example"
    request = endpoint.return_value.request
    request.assert_called_once()
    assert request.call_args.args == ("POST", "/review")
    assert request.call_args.kwargs["headers"] == {
        "Authorization": "Bearer agent-secret", "Content-Type": "application/json"
    }
    assert json.loads(request.call_args.kwargs["body"]) == REQUEST
    out, err = capsys.readouterr()
    assert json.loads(out) == {"ids": ["101"]} and not err


@pytest.mark.parametrize("url", [
    "", "http://curator.example", "https:///review", "https://user:pass@curator.example/",
    "https://curator.example/?secret=key", "https://curator.example/#part",
])
def test_unsafe_endpoints_fail_before_transmission(url, endpoint, monkeypatch, capsys):
    monkeypatch.setenv("BMXV_AGENT_URL", url)
    with pytest.raises(SystemExit):
        runpy.run_path(str(AGENT), run_name="__main__")
    endpoint.assert_not_called()
    assert not any(capsys.readouterr())


@pytest.mark.parametrize("token", ["", "secret\r\nother: header"])
def test_bad_credentials_never_send_data(token, endpoint, monkeypatch):
    monkeypatch.setenv("BMXV_AGENT_TOKEN", token)
    with pytest.raises(SystemExit):
        runpy.run_path(str(AGENT), run_name="__main__")
    endpoint.assert_not_called()


@pytest.mark.parametrize("status,media", [(302, "application/json"), (401, "application/json"),
                                           (503, "application/json"), (200, "text/html")])
def test_no_redirects_or_error_bodies(status, media, endpoint, capsys):
    response = endpoint.return_value.getresponse.return_value
    response.status = status
    response.headers.get_content_type.return_value = media
    with pytest.raises(SystemExit):
        runpy.run_path(str(AGENT), run_name="__main__")
    endpoint.return_value.request.assert_called_once()
    response.read.assert_not_called()
    assert not any(capsys.readouterr())


def test_oversized_body_is_never_forwarded(endpoint, capsys):
    response = endpoint.return_value.getresponse.return_value
    response.read.side_effect = lambda limit: b"x" * limit
    with pytest.raises(SystemExit):
        runpy.run_path(str(AGENT), run_name="__main__")
    assert not any(capsys.readouterr())


def test_runner_redacts_agent_failures(monkeypatch, capfd):
    monkeypatch.setenv("BMXV_AGENT_URL", "http://invalid.example/")
    monkeypatch.setenv("BMXV_AGENT_TOKEN", "agent-secret")
    with pytest.raises(SourceError) as caught:
        runner.invoke([sys.executable, "-I", str(AGENT)], REQUEST)
    assert "private-rule" not in str(caught.value) and "agent-secret" not in str(caught.value)
    assert not any(capfd.readouterr())
