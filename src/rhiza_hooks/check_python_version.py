#!/usr/bin/env python3
"""Check that Python version is consistent across project files."""

from __future__ import annotations

import operator
import re
import sys
from collections.abc import Callable
from pathlib import Path

from rhiza_hooks._cli import parse_ignored_filenames, report_errors
from rhiza_hooks._repo import find_repo_root
from rhiza_hooks._toml import load_toml
from rhiza_hooks._version import padded

# Version comparison is a table lookup keyed by the specifier operator, applied to
# releases zero-padded to one length. A bare specifier ("") is treated as equality,
# matching `_parse_specifier`, which normalizes a missing operator to "==". `~=`
# (compatible release) is `>=` plus a shared prefix, which `_matches` checks.
_COMPARATORS: dict[str, Callable[[tuple[int, ...], tuple[int, ...]], bool]] = {
    ">=": operator.ge,
    ">": operator.gt,
    "<=": operator.le,
    "<": operator.lt,
    "==": operator.eq,
    "": operator.eq,
    "!=": operator.ne,
    "~=": operator.ge,
}

# Lines of .python-version naming no Python version: comments, and pyenv distributions
# whose name carries their own version, e.g. ``miniconda3-4.7.12`` or ``graalpy-24.1.0``.
_NO_PYTHON_VERSION = ("#", "miniconda", "anaconda", "miniforge", "mambaforge", "graalpy", "micropython")


def get_python_version_file(repo_root: Path) -> str | None:
    """Read Python version from .python-version file.

    The first ``major.minor[.patch]`` outside a comment line is used, so interpreter-prefixed
    forms that uv and pyenv accept are checked too. A conda, GraalPy or MicroPython pin is
    skipped, because the version in its name is the distribution's own. Content naming no version at
    all — or that cannot be read as UTF-8 — is treated as unspecified, like a missing file.

    Args:
        repo_root: Root directory of the repository

    Returns:
        ``major.minor[.patch]`` string, or None if the file is missing or names no version

    >>> import tempfile
    >>> with tempfile.TemporaryDirectory() as d:
    ...     _ = (Path(d) / ".python-version").write_text("pypy3.10")
    ...     get_python_version_file(Path(d))
    '3.10'
    >>> with tempfile.TemporaryDirectory() as d:
    ...     _ = (Path(d) / ".python-version").write_text("3.11.2")
    ...     get_python_version_file(Path(d))
    '3.11.2'
    >>> with tempfile.TemporaryDirectory() as d:
    ...     _ = (Path(d) / ".python-version").write_text("system")
    ...     get_python_version_file(Path(d)) is None
    True
    """
    version_file = repo_root / ".python-version"
    if not version_file.exists():
        return None

    try:
        content = version_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    pins = "\n".join(line for line in content.splitlines() if not line.lstrip().startswith(_NO_PYTHON_VERSION))
    match = re.search(r"\d+\.\d+(?:\.\d+)?", pins)
    return match.group(0) if match else None


def parse_version(version_str: str) -> tuple[int, int]:
    """Parse a version string into a tuple of (major, minor).

    This is deliberately not :func:`rhiza_hooks._version.parse_version`, which the
    Rust and Go hooks share. That one is lenient: it accepts any number of
    components, reads the leading digits of ``"1.21rc1"``, and returns None for
    text with no version in it. This one has a narrower contract: it reads the
    ``major.minor`` every pin must name, so it returns a pair and raises on anything
    else rather than returning a sentinel that every comparison would need to handle.
    A patch number is handled separately, by :func:`_candidate_releases`.

    Args:
        version_str: Version string like "3.11" or "3.12"

    Returns:
        Tuple of (major, minor) integers

    >>> parse_version("3.11")
    (3, 11)
    >>> parse_version("3.12")
    (3, 12)
    """
    normalized = version_str.strip()
    if re.fullmatch(r"\d+\.\d+", normalized) is None:
        msg = f"Invalid version string: {version_str!r}. Expected 'major.minor'."
        raise ValueError(msg)

    parts = normalized.split(".")
    return (int(parts[0]), int(parts[1]))


