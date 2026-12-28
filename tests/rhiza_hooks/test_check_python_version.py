"""Tests for the check_python_version hook.

Combines unit tests, subprocess-level integration tests and property-based
(Hypothesis) invariants for the ``rhiza_hooks.check_python_version`` module.

The end-to-end run through ``pre-commit try-repo`` used to live here, hard-coded
to this one hook. It now covers the whole manifest from
``tests/meta/test_pre_commit_manifest.py`` (issue #295).
"""

from __future__ import annotations

import subprocess  # nosec B404
import sys
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from packaging.specifiers import SpecifierSet

from rhiza_hooks.check_python_version import (
    _parse_specifier,
    _satisfies_all,
    check_version_consistency,
    find_repo_root,
    get_pyproject_requires_python,
    get_python_version_file,
    main,
    parse_version,
    version_satisfies_constraint,
)

if TYPE_CHECKING:
    from collections.abc import Callable


# ---------------------------------------------------------------------------
# Unit tests: parse_version
# ---------------------------------------------------------------------------
def test_parse_simple_version() -> None:
    """Parse a simple major.minor version."""
    assert parse_version("3.11") == (3, 11)


def test_parse_version_3_12() -> None:
    """Parse version 3.12."""
    assert parse_version("3.12") == (3, 12)


def test_parse_version_with_patch() -> None:
    """Parse version with patch number (only major.minor used)."""
    # Note: our parse_version only handles major.minor
    assert parse_version("3.11") == (3, 11)


@pytest.mark.parametrize("bad", ["", "3", "3.x", "3.11.5", "abc", "3,11"])
def test_parse_version_rejects_invalid(bad: str) -> None:
    """Reject anything that is not exactly 'major.minor'."""
    with pytest.raises(ValueError, match="Invalid version string"):
        parse_version(bad)


# ---------------------------------------------------------------------------
# Unit tests: version_satisfies_constraint
# ---------------------------------------------------------------------------
def test_gte_satisfied() -> None:
    """Version 3.12 satisfies >=3.11."""
    assert version_satisfies_constraint("3.12", ">=", "3.11") is True


def test_gte_exact_match() -> None:
    """Version 3.11 satisfies >=3.11."""
    assert version_satisfies_constraint("3.11", ">=", "3.11") is True


def test_gte_not_satisfied() -> None:
    """Version 3.10 does not satisfy >=3.11."""
    assert version_satisfies_constraint("3.10", ">=", "3.11") is False


def test_gt_satisfied() -> None:
    """Version 3.12 satisfies >3.11."""
    assert version_satisfies_constraint("3.12", ">", "3.11") is True


def test_gt_equal_minor() -> None:
    """A 3.11 pin satisfies >3.11, because 3.11.1 does; 3.11.0 itself does not (#485)."""
    assert version_satisfies_constraint("3.11", ">", "3.11") is True
    assert version_satisfies_constraint("3.11.0", ">", "3.11") is False


def test_lte_satisfied() -> None:
    """Version 3.11 satisfies <=3.12."""
    assert version_satisfies_constraint("3.11", "<=", "3.12") is True


def test_lt_satisfied() -> None:
    """Version 3.11 satisfies <3.12."""
    assert version_satisfies_constraint("3.11", "<", "3.12") is True


def test_eq_satisfied() -> None:
    """Version 3.11 satisfies ==3.11."""
    assert version_satisfies_constraint("3.11", "==", "3.11") is True


def test_eq_not_satisfied() -> None:
    """Version 3.12 does not satisfy ==3.11."""
    assert version_satisfies_constraint("3.12", "==", "3.11") is False


def test_ne_satisfied() -> None:
    """Version 3.12 satisfies !=3.11."""
    assert version_satisfies_constraint("3.12", "!=", "3.11") is True


