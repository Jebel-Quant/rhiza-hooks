#!/usr/bin/env python3
"""Shared dotted-numeric version parsing and comparison.

Go expresses toolchain pins and minimum versions as plain dotted numbers (``1.22``,
``1.22.3``), occasionally with a pre-release suffix (``1.21rc1``) or a name instead of a
number (``default``). To compare two, take the leading numeric components, zero-pad the
shorter side, and compare the resulting tuples, so ``1.22`` and ``1.22.0`` are the same
version, and ``1.9`` is below ``1.10``. Between equal numbers the pre-release decides, so
``1.23rc1`` is below ``1.23rc2``, and both are below ``1.23.0``.
"""

from __future__ import annotations

import re

# Anchored at the start: a leading dotted-numeric run is the version, and any
# trailing suffix (``rc1``, ``-beta``) is ignored. Strings that do not start
# with a digit (``stable``, ``nightly-2024-01-01``, ``default``) yield no match.
_LEADING_NUMERIC = re.compile(r"\d+(?:\.\d+)*")

# Go writes a pre-release as ``1.23rc1``; semver, which setup-go also reads, as ``1.23.0-rc.1``.
_PRERELEASE = re.compile(r"\d+(?:\.\d+)*-?(alpha|beta|rc)\.?(\d+)")

# Sorts after every pre-release, since "release" follows "alpha", "beta" and "rc".
_RELEASE = ("release", 0)


def parse_version(text: str) -> tuple[int, ...] | None:
    """Parse the leading dotted-numeric components of a version string.

    Args:
        text: Raw version text, e.g. ``"1.75.0"``, ``"1.21rc1"`` or ``"stable"``.

    Returns:
        Tuple of integer components, or None when *text* does not begin with a
        dotted-numeric version.

    >>> parse_version("1.75.0")
    (1, 75, 0)
    >>> parse_version("1.21rc1")
    (1, 21)
    >>> parse_version("stable") is None
    True
    """
    match = _LEADING_NUMERIC.match(text.strip())
    if match is None:
        return None
    return tuple(int(part) for part in match.group(0).split("."))


def parse_stage(text: str) -> tuple[str, int]:
    """Parse how far a version is towards its release, as a tuple that sorts in that order.

    Args:
        text: Raw version text, e.g. ``"1.23rc1"`` or ``"1.23.0"``.

    Returns:
        The kind of pre-release and its number, or ``("release", 0)`` for anything that
        is not a pre-release.

    >>> parse_stage("1.23rc1"), parse_stage("1.23.0-rc.1")
    (('rc', 1), ('rc', 1))
    >>> parse_stage("1.23beta1") < parse_stage("1.23rc1") < parse_stage("1.23.0")
    True
    """
    match = _PRERELEASE.match(text.strip())
    return _RELEASE if match is None else (match.group(1), int(match.group(2)))


def padded(version: tuple[int, ...], length: int) -> tuple[int, ...]:
    """Zero-extend *version* to exactly *length* components."""
    return version + (0,) * (length - len(version))


def version_at_least(version: tuple[int, ...], minimum: tuple[int, ...]) -> bool:
    """Check whether *version* is greater than or equal to *minimum*.

    Args:
        version: Parsed version components.
        minimum: Parsed components of the lower bound.

    Returns:
        True if *version* is at least *minimum*, comparing component-wise after
        zero-padding the shorter tuple.

    >>> version_at_least((1, 22), (1, 22, 0))
    True
    >>> version_at_least((1, 9), (1, 10))
    False
    """
    length = max(len(version), len(minimum))
    return padded(version, length) >= padded(minimum, length)


def same_version(left: str, right: str) -> bool:
    """Check whether two raw version strings denote the same version.

    Falls back to an exact string comparison when either side is not
    dotted-numeric, so named channels such as ``stable`` still compare sensibly.

    Args:
        left: First raw version string.
        right: Second raw version string.

    Returns:
        True if both denote the same version.

    >>> same_version("1.22", "1.22.0")
    True
    >>> same_version("stable", "stable")
    True
    >>> same_version("1.23rc1", "1.23.0")
    False
    """
    left_parsed = parse_version(left)
    right_parsed = parse_version(right)
    if left_parsed is None or right_parsed is None:
        return left == right
    length = max(len(left_parsed), len(right_parsed))
    same_number = padded(left_parsed, length) == padded(right_parsed, length)
    return same_number and parse_stage(left) == parse_stage(right)


def normalize(value: str) -> str:
    """Strip surrounding whitespace and the ``go`` version prefix (``go1.22`` -> ``1.22``)."""
    return value.strip().removeprefix("go")


def _is_below(source_value: str | None, minimum_value: str | None) -> bool:
    """Whether *source_value* names a version strictly below *minimum_value*.

    False whenever there is nothing to compare: either side absent (the project
    does not declare it) or not dotted-numeric (``toolchain default``).

    A two-part minimum such as ``1.23`` is the language version, which Go orders before
    the pre-releases of 1.23, so ``1.23rc1`` satisfies it but not ``1.23.0``.

    Args:
        source_value: Raw version text being checked, or None if undeclared.
        minimum_value: Raw version text of the lower bound, or None if undeclared.

    Returns:
        True only when both sides carry a version number and *source_value* is
        the lower of the two.
    """
    if source_value is None or minimum_value is None:
        return False
    source = parse_version(source_value)
    minimum = parse_version(minimum_value)
    if source is None or minimum is None:
        return False
    if not version_at_least(source, minimum):
        return True
    minimum_stage = parse_stage(minimum_value)
    if not version_at_least(minimum, source) or (len(minimum) <= 2 and minimum_stage == _RELEASE):
        return False
    return parse_stage(source_value) < minimum_stage


def check_at_least(
    source_label: str,
    source_value: str | None,
    minimum_label: str,
    minimum_value: str | None,
) -> list[str]:
    """Report an error when *source_value* names a version below *minimum_value*.

    Accepts None on either side so callers need no presence guard of their own —
    an undeclared version simply yields no error.
    """
    if not _is_below(source_value, minimum_value):
        return []
    return [f"Go version mismatch: {source_label} is {source_value}, which is below {minimum_label} {minimum_value}"]
