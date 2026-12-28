#!/usr/bin/env python3
"""Check that Python version is consistent across project files."""

from __future__ import annotations

import argparse
import operator
import re
import sys
from collections.abc import Callable
from pathlib import Path

from rhiza_hooks._repo import find_repo_root
from rhiza_hooks._toml import load_toml

# Version comparison is a table lookup keyed by the specifier operator. A bare
# specifier ("") is treated as equality, matching `_parse_specifier`, which
# normalizes a missing operator to "==". `~=` (compatible release) means "same
# major, at least this minor", i.e. `>=` plus an equal major component.
_COMPARATORS: dict[str, Callable[[tuple[int, int], tuple[int, int]], bool]] = {
    ">=": operator.ge,
    ">": operator.gt,
    "<=": operator.le,
    "<": operator.lt,
    "==": operator.eq,
    "": operator.eq,
    "!=": operator.ne,
    "~=": lambda v, cv: v >= cv and v[0] == cv[0],
}


def get_python_version_file(repo_root: Path) -> str | None:
    """Read Python version from .python-version file.

    Args:
        repo_root: Root directory of the repository

    The first ``major.minor`` anywhere in the file is used, so interpreter-prefixed
    forms that uv and pyenv accept are checked too. Content naming no version at
    all — or that cannot be read as UTF-8 — is treated as unspecified, like a missing file.

    Args:
        repo_root: Root directory of the repository

    Returns:
        ``major.minor`` string, or None if the file is missing or names no version

    >>> import tempfile
    >>> with tempfile.TemporaryDirectory() as d:
    ...     _ = (Path(d) / ".python-version").write_text("pypy3.10")
    ...     get_python_version_file(Path(d))
    '3.10'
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
    match = re.search(r"\d+\.\d+", content)
    return match.group(0) if match else None


def parse_version(version_str: str) -> tuple[int, int]:
    """Parse a version string into a tuple of (major, minor).

    This is deliberately not :func:`rhiza_hooks._version.parse_version`, which the
    Rust and Go hooks share. That one is lenient: it accepts any number of
    components, reads the leading digits of ``"1.21rc1"``, and returns None for
    text with no version in it. This one has a narrower contract: the comparators
    in ``_COMPARATORS`` are typed on ``tuple[int, int]`` and compare exactly
    ``major.minor``, the granularity ``requires-python`` is checked at, so it
    returns a pair and raises on anything else rather than returning a sentinel
    that every comparison would need to handle.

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
    ``major.minor[.patch]`` is extracted from each clause, so ``">=3.11,<3.14"``
    yields ``[(">=", "3.11"), ("<", "3.14")]``. A clause with no operator defaults to
    ``"=="``. Clauses that contain no recognizable ``major.minor`` version are
    skipped.

    Note: wildcard and pre-release parts (e.g. the ``.*`` in ``!=3.10.*``) are
    ignored.

    Args:
        requires_python: The raw ``requires-python`` string from pyproject.toml.

    Returns:
        List of (operator, version) clauses (empty if none are parseable).
    """
    clauses: list[tuple[str, str]] = []
    for part in requires_python.split(","):
        match = re.match(r"\s*([><=!~]+)?\s*(\d+\.\d+(?:\.\d+)?)", part)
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


def _satisfies_patch_clause(pinned: tuple[int, int], operator: str, base: tuple[int, int], patch: int) -> bool:
    """Whether some patch release of *pinned* satisfies ``<operator><base>.<patch>``.

    A ``major.minor`` pin stands for any of its patch releases, so within the same
    minor version only ``<X.Y.0`` rules out all of them. For any other minor version
    the patch number is irrelevant, except that ``~=X.Y.Z`` never leaves ``X.Y``.
    """
    if pinned == base:
        return operator != "<" or patch > 0
    return operator != "~=" and _COMPARATORS[operator](pinned, base)


def version_satisfies_constraint(version: str, operator: str, constraint_version: str) -> bool:
    """Check if a version satisfies a constraint.

    Args:
        version: The version to check (e.g., "3.12")
        operator: The comparison operator (e.g., ">=", "==")
        constraint_version: The version in the constraint (e.g., "3.11" or "3.11.4")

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

    A constraint naming a patch release is satisfied when any patch release of
    *version* satisfies it:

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
    comparator = _COMPARATORS.get(operator)
    if comparator is None:
        # Unknown operator: be permissive.
        return True
    major, minor, *patch = constraint_version.split(".")
    pinned, base = parse_version(version), parse_version(f"{major}.{minor}")
    if patch:
        return _satisfies_patch_clause(pinned, operator, base, int(patch[0]))
    return comparator(pinned, base)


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

    # Every clause of a (possibly compound) specifier must be satisfied.
    unsatisfied = any(
        not version_satisfies_constraint(python_version, operator, constraint_version)
        for operator, constraint_version in requires_python
    )
    if not unsatisfied:
        return []

    return [
        f"Python version mismatch: .python-version has {python_version}, "
        f"but pyproject.toml requires-python is {_format_specifier(requires_python)}"
    ]


def main(argv: list[str] | None = None) -> int:
    """Main entry point for the hook."""
    parser = argparse.ArgumentParser(description="Check Python version consistency")
    parser.add_argument(
        "filenames",
        nargs="*",
        help="Filenames (ignored, checks repo root)",
    )
    parser.parse_args(argv)  # validate/consume pre-commit's filename args; result unused

    repo_root = find_repo_root()
    errors = check_version_consistency(repo_root)

    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