def _parse_specifier(requires_python: str) -> list[tuple[str, str]]:
    """Parse a (possibly compound) requires-python specifier into clauses.

    The specifier is split on commas and the leading ``operator`` +
    dotted version, with any ``.*`` wildcard, is extracted from each clause, so ``">=3.11,<3.14"``
    yields ``[(">=", "3.11"), ("<", "3.14")]``. A clause with no operator defaults to
    ``"=="``. Clauses that contain no recognizable version are skipped.

    Note: pre-release parts (e.g. the ``rc1`` in ``>=3.14rc1``) are ignored.

    >>> _parse_specifier(">=3.10,!=3.11.*,<4")
    [('>=', '3.10'), ('!=', '3.11.*'), ('<', '4')]

    Args:
        requires_python: The raw ``requires-python`` string from pyproject.toml.

    Returns:
        List of (operator, version) clauses (empty if none are parseable).
    """
    clauses: list[tuple[str, str]] = []
    for part in requires_python.split(","):
        match = re.match(r"\s*([><=!~]+)?\s*(\d+(?:\.\d+)*(?:\.\*)?)", part)
        if match is None:
            continue
        operator = match.group(1) or "=="  # Default to exact match if no operator
        clauses.append((operator, match.group(2)))
    return clauses


def get_pyproject_requires_python(repo_root: Path) -> list[tuple[str, str]] | None:
    """Read requires-python constraint(s) from pyproject.toml.

    Args:
        repo_root: Root directory of the repository

    Returns:
        List of (operator, version) clauses, or None if not specified or
        unparseable. A compound specifier yields one entry per comma-separated
        clause, e.g. ">=3.11,<3.14" -> [(">=", "3.11"), ("<", "3.14")].
    """
    # A missing, malformed, unreadable or non-UTF-8 pyproject.toml is treated as
    # "unspecified" rather than crashing the hook; see :mod:`rhiza_hooks._toml`.
    data = load_toml(repo_root / "pyproject.toml")
    if data is None:
        return None

    # Likewise a value of the wrong type, e.g. an unquoted ``requires-python = 3.11``.
    project = data.get("project")
    requires_python = project.get("requires-python") if isinstance(project, dict) else None
    if not isinstance(requires_python, str):
        return None

    clauses = _parse_specifier(requires_python)
    # No clause parsed (e.g. "invalid-version"): treat as unspecified.
    return clauses or None


def _matches(release: tuple[int, ...], operator: str, constraint: str) -> bool:
    """Whether one concrete *release* satisfies a single clause, as PEP 440 defines it.

    >>> _matches((3, 11, 1), ">", "3.11"), _matches((3, 11, 0), ">", "3.11")
    (True, False)
    >>> _matches((3, 11, 1), "!=", "3.11"), _matches((3, 11, 1), "!=", "3.11.*")
    (True, False)
    """
    comparator = _COMPARATORS.get(operator)
    if comparator is None:
        # Unknown operator: be permissive.
        return True
    numbers = tuple(int(part) for part in constraint.removesuffix(".*").split("."))
    length = max(len(release), len(numbers))
    release = padded(release, length)
    if constraint.endswith(".*"):
        # A wildcard compares only the parts it names; PEP 440 allows it on == and !=.
        return comparator(release[: len(numbers)], numbers)
    if operator == "~=" and release[: len(numbers) - 1] != numbers[:-1]:
        return False
    return comparator(release, padded(numbers, length))


