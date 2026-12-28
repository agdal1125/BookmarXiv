"""Bridge one bmxv --agent request to a trusted HTTPS curator."""

import os
import sys
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlsplit

MAX_RESPONSE = 8 * 1024 * 1024


def main():
    url = urlsplit(os.getenv("BMXV_AGENT_URL", ""))
    token = os.getenv("BMXV_AGENT_TOKEN", "")
    if (url.scheme != "https" or not url.hostname or url.username is not None
            or url.query or url.fragment or not token or not token.isascii()
            or not token.isprintable() or " " in token):
        raise SystemExit("Invalid curator configuration")

    # Make exactly one TLS-verified request. Never forward private data to a redirect.
    conn = HTTPSConnection(url.hostname, port=url.port, timeout=840)
    try:
        conn.request("POST", url.path or "/", body=sys.stdin.buffer.read(), headers={
            "Authorization": f"Bearer {token}", "Content-Type": "application/json",
        })
        response = conn.getresponse()
        if response.status != 200 or response.headers.get_content_type() != "application/json":
            raise SystemExit("Curator refused the review")
        body = response.read(MAX_RESPONSE + 1)
        if len(body) > MAX_RESPONSE:
            raise SystemExit("Curator response too large")
        # bmxv validates the JSON and its page, account and revision before writing.
        sys.stdout.buffer.write(body)
    finally:
        conn.close()


if __name__ == "__main__":
    try:
        main()
    except (HTTPException, OSError, ValueError):
        raise SystemExit("Curator request failed") from None
