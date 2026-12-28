#!/usr/bin/env python3
"""Check that every ``rhiza-task`` setting a repo writes down is one the CLI will read.

``rhiza-task`` drops any key it does not recognise in its settings table, without a
word. A typo therefore falls back to the CLI default, and the config file goes on
looking right while the gate it was meant to set has quietly loosened —
``coverage-fail-undr = 100`` leaves ``coverage-fail-under`` at the default 90. The
cause, as of rhiza-task 1.14.0, is the last line of ``Config.load``::

    known = {f.name for f in fields(cls)} - {"root"}
    return cls(root=root, **{k: v for k, v in raw.items() if k in known})

A key whose value is a table is dropped earlier still, in ``_table``. This hook rejects
both, at commit time, before any task has run.

**Where settings are read from** — the three places rhiza-task looks:

* ``[tool.rhiza-task]`` in ``pyproject.toml``;
* ``[tool.rhiza-task]`` in ``Cargo.toml``;
* ``rhiza.toml`` — its ``[tool.rhiza-task]`` table when present, otherwise the
  top-level keys, mirroring the CLI's ``_from_rhiza_toml``.

**The known settings are a static list**, :data:`KNOWN_SETTINGS`, so the hook stays
offline. It covers both the rhiza-task this repo pins and the newest one released: rhiza
can move its pin as soon as a release is out, and a consumer setting a key the new CLI
reads must not be blocked by a template-owned hook it cannot edit. A setting newer than
the list can be let through with ``--allow KEY``, and
``tests/meta/test_rhiza_task_settings_parity.py`` fails when the list falls behind either
version.

Keys are compared the way the CLI compares them: ``-`` becomes ``_``, nothing else.

Exit codes:
  0 - every setting is one rhiza-task reads (or there are none)
  1 - an unknown or table-valued key was found
"""

from __future__ import annotations

import argparse
import difflib
import sys
from pathlib import Path
from typing import Any

from rhiza_hooks._repo import find_repo_root
from rhiza_hooks._toml import load_toml

# ``dataclasses.fields(rhiza_task.config.Config)`` minus ``root`` (the CLI sets it itself
# and never reads it from a file), across the rhiza-task pinned by ``RHIZA_TASK`` in the
# Makefile and the newest release. The settings parity test checks it against both.
KNOWN_SETTINGS = frozenset(
    {
        "source_folder",
        "extra_source_folders",
        "tests_folder",
        "docs_folder",
        "marimo_folder",
        "book_output",
        "python_version",
        "coverage_fail_under",
        "docs_coverage_fail_under",
        "complexity_max",
        "test_timeout",
        "template_ref",
        "typechecker",
        "ty_version",
        "mypy_version",
        "bandit_version",
        "license_fail_on",
        "license_ignore_packages",
        "deptry_ignore",
        "cargo_flags",
        "go_flags",
        "go_test_flags",
        "mkdocs_extra_packages",
        "docker_folder",
        "docker_image",
        "paper_folder",
        "presentation_file",
        "marp_package",
        "zensical_version",
        "uv_sync_args",
        "ci_os_matrix",
        "deploy_pages",
        "pytest_rhiza",
        "layers",
        "rhiza_checks",
        "strict",
    }
)

_TABLE = "[tool.rhiza-task]"


def normalize_key(key: str) -> str:
    """Spell *key* the way rhiza-task does before matching it to a setting.

    >>> normalize_key("coverage-fail-under")
    'coverage_fail_under'
    >>> normalize_key("typechecker")
    'typechecker'
    """
    return key.replace("-", "_")


def suggest(key: str, known: frozenset[str]) -> str | None:
    """Return the known setting closest to *key*, spelled in *key*'s own style.

    A key written with hyphens gets a hyphenated suggestion, so the hint can be
    pasted straight back into the file it came from.

    >>> suggest("coverage-fail-undr", KNOWN_SETTINGS)
    'coverage-fail-under'
    >>> suggest("typecheker", KNOWN_SETTINGS)
    'typechecker'
    >>> suggest("zzz", KNOWN_SETTINGS) is None
    True
    """
    matches = difflib.get_close_matches(normalize_key(key), sorted(known), n=1)
    if not matches:
        return None
    return matches[0].replace("_", "-") if "-" in key else matches[0]


def _tool_table(data: dict[str, Any]) -> Any:
    """Return ``data["tool"]["rhiza-task"]``, or None when either level is absent."""
    tool = data.get("tool")
    return tool.get("rhiza-task") if isinstance(tool, dict) else None


def _settings(name: str, data: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    """Pick the mapping rhiza-task reads from a parsed file, with a label for messages.

    ``rhiza.toml`` falls back to its top level when it has no non-empty table, as the
    CLI's ``table or data`` does. Returns None when the file carries no settings at all.
    """
    table = _tool_table(data)
    if isinstance(table, dict) and table:
        return _TABLE, table
    if name == "rhiza.toml" and data:
        return "top level", data
    return None


def check_file(path: Path, known: frozenset[str]) -> list[str]:
    """Check the rhiza-task settings in one file.

    Args:
        path: ``pyproject.toml``, ``Cargo.toml`` or ``rhiza.toml``.
        known: Setting names (underscore form) that are accepted.

    Returns:
        One message per unknown or table-valued key; empty when the file is absent,
        unparseable, or carries no settings.
    """
    data = load_toml(path)
    if data is None:
        return []
    found = _settings(path.name, data)
    if found is None:
        return []
    where, settings = found

    errors: list[str] = []
    for key, value in settings.items():
        if isinstance(value, dict):
            errors.append(
                f"{path.name}: {where} {key} is a table, which rhiza-task ignores — give it a plain value instead"
            )
        elif normalize_key(key) not in known:
            hint = suggest(key, known)
            tail = f" (did you mean {hint}?)" if hint else ""
            errors.append(f"{path.name}: {where} {key} is not a rhiza-task setting{tail}")
    return errors


SETTINGS_FILES = ("pyproject.toml", "Cargo.toml", "rhiza.toml")


def check_rhiza_task_config(repo_root: Path, allow: list[str] | None = None) -> list[str]:
    """Check every file rhiza-task reads settings from.

    Args:
        repo_root: Root directory of the repository.
        allow: Extra setting names to accept, for keys newer than :data:`KNOWN_SETTINGS`.

    Returns:
        List of error messages (empty when every setting is known).
    """
    known = KNOWN_SETTINGS | {normalize_key(key) for key in allow or []}
    errors: list[str] = []
    for name in SETTINGS_FILES:
        errors.extend(check_file(repo_root / name, known))
    return errors


def main(argv: list[str] | None = None) -> int:
    """Run the hook and return a process exit code."""
    parser = argparse.ArgumentParser(description="Check rhiza-task settings are ones the CLI reads")
    parser.add_argument(
        "filenames",
        nargs="*",
        help="Filenames (ignored, checks pyproject.toml, Cargo.toml and rhiza.toml at the repo root)",
    )
    parser.add_argument(
        "--allow",
        action="append",
        default=[],
        metavar="KEY",
        help="Accept a setting this hook does not know yet (repeatable)",
    )
    args = parser.parse_args(argv)

    errors = check_rhiza_task_config(find_repo_root(), allow=args.allow)

    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
