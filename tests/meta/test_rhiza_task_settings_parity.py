"""Guard ``check-rhiza-task-config``'s static settings list against CLI drift (issue #442).

The hook ships :data:`rhiza_hooks.check_rhiza_task_config.KNOWN_SETTINGS` as a fixed
list so it can run offline at commit time. The cost is that the list goes stale the
moment rhiza-task adds or renames a setting: a new key would be rejected as a typo, and a
removed one accepted although the CLI no longer reads it.

This test asks the rhiza-task version that ``Makefile``'s ``RHIZA_TASK`` pins for its
real field list — ``dataclasses.fields(rhiza_task.config.Config)`` minus ``root`` — and
fails on any difference in either direction. The pin moves only with a template sync, so
the failure lands exactly where it is actionable: on the sync PR that bumped it.

It runs the CLI through ``uvx``, which may have to download it. A missing ``uvx`` or a
failed download skips; a traceback from the CLI itself fails, because that means the
module or the dataclass moved and the comparison below no longer measures anything.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess  # nosec B404
from pathlib import Path

import pytest

from rhiza_hooks.check_rhiza_task_config import KNOWN_SETTINGS

_REPO_ROOT = Path(__file__).resolve().parents[2]
_RHIZA_TASK_RE = re.compile(r"^RHIZA_TASK\s*\?=\s*rhiza-task@(?P<version>\S+)\s*$", re.MULTILINE)
_TIMEOUT_SECONDS = 300

_PROBE = (
    "import dataclasses, json\n"
    "from rhiza_task.config import Config\n"
    "print(json.dumps(sorted(f.name for f in dataclasses.fields(Config) if f.name != 'root')))\n"
)


def _pinned_version() -> str:
    """Return the rhiza-task version ``Makefile`` pins."""
    match = _RHIZA_TASK_RE.search((_REPO_ROOT / "Makefile").read_text(encoding="utf-8"))
    assert match, "no `RHIZA_TASK ?= rhiza-task@<version>` line in Makefile"
    return match.group("version")


def _cli_settings(version: str) -> set[str]:
    """Return the setting names the given rhiza-task version reads."""
    uvx = shutil.which("uvx")
    if uvx is None:
        pytest.skip("uvx is not on PATH; rhiza-task settings parity check skipped")
    try:
        result = subprocess.run(  # nosec B603
            [uvx, "--from", f"rhiza-task=={version}", "python", "-c", _PROBE],
            capture_output=True,
            text=True,
            check=False,
            timeout=_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:  # pragma: no cover - needs a hung download to reach
        pytest.skip(f"uvx timed out fetching rhiza-task=={version}; parity check skipped")
    if result.returncode != 0:  # pragma: no cover - needs a broken CLI or network to reach
        if "Traceback" in result.stderr:
            pytest.fail(f"rhiza-task=={version} no longer exposes rhiza_task.config.Config:\n{result.stderr}")
        pytest.skip(f"could not install rhiza-task=={version} ({result.stderr.strip()[:200]}); parity check skipped")
    return set(json.loads(result.stdout))


def test_known_settings_match_the_pinned_cli() -> None:
    """KNOWN_SETTINGS is exactly the field list of the rhiza-task this repo pins."""
    version = _pinned_version()
    cli = _cli_settings(version)
    missing = sorted(cli - KNOWN_SETTINGS)
    stale = sorted(KNOWN_SETTINGS - cli)
    assert not missing, (
        f"rhiza-task {version} reads {missing}, which check_rhiza_task_config.KNOWN_SETTINGS lacks: "
        "the hook would reject them as typos. Add them."
    )
    assert not stale, (
        f"check_rhiza_task_config.KNOWN_SETTINGS lists {stale}, which rhiza-task {version} no longer reads: "
        "the hook would accept them although the CLI ignores them. Remove them."
    )
