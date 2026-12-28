"""Every hook runs from the built wheel, not only from this checkout (issue #539).

The rest of the suite imports the package from an editable install, which finds modules and
dependencies a wheel might leave out. ``test_pre_commit_manifest`` does install the package,
but it only runs the hooks its fixture has files for. This builds the wheel, installs it into
an empty environment and runs every console script there.
"""

from __future__ import annotations

import os
import shutil
import subprocess  # nosec B404
import sys
import tomllib
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent

# How uv reports that it could not reach the package index. Building needs hatchling and
# installing needs PyYAML, both normally cached. As in test_pre_commit_manifest, a network
# problem skips unless RHIZA_REQUIRE_E2E=1; any other failure is a finding.
_NETWORK_MARKERS = ("Failed to fetch", "error sending request", "dns error", "Network connectivity is disabled")

# A project every hook has something to read in, and nothing to complain about.
_PROJECT = {
    ".github/workflows/rhiza_ci.yml": 'name: "(RHIZA) CI"\non: push\njobs: {}\n',
    ".go-version": "1.22.0\n",
    ".python-version": "3.11\n",
    ".rhiza/template.lock": "repo: jebel-quant/rhiza\nref: v1.18.0\nfiles:\n  - ruff.toml\n",
    ".rhiza/template.yml": "repository: jebel-quant/rhiza\nref: v1.18.0\nprofiles: [github-project]\n",
    "Cargo.toml": '[package]\nname = "demo"\nrust-version = "1.75"\n',
    "Makefile": "help:\n\t@echo demo\n",
    "README.md": "# Demo\n",
    "go.mod": "module demo\n\ngo 1.22\n",
    "pyproject.toml": '[project]\nname = "demo"\nrequires-python = ">=3.11"\nlicense = "MIT"\n',
    "rust-toolchain.toml": '[toolchain]\nchannel = "1.75.0"\n',
    "src/demo/core.py": '"""Demo."""\n',
    "tests/demo/test_core.py": '"""Demo."""\n',
}

# The hooks pre-commit passes filenames to. The others find their files themselves.
_ARGUMENTS = {
    "check-rhiza-workflow-names": [".github/workflows/rhiza_ci.yml"],
    "check-rhiza-config": [".rhiza/template.yml"],
    "check-managed-files": ["README.md"],
}


def _run(*command: str | Path, cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run *command* in *cwd* without this checkout's environment leaking in."""
    env = {key: value for key, value in os.environ.items() if key not in {"PYTHONPATH", "VIRTUAL_ENV"}}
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


def _uv(*arguments: str | Path, cwd: Path) -> None:
    """Run a uv command that has to succeed, skipping when the network is what failed."""
    uv = os.environ.get("UV") or shutil.which("uv")
    assert uv, "uv is required: it builds and installs the wheel"
    result = _run(uv, *arguments, cwd=cwd)
    if result.returncode == 0:
        return
    if os.environ.get("RHIZA_REQUIRE_E2E") != "1" and any(marker in result.stderr for marker in _NETWORK_MARKERS):
        pytest.skip(f"uv could not reach the package index:\n{result.stderr}")
    pytest.fail(f"uv {arguments[0]} failed:\n{result.stdout}{result.stderr}")


@pytest.mark.timeout(600)
def test_every_console_script_runs_from_the_wheel(tmp_path: Path) -> None:
    """Each ``[project.scripts]`` entry passes on a clean project when installed from the wheel.

    One test rather than one per script, so the wheel is built once however the suite is
    split across workers.
    """
    dist, venv, project = tmp_path / "dist", tmp_path / "venv", tmp_path / "project"
    _uv("build", "--wheel", "--out-dir", dist, _REPO_ROOT, cwd=tmp_path)
    (wheel,) = dist.glob("*.whl")
    _uv("venv", "--python", sys.executable, venv, cwd=tmp_path)
    _uv("pip", "install", "--python", venv, wheel, cwd=tmp_path)

    for name, content in _PROJECT.items():
        path = project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    assert _run("git", "init", cwd=project).returncode == 0
    assert _run("git", "add", "-A", cwd=project).returncode == 0

    bin_dir = venv / ("Scripts" if os.name == "nt" else "bin")
    scripts = tomllib.loads((_REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["scripts"]
    failures = {}
    for script in scripts:
        executable = shutil.which(script, path=str(bin_dir))
        assert executable, f"the wheel did not install {script}"
        result = _run(executable, *_ARGUMENTS.get(script, []), cwd=project)
        if result.returncode != 0:
            failures[script] = result.stdout + result.stderr
    assert failures == {}

    # A clean exit proves little if a hook cannot fail, so check one that has to.
    (project / ".rhiza" / "template.yml").write_text("ref: v1.18.0\n", encoding="utf-8")
    result = _run(bin_dir / "check-rhiza-config", ".rhiza/template.yml", cwd=project)
    assert result.returncode == 1
    assert "Missing required key: template-repository" in result.stdout + result.stderr
