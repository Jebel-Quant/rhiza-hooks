"""Tests for the ``rhiza_hooks.check_rhiza_task_config`` module."""

from __future__ import annotations

import runpy
import warnings
from pathlib import Path
from unittest.mock import patch

import pytest

from rhiza_hooks import check_rhiza_task_config as crt


def _write(root: Path, name: str, body: str) -> Path:
    """Write ``name`` under ``root`` and return ``root``."""
    (root / name).write_text(body, encoding="utf-8")
    return root


def test_known_settings_pass(tmp_path: Path) -> None:
    """Hyphenated and underscored spellings of real settings are both accepted."""
    _write(tmp_path, "pyproject.toml", "[tool.rhiza-task]\ncoverage-fail-under = 100\ntest_timeout = 30\n")
    assert crt.check_rhiza_task_config(tmp_path) == []


def test_typo_fails_with_suggestion(tmp_path: Path) -> None:
    """The issue's reproducer: a typo that would silently leave the gate at 90."""
    _write(tmp_path, "pyproject.toml", "[tool.rhiza-task]\ncoverage-fail-undr = 100\n")
    assert crt.check_rhiza_task_config(tmp_path) == [
        "pyproject.toml: [tool.rhiza-task] coverage-fail-undr is not a rhiza-task setting "
        "(did you mean coverage-fail-under?)"
    ]


def test_suggestion_keeps_underscore_style(tmp_path: Path) -> None:
    """An underscored key gets an underscored suggestion."""
    _write(tmp_path, "pyproject.toml", "[tool.rhiza-task]\ncoverage_fail_undr = 100\n")
    assert "(did you mean coverage_fail_under?)" in crt.check_rhiza_task_config(tmp_path)[0]


def test_unknown_key_without_close_match_has_no_hint(tmp_path: Path) -> None:
    """No suggestion is invented when nothing is close."""
    _write(tmp_path, "pyproject.toml", '[tool.rhiza-task]\nzzz = "x"\n')
    assert crt.check_rhiza_task_config(tmp_path) == [
        "pyproject.toml: [tool.rhiza-task] zzz is not a rhiza-task setting"
    ]


def test_table_valued_key_fails(tmp_path: Path) -> None:
    """The CLI drops table values too, even under a known name."""
    _write(tmp_path, "pyproject.toml", "[tool.rhiza-task]\nstrict = true\n[tool.rhiza-task.layers]\npython = true\n")
    assert crt.check_rhiza_task_config(tmp_path) == [
        "pyproject.toml: [tool.rhiza-task] layers is a table, which rhiza-task ignores — give it a plain value instead"
    ]


def test_cargo_toml_is_checked(tmp_path: Path) -> None:
    """``[tool.rhiza-task]`` in Cargo.toml is read by the CLI, so it is checked too."""
    _write(tmp_path, "Cargo.toml", '[package]\nname = "x"\n[tool.rhiza-task]\ncargo-flag = "--all"\n')
    assert crt.check_rhiza_task_config(tmp_path) == [
        "Cargo.toml: [tool.rhiza-task] cargo-flag is not a rhiza-task setting (did you mean cargo-flags?)"
    ]


def test_rhiza_toml_top_level_is_checked(tmp_path: Path) -> None:
    """Without a table, rhiza.toml's settings sit at the top level."""
    _write(tmp_path, "rhiza.toml", 'go-flags = "-v"\ngo-test-flag = "-race"\n')
    assert crt.check_rhiza_task_config(tmp_path) == [
        "rhiza.toml: top level go-test-flag is not a rhiza-task setting (did you mean go-test-flags?)"
    ]


def test_rhiza_toml_table_wins_over_top_level(tmp_path: Path) -> None:
    """A non-empty ``[tool.rhiza-task]`` in rhiza.toml is what the CLI reads."""
    _write(tmp_path, "rhiza.toml", "[tool.rhiza-task]\ncomplexity-max = 10\n")
    assert crt.check_rhiza_task_config(tmp_path) == []


def test_rhiza_toml_empty_table_falls_back_to_top_level(tmp_path: Path) -> None:
    """``table or data``: an empty table sends the CLI to the top level, whose ``tool`` it drops."""
    _write(tmp_path, "rhiza.toml", "[tool.rhiza-task]\n")
    assert crt.check_rhiza_task_config(tmp_path) == [
        "rhiza.toml: top level tool is a table, which rhiza-task ignores — give it a plain value instead"
    ]


