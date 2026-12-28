#!/usr/bin/env python3
"""Shared command-line plumbing for rhiza hooks.

Every hook that collects a list of errors hands it to :func:`report_errors`, so they
all print the same format and fail the same way.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterable


def report_errors(errors: Iterable[str]) -> int:
    """Print each error to stderr as ``ERROR: <message>`` and return the exit code.

    Args:
        errors: The messages to report.

    Returns:
        1 if there was anything to report, else 0.

    >>> report_errors([])
    0
    >>> import contextlib
    >>> with contextlib.redirect_stderr(sys.stdout):
    ...     report_errors(["first", "second"])
    ERROR: first
    ERROR: second
    1
    """
    failed = False
    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)
        failed = True
    return 1 if failed else 0


def parse_ignored_filenames(description: str, argv: list[str] | None) -> None:
    """Parse the command line of a hook that has no options and checks the whole repo.

    pre-commit passes the changed filenames, which such a hook accepts and ignores. An
    unknown option still exits with a usage error, and ``--help`` still prints help.

    Args:
        description: The hook's one-line ``--help`` description.
        argv: Arguments to parse, or None for ``sys.argv[1:]``.
    """
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(
        "filenames",
        nargs="*",
        help="Filenames (ignored, checks repo root)",
    )
    parser.parse_args(argv)
