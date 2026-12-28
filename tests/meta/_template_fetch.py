"""Fetch files from the template repository for the network-dependent parity tests.

The one decision made here is which failures are findings about *this* repo:

* **A 4xx fails.** The server answered, and the answer is that the pinned ref or the path
  is wrong.
* **A 5xx or a 429 is retried, then skips.** The server never got as far as looking at the
  path, so it says nothing about the pin. ``main`` went red on exactly this: a CDN
  ``503 Backend.max_conn reached`` reported as "the pinned ref or the path is wrong".
* **A transport failure skips.** An offline machine cannot tell a healthy repository from
  a broken one.
"""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

import pytest

# Seconds to wait before each retry. Kept short: rhiza-task enforces a 60 s per-test timeout.
_RETRY_DELAYS_SECONDS = (1.0, 3.0)

_TOO_MANY_REQUESTS = 429
_FIRST_SERVER_ERROR = 500


def _is_transient(code: int) -> bool:
    """Whether an HTTP status describes the server's health rather than the URL."""
    return code == _TOO_MANY_REQUESTS or code >= _FIRST_SERVER_ERROR


def fetch(url: str, *, what: str, timeout: float) -> bytes:
    """GET ``url``, failing on a client error and skipping when the server is unavailable."""
    # The scheme is fixed by each caller's literal prefix, but the repository and ref come
    # from a file, so ruff and bandit see a computed URL and cannot rule out `file:` or a
    # custom scheme (S310/B310). Re-assert it, which is what makes the suppressions below
    # true rather than merely quiet.
    assert urlparse(url).scheme == "https", f"refusing to fetch a non-https URL: {url}"
    for delay in (*_RETRY_DELAYS_SECONDS, None):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310  # nosec B310
                return bytes(response.read())
        except urllib.error.HTTPError as exc:
            if not _is_transient(exc.code):
                pytest.fail(f"HTTP {exc.code} fetching {what} from {url}: the pinned ref or the path is wrong")
            if delay is None:
                pytest.skip(f"HTTP {exc.code} fetching {what} from {url} after retries; parity check skipped")
            time.sleep(delay)
        except OSError as exc:  # URLError and TimeoutError are both subclasses
            pytest.skip(f"cannot reach {url} ({exc}); network-dependent parity check skipped")
    pytest.fail("unreachable: the last attempt returns, fails or skips")
