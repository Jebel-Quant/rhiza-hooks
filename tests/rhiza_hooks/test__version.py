"""Tests for the shared ``rhiza_hooks._version`` parsing and comparison helpers.

Combines unit tests and property-based (Hypothesis) invariants for the
dotted-numeric version handling used by the Go hook.
"""

from __future__ import annotations

from itertools import pairwise

import pytest
from hypothesis import given
from hypothesis import strategies as st

from rhiza_hooks._version import (
    check_at_least,
    normalize,
    padded,
    parse_stage,
    parse_version,
    same_version,
    version_at_least,
)

# ---------------------------------------------------------------------------
# Unit tests: parse_version
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1", (1,)),
        ("1.75", (1, 75)),
        ("1.75.0", (1, 75, 0)),
        ("1.22.3", (1, 22, 3)),
        ("  1.22.3\n", (1, 22, 3)),
        ("1.21rc1", (1, 21)),
        ("1.21-beta.2", (1, 21)),
        ("0.0.0", (0, 0, 0)),
    ],
)
def test_parse_version_extracts_components(text: str, expected: tuple[int, ...]) -> None:
    """The leading dotted-numeric run becomes an integer tuple; suffixes are dropped."""
    assert parse_version(text) == expected


@pytest.mark.parametrize(
    "text",
    ["", "   ", "stable", "beta", "nightly", "nightly-2024-01-01", "default", "local", "go1.22", "v1.2.3"],
)
def test_parse_version_rejects_non_numeric(text: str) -> None:
    """Anything that does not start with a digit has no version to extract."""
    assert parse_version(text) is None


def test_parse_version_ignores_trailing_dot() -> None:
    """A trailing dot is not part of the numeric run (pins the regex's grouping)."""
    assert parse_version("1.22.") == (1, 22)


# ---------------------------------------------------------------------------
# Unit tests: parse_stage
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1.23rc1", ("rc", 1)),
        (" 1.23rc12\n", ("rc", 12)),
        ("1.18beta2", ("beta", 2)),
        ("1.23.0-rc.1", ("rc", 1)),
        ("1.23", ("release", 0)),
        ("1.23.4-custom", ("release", 0)),
        ("default", ("release", 0)),
    ],
)
def test_parse_stage(text: str, expected: tuple[str, int]) -> None:
    """A pre-release gives its kind and number; any other suffix is not a pre-release."""
    assert parse_stage(text) == expected


def test_stages_sort_up_to_the_release() -> None:
    """Pre-releases sort by kind, then by number as a number, and the release comes last."""
    versions = ["1.23beta1", "1.23beta2", "1.23rc1", "1.23rc2", "1.23rc10", "1.23.0"]
    assert all(parse_stage(lower) < parse_stage(higher) for lower, higher in pairwise(versions))


# ---------------------------------------------------------------------------
# Unit tests: padded
# ---------------------------------------------------------------------------
def test_padded_extends_with_zeros() -> None:
    """Padding appends exactly the missing number of zero components."""
    assert padded((1, 22), 4) == (1, 22, 0, 0)


def test_padded_is_identity_at_full_length() -> None:
    """Padding to the tuple's own length leaves it untouched."""
    assert padded((1, 22, 3), 3) == (1, 22, 3)


# ---------------------------------------------------------------------------
# Unit tests: version_at_least
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("version", "minimum", "expected"),
    [
        ((1, 75, 0), (1, 75), True),
        ((1, 75), (1, 75, 0), True),
        ((1, 75), (1, 75, 1), False),
        ((1, 76), (1, 75), True),
        ((1, 74), (1, 75), False),
        ((1, 10), (1, 9), True),
        ((1, 9), (1, 10), False),
        ((2, 0), (1, 99), True),
    ],
)
def test_version_at_least(version: tuple[int, ...], minimum: tuple[int, ...], expected: bool) -> None:
    """Comparison is component-wise after zero-padding the shorter tuple."""
    assert version_at_least(version, minimum) is expected


# ---------------------------------------------------------------------------
# Unit tests: same_version
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("left", "right", "expected"),
    [
        ("1.22", "1.22.0", True),
        ("1.22.0", "1.22", True),
        ("1.22.0.0", "1.22", True),
        ("1.22", "1.22.1", False),
        ("1.9", "1.10", False),
        ("1.23rc1", "1.23rc1", True),
        ("1.23rc1", "1.23.0-rc.1", True),
        ("1.23rc1", "1.23rc2", False),
        ("1.23rc1", "1.23.0", False),
        ("stable", "stable", True),
        ("stable", "beta", False),
        ("1.75", "stable", False),
        ("stable", "1.75", False),
    ],
)
def test_same_version(left: str, right: str, expected: bool) -> None:
    """Numeric sides compare after padding; a non-numeric side falls back to string equality."""
    assert same_version(left, right) is expected


