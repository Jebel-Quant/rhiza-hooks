"""Tests for the failure classification in ``_template_fetch``, without the network."""

from __future__ import annotations

import io
import urllib.error
from email.message import Message

import _template_fetch
import pytest

_URL = "https://example.invalid/file"


def _http_error(code: int) -> urllib.error.HTTPError:
    """An ``HTTPError`` as ``urlopen`` would raise it."""
    return urllib.error.HTTPError(_URL, code, "error", Message(), None)


@pytest.fixture
def respond(monkeypatch: pytest.MonkeyPatch):
    """Script what successive ``urlopen`` calls do; returns the list of URLs requested."""

    def install(*outcomes: bytes | Exception) -> list[str]:
        """Serve ``outcomes`` in order, raising those that are exceptions."""
        remaining = iter(outcomes)
        calls: list[str] = []

        def urlopen(url: str, timeout: float) -> io.BytesIO:
            """Stand in for ``urllib.request.urlopen``."""
            calls.append(url)
            outcome = next(remaining)
            if isinstance(outcome, Exception):
                raise outcome
            return io.BytesIO(outcome)

        monkeypatch.setattr(_template_fetch.urllib.request, "urlopen", urlopen)
        monkeypatch.setattr(_template_fetch.time, "sleep", lambda _seconds: None)
        return calls

    return install


@pytest.mark.parametrize("code", [429, 500, 503])
def test_transient_error_is_retried(respond, code: int) -> None:
    """One bad response from a struggling server does not lose the check."""
    calls = respond(_http_error(code), b"content")
    assert _template_fetch.fetch(_URL, what="x", timeout=1) == b"content"
    assert len(calls) == 2


def test_persistent_server_error_skips(respond) -> None:
    """A server that stays down says nothing about the pin, so it is not a failure."""
    calls = respond(*[_http_error(503)] * 3)
    with pytest.raises(pytest.skip.Exception, match="HTTP 503"):
        _template_fetch.fetch(_URL, what="x", timeout=1)
    assert len(calls) == 3


@pytest.mark.parametrize("code", [403, 404])
def test_client_error_fails_without_retry(respond, code: int) -> None:
    """A wrong ref or path is a real finding and must stay a failure."""
    calls = respond(_http_error(code))
    with pytest.raises(pytest.fail.Exception, match="pinned ref or the path is wrong"):
        _template_fetch.fetch(_URL, what="x", timeout=1)
    assert len(calls) == 1


@pytest.mark.parametrize("error", [urllib.error.URLError("no route"), TimeoutError("slow")])
def test_transport_failure_skips(respond, error: Exception) -> None:
    """An offline machine skips."""
    respond(error)
    with pytest.raises(pytest.skip.Exception, match="cannot reach"):
        _template_fetch.fetch(_URL, what="x", timeout=1)


def test_non_https_url_is_refused() -> None:
    """The scheme assertion backing the bandit suppression holds."""
    with pytest.raises(AssertionError, match="non-https"):
        _template_fetch.fetch("file:///etc/hosts", what="x", timeout=1)
