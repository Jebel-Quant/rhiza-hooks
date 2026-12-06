"""Guard ``check-rhiza-task-config``'s static settings list against CLI drift (issue #442).

The hook ships :data:`rhiza_hooks.check_rhiza_task_config.KNOWN_SETTINGS` as a fixed
list so it can run offline at commit time. The cost is that the list goes stale the
moment rhiza-task adds or renames a setting: a new key would be rejected as a typo, and a
removed one accepted although the CLI no longer reads it.

This test asks two rhiza-task versions for their real field list —
``dataclasses.fields(rhiza_task.config.Config)`` minus ``root`` — and fails on any
difference, in either direction, from the union of the two:

* **the version ``Makefile``'s ``RHIZA_TASK`` pins**, which is what this repo runs;
* **the newest release on PyPI** (issue #449). The pin alone is too late a signal. It
  moves only when a rhiza sync arrives here, which is after rhiza has moved its own pin
  and released, so rhiza's consumers already run the new CLI. Any of them setting a key
  the hook did not know yet was blocked by a template-owned hook it cannot edit: rhiza-task
  1.15.0's ``bandit_version`` was the first. Checking the newest release turns that into
  a failure here on the day rhiza-task is released, before rhiza can adopt it.

The union, not the newest alone, so a setting the newest release dropped stays accepted
while this repo still pins a CLI that reads it.

It runs the CLI through ``uvx``, which may have to download it. A missing ``uvx``, a
failed download or an unreachable PyPI skips; a traceback from the CLI itself fails,
because that means the module or the dataclass moved and the comparison below no longer
measures anything.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess  # nosec B404
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from rhiza_hooks.check_rhiza_task_config import KNOWN_SETTINGS

_REPO_ROOT = Path(__file__).resolve().parents[2]
_RHIZA_TASK_RE = re.compile(r"^RHIZA_TASK\s*\?=\s*rhiza-task@(?P<version>\S+)\s*$", re.MULTILINE)
_TIMEOUT_SECONDS = 300
_PYPI_TIMEOUT_SECONDS = 30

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


def _latest_version() -> str:
    """Return the newest rhiza-task version on PyPI, skipping when PyPI is unreachable."""
    url = "https://pypi.org/pypi/rhiza-task/json"
    try:
        with urllib.request.urlopen(url, timeout=_PYPI_TIMEOUT_SECONDS) as response:  # nosec B310
            data = json.load(response)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:  # pragma: no cover - needs no network
        pytest.skip(f"cannot reach {url} ({exc}); rhiza-task settings parity check skipped")
    return str(data["info"]["version"])


def test_known_settings_match_the_pinned_and_newest_cli() -> None:
    """KNOWN_SETTINGS is exactly the field lists of the pinned and the newest rhiza-task, joined."""
    versions = sorted({_pinned_version(), _latest_version()})
    per_version = {version: _cli_settings(version) for version in versions}
    expected = set().union(*per_version.values())
    missing = {key: [v for v in versions if key in per_version[v]] for key in sorted(expected - KNOWN_SETTINGS)}
    stale = sorted(KNOWN_SETTINGS - expected)
    assert not missing, (
        f"rhiza-task reads settings check_rhiza_task_config.KNOWN_SETTINGS lacks ({missing}, by the "
        "versions that read them): the hook would reject them as typos. Add them."
    )
    assert not stale, (
        f"check_rhiza_task_config.KNOWN_SETTINGS lists {stale}, which no checked rhiza-task "
        f"({', '.join(versions)}) reads: the hook would accept them although the CLI ignores them. "
        "Remove them."
    )
