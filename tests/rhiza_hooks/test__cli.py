"""Tests for the ``rhiza_hooks._cli`` module."""

from __future__ import annotations

import pytest

from rhiza_hooks._cli import parse_ignored_filenames, report_errors


def test_report_errors_prints_each_error_and_fails(capsys: pytest.CaptureFixture[str]) -> None:
    """Each error gets its own ERROR: line on stderr, and stdout stays clean."""
    assert report_errors(["first", "second"]) == 1
    captured = capsys.readouterr()
    assert captured.err == "ERROR: first\nERROR: second\n"
    assert captured.out == ""


def test_report_errors_is_silent_without_errors(capsys: pytest.CaptureFixture[str]) -> None:
    """Nothing to report means exit code 0 and no output."""
    assert report_errors([]) == 0
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("", "")


def test_report_errors_accepts_a_generator() -> None:
    """The exit code does not depend on the errors having a length."""
    assert report_errors(error for error in ["only"]) == 1
    assert report_errors(error for error in ()) == 0


def test_parse_ignored_filenames_accepts_filenames() -> None:
    """The filenames pre-commit passes are accepted, and nothing is handed back to check."""
    assert parse_ignored_filenames("Check something", ["a.py", "b.py"]) is None


def test_parse_ignored_filenames_rejects_unknown_options() -> None:
    """An option the hook does not have is a usage error, not silently ignored."""
    with pytest.raises(SystemExit) as exc_info:
        parse_ignored_filenames("Check something", ["--nope"])
    assert exc_info.value.code == 2
