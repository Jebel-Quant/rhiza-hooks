"""Tests for the ``rhiza_hooks.check_template_lock_ref`` module."""

from __future__ import annotations

import runpy
import warnings
from pathlib import Path
from unittest.mock import patch

import pytest

from rhiza_hooks import check_template_lock_ref as ctl

_CONFIG = 'repository: "jebel-quant/rhiza"\nref: "v1.15.0"\nprofiles:\n  - github-project\n'
_LOCK = "sha: 714d23f0c923e366b653856ddb73b0f227c962b4\nrepo: jebel-quant/rhiza\nhost: github\nref: v1.15.0\n"


def _write(root: Path, *, config: str | None = _CONFIG, lock: str | None = _LOCK) -> Path:
    """Write ``.rhiza/template.yml`` and ``.rhiza/template.lock``; None omits a file."""
    rhiza = root / ".rhiza"
    rhiza.mkdir(exist_ok=True)
    if config is not None:
        (rhiza / "template.yml").write_text(config, encoding="utf-8")
    if lock is not None:
        (rhiza / "template.lock").write_text(lock, encoding="utf-8")
    return root


def test_matching_pointer_and_lock_pass(tmp_path: Path) -> None:
    """The state every sync leaves behind: both name the same ref and repository."""
    assert ctl.check_template_lock_ref(_write(tmp_path)) == []


def test_hand_bumped_ref_fails(tmp_path: Path) -> None:
    """A ref bumped by hand without a sync is reported with both values and the fix."""
    _write(tmp_path, config=_CONFIG.replace("v1.15.0", "v1.16.0"))
    assert ctl.check_template_lock_ref(tmp_path) == [
        ".rhiza/template.yml pins ref v1.16.0 but .rhiza/template.lock was synced at v1.15.0 "
        "— run /rhiza:update or rhiza sync"
    ]


def test_different_repository_fails(tmp_path: Path) -> None:
    """A pointer moved to another template repository is reported."""
    _write(tmp_path, config=_CONFIG.replace("jebel-quant/rhiza", "acme/template"))
    assert ctl.check_template_lock_ref(tmp_path) == [
        ".rhiza/template.yml points at repository acme/template but .rhiza/template.lock was synced "
        "from jebel-quant/rhiza — run /rhiza:update or rhiza sync"
    ]


def test_ref_and_repository_both_reported(tmp_path: Path) -> None:
    """Both disagreements are listed, so one look shows everything to fix."""
    _write(tmp_path, config='repository: "acme/template"\nref: "v2.0.0"\n')
    errors = ctl.check_template_lock_ref(tmp_path)
    assert len(errors) == 2
    assert "pins ref v2.0.0" in errors[0]
    assert "points at repository acme/template" in errors[1]


def test_repository_compared_case_insensitively(tmp_path: Path) -> None:
    """GitHub owner/repo names are case-insensitive, so case alone is not a mismatch."""
    _write(tmp_path, config=_CONFIG.replace("jebel-quant/rhiza", "Jebel-Quant/Rhiza"))
    assert ctl.check_template_lock_ref(tmp_path) == []


def test_canonical_key_spellings_are_read(tmp_path: Path) -> None:
    """``template-repository``/``template-branch`` resolve the same as the aliases."""
    _write(tmp_path, config='template-repository: "jebel-quant/rhiza"\ntemplate-branch: "v1.14.0"\n')
    errors = ctl.check_template_lock_ref(tmp_path)
    assert len(errors) == 1
    assert "pins ref v1.14.0" in errors[0]


def test_missing_lock_passes(tmp_path: Path) -> None:
    """A pointer with no lock has never been synced — the state /rhiza:init leaves."""
    assert ctl.check_template_lock_ref(_write(tmp_path, lock=None)) == []


def test_missing_config_passes(tmp_path: Path) -> None:
    """A lock with no pointer has nothing to compare against."""
    assert ctl.check_template_lock_ref(_write(tmp_path, config=None)) == []


@pytest.mark.parametrize(
    ("config", "lock"),
    [
        ("ref: [unclosed\n", _LOCK),
        (_CONFIG, "ref: [unclosed\n"),
        ("- a list\n", _LOCK),
        ("", _LOCK),
    ],
    ids=["config-invalid", "lock-invalid", "config-not-mapping", "config-empty"],
)
def test_unparseable_file_passes(tmp_path: Path, config: str, lock: str) -> None:
    """Parse problems are check-rhiza-config's to report, not this hook's."""
    assert ctl.check_template_lock_ref(_write(tmp_path, config=config, lock=lock)) == []


@pytest.mark.parametrize(
    ("config", "lock"),
    [
        ('repository: "jebel-quant/rhiza"\nprofiles: [core]\n', _LOCK),
        (_CONFIG, "repo: jebel-quant/rhiza\n"),
        ('repository: "jebel-quant/rhiza"\nref: 1.15\n', _LOCK),
        ('repository: "jebel-quant/rhiza"\nref: "  "\n', _LOCK),
    ],
    ids=["config-no-ref", "lock-no-ref", "config-ref-not-string", "config-ref-blank"],
)
def test_missing_ref_passes(tmp_path: Path, config: str, lock: str) -> None:
    """Without a ref on both sides there is no release to compare."""
    assert ctl.check_template_lock_ref(_write(tmp_path, config=config, lock=lock)) == []


@pytest.mark.parametrize(
    ("config", "lock"),
    [
        (_CONFIG.replace("v1.15.0", "v1.16.0"), "ref: v1.15.0\n"),
        ("ref: v1.16.0\n", _LOCK),
    ],
    ids=["lock-without-repo", "config-without-repository"],
)
def test_missing_repository_skips_only_that_comparison(tmp_path: Path, config: str, lock: str) -> None:
    """A file that names no repository still has its ref compared."""
    _write(tmp_path, config=config, lock=lock)
    errors = ctl.check_template_lock_ref(tmp_path)
    assert len(errors) == 1
    assert "pins ref v1.16.0" in errors[0]


def test_this_repo_agrees() -> None:
    """rhiza-hooks' own pointer and lock name the same release — the hook dogfoods clean."""
    assert ctl.check_template_lock_ref(Path(__file__).resolve().parents[2]) == []


def test_main_passes(tmp_path: Path, monkeypatch, capsys) -> None:
    """Agreeing files exit 0 silently."""
    _write(tmp_path)
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    assert ctl.main([]) == 0
    assert capsys.readouterr().err == ""


def test_main_reports_and_fails(tmp_path: Path, monkeypatch, capsys) -> None:
    """A disagreement exits 1 and prints an ERROR: line."""
    _write(tmp_path, config=_CONFIG.replace("v1.15.0", "v1.16.0"))
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    assert ctl.main([".rhiza/template.yml"]) == 1
    assert "ERROR: .rhiza/template.yml pins ref v1.16.0" in capsys.readouterr().err


def test_module_executes_main(tmp_path: Path, monkeypatch) -> None:
    """Module execution calls main and exits with its return value."""
    _write(tmp_path)
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ctl.sys, "argv", ["check_template_lock_ref"])

    with patch("rhiza_hooks.check_template_lock_ref.sys.exit") as mock_exit:
        # The module is already imported (top-level test import), so runpy warns it was
        # "found in sys.modules ... prior to execution"; filter just that warning rather
        # than mutating sys.modules, which would break module identity for the tests above.
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message=r".*found in sys\.modules.*", category=RuntimeWarning)
            runpy.run_module("rhiza_hooks.check_template_lock_ref", run_name="__main__")
        mock_exit.assert_called_once_with(0)