def test_same_version_non_numeric_ignores_whitespace_difference() -> None:
    """The string fallback is exact: differing whitespace makes two named channels differ."""
    assert same_version("stable", "stable ") is False


# ---------------------------------------------------------------------------
# Property-based tests (Hypothesis)
# ---------------------------------------------------------------------------
_components = st.lists(st.integers(min_value=0, max_value=99), min_size=1, max_size=4)


def _render(parts: list[int]) -> str:
    """Render integer components as a dotted version string."""
    return ".".join(str(part) for part in parts)


@given(_components)
def test_property_parse_version_roundtrip(parts: list[int]) -> None:
    """Rendering components and parsing them back returns the same tuple."""
    assert parse_version(_render(parts)) == tuple(parts)


@given(_components)
def test_property_version_at_least_is_reflexive(parts: list[int]) -> None:
    """Every version is at least itself."""
    version = tuple(parts)
    assert version_at_least(version, version) is True


@given(_components, _components)
def test_property_at_least_is_a_total_order(left: list[int], right: list[int]) -> None:
    """For any pair, at least one direction of >= holds; both hold exactly when equal."""
    a, b = tuple(left), tuple(right)
    forward = version_at_least(a, b)
    backward = version_at_least(b, a)
    assert forward or backward
    assert (forward and backward) == same_version(_render(left), _render(right))


@given(_components, st.integers(min_value=0, max_value=3))
def test_property_trailing_zeros_do_not_change_a_version(parts: list[int], extra: int) -> None:
    """Appending zero components leaves the version unchanged."""
    assert same_version(_render(parts), _render([*parts, *([0] * extra)])) is True


# ---------------------------------------------------------------------------
# Unit tests: normalize
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1.22.5", "1.22.5"),
        ("go1.22.5", "1.22.5"),
        ("  go1.22.5\n", "1.22.5"),
        ("default", "default"),
        ("", ""),
        # Only a leading "go" is stripped, and only once.
        ("gogo1.22", "go1.22"),
        ("golang1.22", "lang1.22"),
    ],
)
def test_normalize(raw: str, expected: str) -> None:
    """Normalizing strips surrounding whitespace and one leading ``go`` prefix."""
    assert normalize(raw) == expected


# ---------------------------------------------------------------------------
# Unit tests: check_at_least
# ---------------------------------------------------------------------------
def test_check_at_least_satisfied() -> None:
    """No error when the source is at or above the minimum."""
    assert check_at_least("a", "1.23", "b", "1.22") == []


def test_check_at_least_equal_is_satisfied() -> None:
    """Equality satisfies the bound (pins >= rather than >)."""
    assert check_at_least("a", "1.22", "b", "1.22.0") == []


def test_check_at_least_violated() -> None:
    """An error names both sides and their labels."""
    assert check_at_least("a", "1.21", "b", "1.22") == ["Go version mismatch: a is 1.21, which is below b 1.22"]


@pytest.mark.parametrize(
    ("source", "minimum", "below"),
    [
        ("1.23rc1", "1.23.0", True),
        ("1.23rc1", "1.23rc2", True),
        ("1.23rc2", "1.23rc1", False),
        ("1.23.0", "1.23rc1", False),
        ("1.23.1", "1.23rc1", False),
        ("1.24rc1", "1.23.5", False),
        # The language version: Go orders 1.23 before 1.23rc1.
        ("1.23rc1", "1.23", False),
        ("1.22rc1", "1.23", True),
    ],
)
def test_check_at_least_orders_pre_releases(source: str, minimum: str, below: bool) -> None:
    """A pre-release is below its release and above the language version (#552)."""
    assert bool(check_at_least("a", source, "b", minimum)) is below


def test_check_at_least_unparseable_source_is_ignored() -> None:
    """A non-numeric source (``default``) carries no version to compare."""
    assert check_at_least("a", "default", "b", "1.22") == []


def test_check_at_least_unparseable_minimum_is_ignored() -> None:
    """A non-numeric minimum carries no version to compare."""
    assert check_at_least("a", "1.21", "b", "unknown") == []


# ---------------------------------------------------------------------------
# Properties: check_at_least
# ---------------------------------------------------------------------------
_minor = st.integers(min_value=0, max_value=99)


@given(_minor, _minor)
def test_property_at_or_above_minimum_never_errors(first: int, second: int) -> None:
    """A source at or above the minimum is always silent."""
    source, minimum = max(first, second), min(first, second)
    assert check_at_least("src", f"1.{source}", "min", f"1.{minimum}") == []


@given(_minor, _minor)
def test_property_below_minimum_always_errors(first: int, second: int) -> None:
    """A source strictly below the minimum always yields exactly one error."""
    source, minimum = min(first, second), max(first, second)
    if source == minimum:
        return
    errors = check_at_least("src", f"1.{source}", "min", f"1.{minimum}")
    assert errors == [f"Go version mismatch: src is 1.{source}, which is below min 1.{minimum}"]