def test_ne_equal_minor() -> None:
    """!=3.11 excludes only 3.11.0; !=3.11.* excludes every 3.11 release (#485)."""
    assert version_satisfies_constraint("3.11", "!=", "3.11") is True
    assert version_satisfies_constraint("3.11.0", "!=", "3.11") is False
    assert version_satisfies_constraint("3.11", "!=", "3.11.*") is False


def test_compatible_release_satisfied() -> None:
    """Version 3.12 satisfies ~=3.11 (same major)."""
    assert version_satisfies_constraint("3.12", "~=", "3.11") is True


def test_compatible_release_not_satisfied() -> None:
    """Version 4.0 does not satisfy ~=3.11 (different major)."""
    assert version_satisfies_constraint("4.0", "~=", "3.11") is False


def test_compatible_release_lower_not_satisfied() -> None:
    """Version 3.10 does not satisfy ~=3.11."""
    assert version_satisfies_constraint("3.10", "~=", "3.11") is False


def test_unknown_operator_returns_true() -> None:
    """Unknown operator is permissive and returns True."""
    assert version_satisfies_constraint("3.12", "???", "3.11") is True


def test_lte_exact_match_is_true() -> None:
    """<= is inclusive: 3.11 <= 3.11 holds (distinguishes <= from <)."""
    assert version_satisfies_constraint("3.11", "<=", "3.11") is True


def test_lte_above_is_false() -> None:
    """3.12 does not satisfy <=3.11 (pins the '<=' operator branch)."""
    assert version_satisfies_constraint("3.12", "<=", "3.11") is False


def test_lt_exact_match_is_false() -> None:
    """< is exclusive: 3.11 < 3.11 is false (distinguishes < from <=)."""
    assert version_satisfies_constraint("3.11", "<", "3.11") is False


def test_lt_above_is_false() -> None:
    """3.12 does not satisfy <3.11 (pins the '<' operator branch)."""
    assert version_satisfies_constraint("3.12", "<", "3.11") is False


def test_empty_operator_unequal_is_false() -> None:
    """Empty operator means equality: 3.10 does not equal 3.11 (pins the '' branch)."""
    assert version_satisfies_constraint("3.10", "", "3.11") is False


def test_compatible_release_exact_match_is_true() -> None:
    """~= is inclusive of the floor: 3.11 satisfies ~=3.11 (pins '>=' inside ~=)."""
    assert version_satisfies_constraint("3.11", "~=", "3.11") is True


# ---------------------------------------------------------------------------
# Unit tests: get_python_version_file
# ---------------------------------------------------------------------------
def test_reads_version(tmp_path: Path) -> None:
    """Reads version from .python-version file."""
    (tmp_path / ".python-version").write_text("3.12\n")
    assert get_python_version_file(tmp_path) == "3.12"


def test_keeps_the_patch_number(tmp_path: Path) -> None:
    """A full version is read whole, since its patch number can decide the verdict (#485)."""
    (tmp_path / ".python-version").write_text("3.12.1\n")
    assert get_python_version_file(tmp_path) == "3.12.1"


def test_missing_file_returns_none(tmp_path: Path) -> None:
    """Returns None if file doesn't exist."""
    assert get_python_version_file(tmp_path) is None


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("pypy3.10\n", "3.10"),
        ("cpython@3.12\n", "3.12"),
        ("pypy3.10-7.3.12\n", "3.10"),
    ],
)
def test_extracts_version_after_interpreter_prefix(tmp_path: Path, content: str, expected: str) -> None:
    """An interpreter-prefixed version is read from wherever it appears (issue #400)."""
    (tmp_path / ".python-version").write_text(content)
    assert get_python_version_file(tmp_path) == expected


@pytest.mark.parametrize("content", ["system\n", "3\n", "", "# was 3.9\n  # or 3.10\n"])
def test_content_without_a_version_is_unspecified(tmp_path: Path, content: str) -> None:
    """Content naming no major.minor is treated like a missing file (issue #400)."""
    (tmp_path / ".python-version").write_text(content)
    assert get_python_version_file(tmp_path) is None