def _candidate_releases(version: str, clauses: list[tuple[str, str]]) -> list[tuple[int, ...]]:
    """List the releases to try for the pin *version*.

    A pin with a patch number is that one release. A ``major.minor`` pin stands for any
    of its patch releases, but a clause's verdict can only change at the patch it names
    or the one after, so trying those and ``.0`` is as good as trying them all.

    >>> _candidate_releases("3.11.2", [(">=", "3.11.4")])
    [(3, 11, 2)]
    >>> _candidate_releases("3.11", [(">=", "3.11.4")])
    [(3, 11, 0), (3, 11, 1), (3, 11, 4), (3, 11, 5)]
    """
    major, minor, *patch = version.split(".")
    base = parse_version(f"{major}.{minor}")
    if patch:
        return [(*base, int(patch[0]))]
    named = {0}
    for _, constraint in clauses:
        named.update(int(part) for part in constraint.removesuffix(".*").split(".")[2:3])
    return [(*base, number) for number in sorted(named | {number + 1 for number in named})]


def _satisfies_all(version: str, clauses: list[tuple[str, str]]) -> bool:
    """Whether a single release covered by the pin *version* satisfies every clause.

    Each clause here admits some 3.11 release, but none satisfies both:

    >>> _satisfies_all("3.11", [(">", "3.11.4"), ("<", "3.11.4")])
    False
    """
    return any(
        all(_matches(release, operator, constraint) for operator, constraint in clauses)
        for release in _candidate_releases(version, clauses)
    )


def version_satisfies_constraint(version: str, operator: str, constraint_version: str) -> bool:
    """Check if a version satisfies a constraint.

    Args:
        version: The version to check (e.g., "3.12" or "3.12.4")
        operator: The comparison operator (e.g., ">=", "==")
        constraint_version: The version in the constraint (e.g., "3.11", "3.11.4" or "3.11.*")

    Returns:
        True if version satisfies the constraint

    >>> version_satisfies_constraint("3.12", ">=", "3.11")
    True
    >>> version_satisfies_constraint("3.10", ">=", "3.11")
    False

    ``~=`` additionally pins the major component:

    >>> version_satisfies_constraint("3.12", "~=", "3.11")
    True
    >>> version_satisfies_constraint("4.0", "~=", "3.11")
    False

    A *version* without a patch number passes when any of its patch releases does;
    one with a patch number is compared exactly:

    >>> version_satisfies_constraint("3.11", ">=", "3.11.4")
    True
    >>> version_satisfies_constraint("3.11.2", ">=", "3.11.4")
    False
    >>> version_satisfies_constraint("3.11", "!=", "3.11.3")
    True
    >>> version_satisfies_constraint("3.12", "~=", "3.11.4")
    False

    An operator this hook does not model is treated permissively rather than as a
    violation — the hook reports disagreements it is sure about, not everything it
    cannot parse:

    >>> version_satisfies_constraint("3.10", "<>", "3.11")
    True
    """
    return _satisfies_all(version, [(operator, constraint_version)])


def _format_specifier(clauses: list[tuple[str, str]]) -> str:
    """Render specifier clauses back into a compact string (e.g. ``>=3.11,<3.14``)."""
    return ",".join(f"{operator}{version}" for operator, version in clauses)


def check_version_consistency(repo_root: Path) -> list[str]:
    """Check Python version consistency across project files.

    Args:
        repo_root: Root directory of the repository

    Returns:
        List of error messages (empty if consistent)
    """
    python_version = get_python_version_file(repo_root)
    requires_python = get_pyproject_requires_python(repo_root)

    if python_version is None or requires_python is None:
        # One or both files don't specify a version, that's okay
        return []

    if _satisfies_all(python_version, requires_python):
        return []

    return [
        f"Python version mismatch: .python-version has {python_version}, "
        f"but pyproject.toml requires-python is {_format_specifier(requires_python)}"
    ]


def main(argv: list[str] | None = None) -> int:
    """Main entry point for the hook."""
    parse_ignored_filenames("Check Python version consistency", argv)
    return report_errors(check_version_consistency(find_repo_root()))


if __name__ == "__main__":
    sys.exit(main())