def test_every_file_is_reported(tmp_path: Path) -> None:
    """Findings from all three files are collected, in a stable order."""
    _write(tmp_path, "pyproject.toml", "[tool.rhiza-task]\nbad-one = 1\n")
    _write(tmp_path, "Cargo.toml", "[tool.rhiza-task]\nbad-two = 2\n")
    _write(tmp_path, "rhiza.toml", "bad-three = 3\n")
    errors = crt.check_rhiza_task_config(tmp_path)
    assert [e.split(":")[0] for e in errors] == ["pyproject.toml", "Cargo.toml", "rhiza.toml"]


def test_bandit_version_is_known(tmp_path: Path) -> None:
    """rhiza-task 1.15.0's ``bandit-version`` passes without ``--allow`` (#449)."""
    _write(tmp_path, "pyproject.toml", '[tool.rhiza-task]\nbandit-version = "1.8.6"\n')
    assert crt.check_rhiza_task_config(tmp_path) == []


def test_allow_accepts_a_newer_setting(tmp_path: Path) -> None:
    """``--allow`` lets a key the static list does not know yet through, in either spelling."""
    _write(tmp_path, "pyproject.toml", "[tool.rhiza-task]\nnew-setting = 1\n")
    assert crt.check_rhiza_task_config(tmp_path, allow=["new_setting"]) == []
    assert crt.check_rhiza_task_config(tmp_path, allow=["new-setting"]) == []


@pytest.mark.parametrize(
    "body",
    [
        '[project]\nname = "x"\n',
        "[tool.ruff]\nline-length = 120\n",
        "[tool.rhiza-task]\n",
        '[tool]\nrhiza-task = "not a table"\n',
        'tool = "not a table"\n',
        "[tool.rhiza-task\n",
    ],
    ids=["no-tool", "other-tool", "empty-table", "table-not-mapping", "tool-not-mapping", "malformed"],
)
def test_manifest_without_settings_passes(tmp_path: Path, body: str) -> None:
    """A manifest carrying no settings table, or one that does not parse, passes."""
    assert crt.check_rhiza_task_config(_write(tmp_path, "pyproject.toml", body)) == []


def test_empty_rhiza_toml_passes(tmp_path: Path) -> None:
    """An empty rhiza.toml has nothing to check."""
    assert crt.check_rhiza_task_config(_write(tmp_path, "rhiza.toml", "")) == []


def test_no_files_pass(tmp_path: Path) -> None:
    """A repo with none of the three files passes."""
    assert crt.check_rhiza_task_config(tmp_path) == []


def test_this_repo_passes() -> None:
    """rhiza-hooks' own [tool.rhiza-task] table uses only real settings — the hook dogfoods clean."""
    assert crt.check_rhiza_task_config(Path(__file__).resolve().parents[2]) == []


def test_main_passes(tmp_path: Path, monkeypatch, capsys) -> None:
    """Known settings exit 0 silently."""
    _write(tmp_path, "pyproject.toml", "[tool.rhiza-task]\nstrict = true\n")
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    assert crt.main([]) == 0
    assert capsys.readouterr().err == ""


def test_main_reports_and_fails(tmp_path: Path, monkeypatch, capsys) -> None:
    """An unknown key exits 1 and prints an ERROR: line."""
    _write(tmp_path, "pyproject.toml", "[tool.rhiza-task]\ncoverage-fail-undr = 100\n")
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    assert crt.main(["pyproject.toml"]) == 1
    assert "ERROR: pyproject.toml: [tool.rhiza-task] coverage-fail-undr" in capsys.readouterr().err


def test_main_allow_flag(tmp_path: Path, monkeypatch) -> None:
    """``--allow`` is threaded through to the check, and repeatable."""
    _write(tmp_path, "pyproject.toml", "[tool.rhiza-task]\nnew-one = 1\nnew-two = 2\n")
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    assert crt.main([]) == 1
    assert crt.main(["--allow", "new-one", "--allow", "new-two"]) == 0


def test_module_executes_main(tmp_path: Path, monkeypatch) -> None:
    """Module execution calls main and exits with its return value."""
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(crt.sys, "argv", ["check_rhiza_task_config"])

    with patch("rhiza_hooks.check_rhiza_task_config.sys.exit") as mock_exit:
        # The module is already imported (top-level test import), so runpy warns it was
        # "found in sys.modules ... prior to execution"; filter just that warning rather
        # than mutating sys.modules, which would break module identity for the tests above.
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message=r".*found in sys\.modules.*", category=RuntimeWarning)
            runpy.run_module("rhiza_hooks.check_rhiza_task_config", run_name="__main__")
        mock_exit.assert_called_once_with(0)
