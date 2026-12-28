"""Run trusted JSON commands and repeat jobs in the foreground."""

import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Sequence

from .i18n import tr
from .sources import SourceError

_TIMEOUT_SECONDS = 900
_MAX_MINUTES = 525_600


def invoke(command: Sequence[str], request: dict) -> dict:
    """Send request as JSON to a trusted command and return its JSON object."""
    env = {key: value for key, value in os.environ.items()
           if key not in {"GH_TOKEN", "GITHUB_TOKEN"} and not key.startswith("BMXV_X_")}
    env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    payload = json.dumps(request).encode()
    # Underlying errors can carry customer content, so only fixed messages escape.
    try:
        result = subprocess.run(
            command,
            input=payload,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            timeout=_TIMEOUT_SECONDS,
            check=True,
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        raise SourceError("Curator command failed or timed out") from None
    try:
        response = json.loads(result.stdout.decode())
    except ValueError:
        raise SourceError("Curator returned invalid JSON") from None
    if not isinstance(response, dict):
        raise SourceError("Curator did not return a JSON object")
    return response


def loop(job: Callable[[], object], minutes: int) -> None:
    """Run job serially, sleeping after each run, until interrupted."""
    if type(minutes) is not int or not 1 <= minutes <= _MAX_MINUTES:
        raise ValueError(f"minutes must be an integer from 1 to {_MAX_MINUTES}")
    while True:
        try:
            job()
        except SourceError as exc:
            print(tr(str(exc)), tr("Retrying after the configured interval."), file=sys.stderr)
        except (OSError, ValueError):
            print(tr("Sync failed. Retrying after the configured interval."), file=sys.stderr)
        time.sleep(minutes * 60)
