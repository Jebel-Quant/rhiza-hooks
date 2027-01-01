"""This repo passes the pytest-rhiza checks that ``make rhiza-test`` does not select.

rhiza-task names five check modules, and nothing selects the opt-in ones, so they run here.
Two of those are left out. ``test_workflows`` has nothing to read, since the template owns every
workflow, and ``test_public_api`` records an API for importers, while this package is used
through its console scripts.
"""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

import pytest
from _uv import run_uv

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_MODULES = ("test_code_size", "test_docs", "test_imports", "test_test_suite")


@pytest.mark.timeout(600)
def test_opt_in_checks_pass() -> None:
    """The opt-in checks pass at the version ``make rhiza-test`` uses, so there is one pin to move.

    They only read files, so they run without the project's environment.
    """
    manifest = tomllib.loads((_REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    requirement = manifest["tool"]["rhiza-task"]["pytest-rhiza"]
    modules = [f"pytest_rhiza.checks.{name}" for name in _MODULES]
    environment = ("--no-project", "--python", sys.executable, "--with", requirement)
    run_uv("run", *environment, "pytest", "-p", "no:cacheprovider", "--pyargs", *modules, cwd=_REPO_ROOT)