@pytest.mark.parametrize(
    "pin",
    [
        "miniconda3-4.7.12",
        "miniconda3-3.11-23.5.2-0",
        "anaconda3-2024.02-1",
        "miniforge3-24.3.0-0",
        "mambaforge-23.1.0-1",
        "graalpy-24.1.0",
        "micropython-1.20.0",
    ],
)
def test_distribution_version_is_not_a_python_version(tmp_path: Path, pin: str) -> None:
    """These pins carry the distribution's own version, so they are skipped (#523, #525)."""
    (tmp_path / ".python-version").write_text(f"{pin}\n")
    (tmp_path / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.12,<4"\n')
    assert get_python_version_file(tmp_path) is None
    assert check_version_consistency(tmp_path) == []


@pytest.mark.parametrize("pin", ["3.10", "pypy3.10", "pypy3.10-7.3.15", "cpython-3.10.4"])
def test_interpreter_prefixed_pins_are_still_checked(tmp_path: Path, pin: str) -> None:
    """PyPy and CPython pins do name a Python version (#523)."""
    (tmp_path / ".python-version").write_text(f"{pin}\n")
    (tmp_path / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.12,<4"\n')
    assert len(check_version_consistency(tmp_path)) == 1


def test_version_in_a_comment_line_is_ignored(tmp_path: Path) -> None:
    """The pin below a comment is checked, not a version the comment mentions (#499)."""
    (tmp_path / ".python-version").write_text("# was 3.9\n3.12\n")
    (tmp_path / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.11"\n')
    assert get_python_version_file(tmp_path) == "3.12"
    assert check_version_consistency(tmp_path) == []


def test_directory_as_version_file_is_unspecified(tmp_path: Path) -> None:
    """A directory named .python-version counts as unspecified, as in the Go and Rust hooks."""
    (tmp_path / ".python-version").mkdir()
    assert get_python_version_file(tmp_path) is None


def test_non_utf8_version_file_is_unspecified(tmp_path: Path) -> None:
    """A .python-version that is not UTF-8 is unspecified rather than a crash."""
    (tmp_path / ".python-version").write_bytes(b"\xff\xfe3.12")
    assert get_python_version_file(tmp_path) is None


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("pypy3.10\n", []),
        ("system\n", []),
        (
            "pypy3.9\n",
            ["Python version mismatch: .python-version has 3.9, but pyproject.toml requires-python is >=3.10"],
        ),
    ],
)
def test_non_numeric_version_file_never_raises(tmp_path: Path, content: str, expected: list[str]) -> None:
    """End to end: pypy3.10 is checked, system is skipped, neither raises (issue #400)."""
    (tmp_path / ".python-version").write_text(content)
    (tmp_path / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.10"\n')
    assert check_version_consistency(tmp_path) == expected


# ---------------------------------------------------------------------------
# Unit tests: get_pyproject_requires_python
# ---------------------------------------------------------------------------
def test_parses_gte_constraint(tmp_path: Path) -> None:
    """Parses >=3.11 constraint into a single clause."""
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nrequires-python = ">=3.11"\n')
    assert get_pyproject_requires_python(tmp_path) == [(">=", "3.11")]


def test_parses_eq_constraint(tmp_path: Path) -> None:
    """Parses ==3.12 constraint into a single clause."""
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nrequires-python = "==3.12"\n')
    assert get_pyproject_requires_python(tmp_path) == [("==", "3.12")]


def test_parses_compatible_release(tmp_path: Path) -> None:
    """Parses ~=3.11 constraint into a single clause."""
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nrequires-python = "~=3.11"\n')
    assert get_pyproject_requires_python(tmp_path) == [("~=", "3.11")]


def test_bare_version_defaults_to_equality_operator(tmp_path: Path) -> None:
    """A bare version with no operator defaults to '==' (pins the default literal)."""
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nrequires-python = "3.11"\n')
    assert get_pyproject_requires_python(tmp_path) == [("==", "3.11")]


def test_parses_compound_specifier(tmp_path: Path) -> None:
    """A compound specifier yields one clause per comma-separated part, in order."""
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nrequires-python = ">=3.11,<3.14"\n')
    assert get_pyproject_requires_python(tmp_path) == [(">=", "3.11"), ("<", "3.14")]


def test_compound_specifier_skips_unparseable_clause(tmp_path: Path) -> None:
    """An unparseable clause is skipped (not a stop) so a later valid clause is still kept.

    The bad clause is placed *first* so this distinguishes ``continue`` (skip and
    keep scanning) from ``break`` (abandon the rest).
    """
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nrequires-python = "invalid,>=3.11"\n')
    assert get_pyproject_requires_python(tmp_path) == [(">=", "3.11")]


def test_get_pyproject_requires_python_missing_file_returns_none(tmp_path: Path) -> None:
    """Returns None if file doesn't exist."""
    assert get_pyproject_requires_python(tmp_path) is None


def test_missing_requires_python_returns_none(tmp_path: Path) -> None:
    """Returns None if requires-python not specified."""
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nname = "test"\n')
    assert get_pyproject_requires_python(tmp_path) is None


def test_invalid_toml_returns_none(tmp_path: Path) -> None:
    """Returns None if pyproject.toml is invalid."""
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text("this is not valid toml {{{{")
    assert get_pyproject_requires_python(tmp_path) is None


@pytest.mark.parametrize(
    "content",
    ["[project]\nrequires-python = 3.11\n", '[project]\nrequires-python = [">=3.11"]\n', 'project = "x"\n'],
)
def test_wrongly_typed_values_are_unspecified(tmp_path: Path, content: str) -> None:
    """A non-string requires-python or a non-table project counts as unspecified (#469)."""
    (tmp_path / "pyproject.toml").write_text(content, encoding="utf-8")
    assert get_pyproject_requires_python(tmp_path) is None


def test_invalid_version_format_returns_none(tmp_path: Path) -> None:
    """Returns None if requires-python has invalid format."""
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nrequires-python = "invalid-version"\n')
    assert get_pyproject_requires_python(tmp_path) is None


def test_unreadable_file_returns_none(tmp_path: Path) -> None:
    """An OSError opening pyproject.toml (e.g. it is a directory) is treated as unspecified."""
    # A directory at the expected path exists() == True but raises OSError on open().
    (tmp_path / "pyproject.toml").mkdir()
    assert get_pyproject_requires_python(tmp_path) is None


def test_undecodable_file_returns_none(tmp_path: Path) -> None:
    """Invalid UTF-8 in pyproject.toml is treated as unspecified rather than crashing (#396).

    tomllib decodes the stream itself, so the bad bytes surface as
    UnicodeDecodeError rather than TOMLDecodeError.
    """
    (tmp_path / "pyproject.toml").write_bytes(b"\xff\xfe\x00[project]")
    assert get_pyproject_requires_python(tmp_path) is None


def test_unexpected_error_propagates(tmp_path: Path) -> None:
    """Errors other than TOMLDecodeError/OSError/UnicodeDecodeError are not swallowed (issue #174)."""
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nrequires-python = ">=3.11"\n')

    def boom(_f: object) -> None:
        """Raise a RuntimeError to simulate an unexpected tomllib failure."""
        raise RuntimeError("unexpected")

    with (
        patch("rhiza_hooks._toml.tomllib.load", side_effect=boom),
        pytest.raises(RuntimeError, match="unexpected"),
    ):
        get_pyproject_requires_python(tmp_path)


# ---------------------------------------------------------------------------
# Unit tests: check_version_consistency
# ---------------------------------------------------------------------------
def test_gte_constraint_satisfied(tmp_path: Path) -> None:
    """No error when .python-version satisfies >=constraint."""
    (tmp_path / ".python-version").write_text("3.12\n")
    (tmp_path / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.11"\n')

    errors = check_version_consistency(tmp_path)

    assert errors == []


def test_gte_constraint_exact_match(tmp_path: Path) -> None:
    """No error when .python-version equals minimum."""
    (tmp_path / ".python-version").write_text("3.11\n")
    (tmp_path / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.11"\n')

    errors = check_version_consistency(tmp_path)

    assert errors == []


def test_gte_constraint_not_satisfied(tmp_path: Path) -> None:
    """Error when .python-version is below minimum."""
    (tmp_path / ".python-version").write_text("3.10\n")
    (tmp_path / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.11"\n')

    errors = check_version_consistency(tmp_path)

    # Exact match pins both halves of the mismatch message.
    assert errors == ["Python version mismatch: .python-version has 3.10, but pyproject.toml requires-python is >=3.11"]


def test_eq_constraint_not_satisfied(tmp_path: Path) -> None:
    """Error when .python-version doesn't match exact constraint."""
    (tmp_path / ".python-version").write_text("3.12\n")
    (tmp_path / "pyproject.toml").write_text('[project]\nrequires-python = "==3.11"\n')

    errors = check_version_consistency(tmp_path)

    assert len(errors) == 1


def test_compound_specifier_satisfied(tmp_path: Path) -> None:
    """No error when .python-version satisfies every clause of a compound specifier."""
    (tmp_path / ".python-version").write_text("3.12\n")
    (tmp_path / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.11,<3.14"\n')

    errors = check_version_consistency(tmp_path)

    assert errors == []


def test_compound_specifier_upper_bound_violated(tmp_path: Path) -> None:
    """Error when an upper-bound clause is violated even though the lower bound holds.

    Pins the per-clause check (3.14 satisfies >=3.11 but not <3.14) and the
    comma-joined constraint string in the message.
    """
    (tmp_path / ".python-version").write_text("3.14\n")
    (tmp_path / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.11,<3.14"\n')

    errors = check_version_consistency(tmp_path)

    assert errors == [
        "Python version mismatch: .python-version has 3.14, but pyproject.toml requires-python is >=3.11,<3.14"
    ]


@pytest.mark.parametrize(
    ("pinned", "specifier", "consistent"),
    [
        ("3.11", ">=3.11,!=3.11.3", True),
        ("3.11", ">3.11.2", True),
        ("3.11", "<3.11.9", True),
        ("3.12", "~=3.11.4", False),
        ("3.11", "~=3.11.4", True),
        ("3.11", "<3.11.0", False),
        ("3.10", ">=3.11.2", False),
        ("3.12", ">=3.11.2", True),
        # A patch number on the pin is compared exactly (#485).
        ("3.11.2", ">=3.11.4", False),
        ("3.11.9", "<3.11.5", False),
        ("3.11.4", ">=3.11.4,<3.12", True),
        ("3.12.4", "<=3.12", False),
        ("3.12.4", "==3.12.*", True),
        ("3.11", ">3.11", True),
        ("3.11", "!=3.11", True),
        ("3.11", "!=3.11.*", False),
        # One release has to satisfy every clause, not one release per clause.
        ("3.11", ">3.11.4,<3.11.4", False),
        ("3.11", ">3.11.4,<3.11.6", True),
        # A bound may name the major version alone.
        ("3.11", ">=3.8,<4", True),
        ("3.11", "<3", False),
    ],
)
def test_patch_level_clauses(tmp_path: Path, pinned: str, specifier: str, consistent: bool) -> None:
    """A pin passes a patch-level clause when one of its patch releases does (#467)."""
    (tmp_path / ".python-version").write_text(f"{pinned}\n")
    (tmp_path / "pyproject.toml").write_text(f'[project]\nrequires-python = "{specifier}"\n')
    mismatch = (
        f"Python version mismatch: .python-version has {pinned}, but pyproject.toml requires-python is {specifier}"
    )

    assert check_version_consistency(tmp_path) == ([] if consistent else [mismatch])


def test_no_python_version_file(tmp_path: Path) -> None:
    """No error when .python-version doesn't exist."""
    (tmp_path / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.11"\n')

    errors = check_version_consistency(tmp_path)

    assert errors == []


def test_no_pyproject(tmp_path: Path) -> None:
    """No error when pyproject.toml doesn't exist."""
    (tmp_path / ".python-version").write_text("3.12\n")

    errors = check_version_consistency(tmp_path)

    assert errors == []


def test_neither_file_exists(tmp_path: Path) -> None:
    """No error when neither file exists."""
    errors = check_version_consistency(tmp_path)

    assert errors == []


# ---------------------------------------------------------------------------
# Unit tests: find_repo_root
# ---------------------------------------------------------------------------
def test_finds_git_dir(tmp_path: Path) -> None:
    """Returns directory containing .git."""
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    subdir = tmp_path / "src" / "package"
    subdir.mkdir(parents=True)

    with patch("rhiza_hooks.check_python_version.Path.cwd", return_value=subdir):
        result = find_repo_root()
        assert result == tmp_path


def test_no_git_dir_returns_cwd(tmp_path: Path) -> None:
    """Returns cwd when no .git found."""
    subdir = tmp_path / "src" / "package"
    subdir.mkdir(parents=True)

    with patch("rhiza_hooks.check_python_version.Path.cwd", return_value=subdir):
        result = find_repo_root()
        assert result == subdir


# ---------------------------------------------------------------------------
# Unit tests: main
# ---------------------------------------------------------------------------
def test_main_consistent_returns_zero(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Returns 0 when versions are consistent."""
    (tmp_path / ".python-version").write_text("3.12\n")
    (tmp_path / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.11"\n')
    (tmp_path / ".git").mkdir()

    monkeypatch.chdir(tmp_path)
    result = main([])
    assert result == 0


def test_main_inconsistent_returns_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Returns 1 when versions are inconsistent."""
    (tmp_path / ".python-version").write_text("3.10\n")
    (tmp_path / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.11"\n')
    (tmp_path / ".git").mkdir()

    monkeypatch.chdir(tmp_path)
    result = main([])
    assert result == 1
    captured = capsys.readouterr()
    # Exact stderr pins the "ERROR: {error}" print format; stdout stays clean.
    assert captured.err == (
        "ERROR: Python version mismatch: .python-version has 3.10, but pyproject.toml requires-python is >=3.11\n"
    )
    assert captured.out == ""


def test_main_no_files_returns_zero(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Returns 0 when no version files exist."""
    (tmp_path / ".git").mkdir()

    monkeypatch.chdir(tmp_path)
    result = main([])
    assert result == 0


def test_main_accepts_filenames_argument(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Main accepts filenames argument (ignored)."""
    (tmp_path / ".git").mkdir()

    monkeypatch.chdir(tmp_path)
    result = main(["some_file.py", "another.py"])
    assert result == 0


def test_unknown_flag_exits() -> None:
    """An unknown flag is parsed and rejected (pins parse_args, not a no-op)."""
    with pytest.raises(SystemExit):
        main(["--definitely-not-a-flag"])


def test_help_text(capsys: pytest.CaptureFixture[str]) -> None:
    """--help renders the exact argparse description, arg name, and help strings."""
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])
    assert exc_info.value.code == 0
    out = capsys.readouterr().out
    assert "XX" not in out  # no placeholder literal leaked into the rendered help
    assert "Check Python version consistency" in out
    assert "Filenames (ignored, checks repo root)" in out
    assert "filenames" in out


# ---------------------------------------------------------------------------
# Unit tests: module execution via if __name__ == '__main__'
# ---------------------------------------------------------------------------
def test_module_executes_main(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Module execution calls main and exits with its return value."""
    (tmp_path / ".git").mkdir()

    monkeypatch.chdir(tmp_path)
    with (
        patch("rhiza_hooks.check_python_version.sys.argv", ["check_python_version"]),
        patch("rhiza_hooks.check_python_version.sys.exit") as mock_exit,
    ):
        import runpy
        import warnings

        # The module is already imported (top-level test import), so runpy warns
        # it was "found in sys.modules ... prior to execution"; filter just that
        # warning rather than mutating sys.modules, which would break module
        # identity for other tests that monkeypatch this module.
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message=r".*found in sys\.modules.*", category=RuntimeWarning)
            runpy.run_module("rhiza_hooks.check_python_version", run_name="__main__")
        mock_exit.assert_called_once_with(0)


# ---------------------------------------------------------------------------
# Subprocess-level integration tests
# ---------------------------------------------------------------------------
def test_consistent_versions(mock_project: Callable[[dict[str, str]], Path]) -> None:
    """Test with consistent Python versions."""
    pyproject = """
[project]
requires-python = ">=3.11"
"""
    project = mock_project(
        {
            ".python-version": "3.11\n",
            "pyproject.toml": pyproject,
        }
    )

    result = subprocess.run(  # nosec B603
        [sys.executable, "-m", "rhiza_hooks.check_python_version"],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0


def test_inconsistent_versions(mock_project: Callable[[dict[str, str]], Path]) -> None:
    """Test with inconsistent Python versions."""
    pyproject = """
[project]
requires-python = ">=3.11"
"""
    project = mock_project(
        {
            ".python-version": "3.10\n",
            "pyproject.toml": pyproject,
        }
    )

    result = subprocess.run(  # nosec B603
        [sys.executable, "-m", "rhiza_hooks.check_python_version"],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1


def test_check_python_version_on_project(project_root: Path) -> None:
    """Test check-python-version-consistency on actual project."""
    result = subprocess.run(  # nosec B603
        [sys.executable, "-m", "rhiza_hooks.check_python_version"],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=False,
    )
    # Project should have consistent Python versions
    assert result.returncode == 0


def test_module_is_importable() -> None:
    """Test that the module is importable."""
    result = subprocess.run(  # nosec B603
        [sys.executable, "-c", "import rhiza_hooks.check_python_version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"Failed to import rhiza_hooks.check_python_version: {result.stderr}"


def test_module_has_main_function() -> None:
    """Test that the module has a main function."""
    result = subprocess.run(  # nosec B603
        [
            sys.executable,
            "-c",
            "import rhiza_hooks.check_python_version; assert hasattr(rhiza_hooks.check_python_version, 'main')",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, "Module rhiza_hooks.check_python_version has no main function"


def test_module_handles_nonexistent_directory(tmp_path: Path) -> None:
    """Test that the module handles nonexistent directories gracefully."""
    result = subprocess.run(  # nosec B603
        [sys.executable, "-m", "rhiza_hooks.check_python_version"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    # Script should not crash
    assert result.returncode in (0, 1)


def test_module_python_importable() -> None:
    """Test that the module is importable."""
    result = subprocess.run(  # nosec B603
        [sys.executable, "-c", "import rhiza_hooks.check_python_version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"Failed to import rhiza_hooks.check_python_version: {result.stderr}"


# ---------------------------------------------------------------------------
# Property-based tests (Hypothesis)
# ---------------------------------------------------------------------------
# Version components kept small but representative; the helpers only ever compare
# (major, minor) tuples, so the exact magnitude is irrelevant to the invariants.
_components = st.integers(min_value=0, max_value=99)


def _version_str(major: int, minor: int) -> str:
    """Format a (major, minor) pair as a dotted version string."""
    return f"{major}.{minor}"


@given(_components, _components)
def test_property_parse_version_roundtrip(major: int, minor: int) -> None:
    """Formatting a (major, minor) pair and parsing it returns the pair."""
    assert parse_version(_version_str(major, minor)) == (major, minor)


@given(_components, _components, _components, _components)
def test_property_ge_is_mirror_of_le(a_maj: int, a_min: int, b_maj: int, b_min: int) -> None:
    """Mirror identity: a >= b holds exactly when b <= a."""
    a, b = _version_str(a_maj, a_min), _version_str(b_maj, b_min)
    assert version_satisfies_constraint(a, ">=", b) == version_satisfies_constraint(b, "<=", a)


@given(_components, _components, _components, _components)
def test_property_gt_is_mirror_of_lt(a_min: int, a_patch: int, b_min: int, b_patch: int) -> None:
    """Mirror identity for exact pins: a > b holds exactly when b < a."""
    a, b = f"3.{a_min}.{a_patch}", f"3.{b_min}.{b_patch}"
    assert version_satisfies_constraint(a, ">", b) == version_satisfies_constraint(b, "<", a)


@given(_components, _components, _components, _components)
def test_property_ge_negates_lt(a_maj: int, a_min: int, b_maj: int, b_min: int) -> None:
    """Total order: a >= b is exactly the negation of a < b."""
    a, b = _version_str(a_maj, a_min), _version_str(b_maj, b_min)
    assert version_satisfies_constraint(a, ">=", b) != version_satisfies_constraint(a, "<", b)


@given(_components, _components, _components, _components)
def test_property_eq_negates_ne(a_min: int, a_patch: int, b_min: int, b_patch: int) -> None:
    """For exact pins, equality is exactly the negation of inequality (== versus !=)."""
    a, b = f"3.{a_min}.{a_patch}", f"3.{b_min}.{b_patch}"
    assert version_satisfies_constraint(a, "==", b) != version_satisfies_constraint(a, "!=", b)


@given(_components, _components)
def test_property_empty_operator_means_equality(major: int, minor: int) -> None:
    """An empty operator behaves like '==' (documented default)."""
    v = _version_str(major, minor)
    assert version_satisfies_constraint(v, "", v) is True


@given(_components, _components, _components, _components)
def test_property_compatible_release_implies_lower_bound(a_maj: int, a_min: int, b_maj: int, b_min: int) -> None:
    """Compatible-release ~= refines >=: it never accepts what >= rejects."""
    a, b = _version_str(a_maj, a_min), _version_str(b_maj, b_min)
    if version_satisfies_constraint(a, "~=", b):
        assert version_satisfies_constraint(a, ">=", b)
        assert a_maj == b_maj


@given(_components, _components, _components, _components)
def test_property_unknown_operator_is_permissive(a_maj: int, a_min: int, b_maj: int, b_min: int) -> None:
    """Unrecognised operators are accepted permissively (documented behaviour)."""
    a, b = _version_str(a_maj, a_min), _version_str(b_maj, b_min)
    assert version_satisfies_constraint(a, "?!", b) is True


# Small numbers, so that pins and bounds collide often enough to test the edges.
_small = st.integers(min_value=0, max_value=4)
_bound = st.one_of(
    st.builds("{}.{}".format, st.integers(2, 4), _small),
    st.builds("{}.{}.{}".format, st.integers(2, 4), _small, _small),
)
_clause = st.one_of(
    st.builds("{}{}".format, st.sampled_from([">=", ">", "<=", "<", "==", "!=", "~="]), _bound),
    st.builds("{}{}.*".format, st.sampled_from(["==", "!="]), _bound),
    st.builds("{}{}".format, st.sampled_from([">=", ">", "<=", "<", "==", "!="]), st.integers(2, 4)),
)


@settings(max_examples=500, deadline=None)
@given(_small, st.none() | _small, st.lists(_clause, min_size=1, max_size=3))
def test_property_verdict_agrees_with_packaging(minor: int, patch_number: int | None, clauses: list[str]) -> None:
    """The verdict is the one packaging gives, for the pin or for any of its patches (#485)."""
    specifier = SpecifierSet(",".join(clauses))
    # Bounds stop at patch 4, so nothing changes beyond patch 5.
    patches = range(6) if patch_number is None else [patch_number]
    expected = any(specifier.contains(f"3.{minor}.{number}") for number in patches)
    pin = f"3.{minor}" if patch_number is None else f"3.{minor}.{patch_number}"
    assert _satisfies_all(pin, _parse_specifier(",".join(clauses))) is expected
