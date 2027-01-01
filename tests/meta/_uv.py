"""Running uv from a meta-test, in an environment of its own."""

from __future__ import annotations

import os
import shutil
import subprocess  # nosec B404
from pathlib import Path

import pytest

# How uv reports that it could not reach the package index. What the tests install is
# normally cached. As in test_pre_commit_manifest, a network problem skips unless
# RHIZA_REQUIRE_E2E=1; any other failure is a finding.
_NETWORK_MARKERS = ("Failed to fetch", "error sending request", "dns error", "Network connectivity is disabled")


def run(*command: str | Path, cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run *command* in *cwd* without this checkout's environment, or this pytest run's, leaking in."""
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"PYTHONPATH", "VIRTUAL_ENV"} and not key.startswith("PYTEST_")
    }
    return subprocess.run(  # nosec B603
        [str(part) for part in command],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=300,
    )


def run_uv(*arguments: str | Path, cwd: Path) -> None:
    """Run a uv command that has to succeed, skipping when the network is what failed."""
    uv = os.environ.get("UV") or shutil.which("uv")
    assert uv, "uv is required by this test"
    result = run(uv, *arguments, cwd=cwd)
    if result.returncode == 0:
        return
    if os.environ.get("RHIZA_REQUIRE_E2E") != "1" and any(marker in result.stderr for marker in _NETWORK_MARKERS):
        pytest.skip(f"uv could not reach the package index:\n{result.stderr}")
    pytest.fail(f"uv {arguments[0]} failed:\n{result.stdout}{result.stderr}")
