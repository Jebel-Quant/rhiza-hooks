"""Tests for the ``rhiza_hooks.check_workflow_names`` module."""

from __future__ import annotations

import json
import subprocess  # nosec B404
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st

from rhiza_hooks.check_workflow_names import _replace_name_lines, _run, check_file, main

if TYPE_CHECKING:
    from collections.abc import Callable


def test_correct_prefix_returns_true(tmp_path: Path) -> None:
    """File with correct (RHIZA) prefix returns True."""
    workflow = tmp_path / "workflow.yml"
    workflow.write_text('name: "(RHIZA) MY WORKFLOW"\non: push\n')

    assert check_file(str(workflow)) is True


def test_missing_prefix_updates_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """File without (RHIZA) prefix is rewritten exactly and the update is announced."""
    workflow = tmp_path / "workflow.yml"
    workflow.write_text("name: My Workflow\non: push\n")

    result = check_file(str(workflow))

    assert result is False
    # Exact file content pins the rewritten `name:` line (and that nothing else changed).
    assert workflow.read_text() == 'name: "(RHIZA) MY WORKFLOW"\non: push\n'
    # Exact stderr pins the "Updating ..." message: it accompanies a False return
    # (the hook fails so pre-commit re-stages), so it is a diagnostic, not output.
    assert capsys.readouterr().err == (f"Updating {workflow}: name 'My Workflow' -> '(RHIZA) MY WORKFLOW'\n")


@pytest.mark.parametrize("name", ["(rhiza) build", "(Rhiza) Build", "(RHIZA)BUILD", "(RHIZA)  build"])
def test_misspelled_prefix_is_not_doubled(tmp_path: Path, name: str) -> None:
    """A prefix in another casing or spacing is corrected, and the result is stable (#515)."""
    workflow = tmp_path / "workflow.yml"
    workflow.write_text(f'name: "{name}"\non: push\n')

    assert check_file(str(workflow)) is False
    assert workflow.read_text() == 'name: "(RHIZA) BUILD"\non: push\n'
    assert check_file(str(workflow)) is True


def test_name_after_a_nested_block_is_rewritten(tmp_path: Path) -> None:
    """The top-level name is found once the nested blocks before it have closed (#527)."""
    workflow = tmp_path / "workflow.yml"
    workflow.write_text("on:\n  push:\n    branches: [main]\nname: build\n")

    assert check_file(str(workflow)) is False
    assert workflow.read_text() == 'on:\n  push:\n    branches: [main]\nname: "(RHIZA) BUILD"\n'


def test_lf_line_endings_survive_the_rewrite(tmp_path: Path) -> None:
    r"""An LF workflow keeps LF endings on every line the rewrite did not touch.

    ``_rewrite_workflow_name`` pins ``newline=""`` on the write, so Python does not
    translate ``\n`` to ``os.linesep``. Without it, fixing one ``name:`` line reflows the
    entire file to CRLF on Windows — a one-line fix landing as a whole-file diff.

    Asserting on ``read_bytes`` is what makes that visible: ``read_text`` translates the
    endings back on the way in and would pass either way. The assertion can only fail on
    the Windows CI leg, since ``os.linesep`` is already ``\n`` here; the platform-
    independent half of this invariant lives in ``tests/meta/test_encoding_hygiene.py``,
    which rejects a text-mode write that omits ``newline=`` at all.
    """
    workflow = tmp_path / "workflow.yml"
    workflow.write_bytes(b"name: My Workflow\non: push\njobs:\n  build:\n    runs-on: ubuntu-latest\n")

    assert check_file(str(workflow)) is False

    assert workflow.read_bytes() == (
        b'name: "(RHIZA) MY WORKFLOW"\non: push\njobs:\n  build:\n    runs-on: ubuntu-latest\n'
    )


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (b"name: build\r\non: push\r\n", b'name: "(RHIZA) BUILD"\r\non: push\r\n'),
        (b"name: >\r\n  build\r\n  it\r\non: push\r\n", b'name: "(RHIZA) BUILD IT"\r\non: push\r\n'),
        (b"# note\r\nname: build\non: push\r\n", b'# note\r\nname: "(RHIZA) BUILD"\non: push\r\n'),
    ],
    ids=["plain", "folded", "mixed"],
)
def test_crlf_line_endings_survive_the_rewrite(tmp_path: Path, before: bytes, after: bytes) -> None:
    """Each line keeps its own ending when the name is rewritten (#501)."""
    workflow = tmp_path / "workflow.yml"
    workflow.write_bytes(before)

    assert check_file(str(workflow)) is False
    assert workflow.read_bytes() == after
    assert check_file(str(workflow)) is True


def test_missing_name_field_returns_false(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """File without name field returns False with the exact error message."""
    workflow = tmp_path / "workflow.yml"
    workflow.write_text("on: push\njobs:\n  test:\n    runs-on: ubuntu-latest\n")

    result = check_file(str(workflow))

    assert result is False
    assert capsys.readouterr().err == f"Error: {workflow} missing 'name' field.\n"


@pytest.mark.parametrize("name", ["123", "2024-01-01", "[a, b]", "0"])
def test_non_string_name_is_reported(tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str) -> None:
    """A name YAML does not read as a string is an error, and the file is left alone (#469)."""
    workflow = tmp_path / "workflow.yml"
    content = f"name: {name}\non: push\n"
    workflow.write_text(content, encoding="utf-8")

    assert check_file(str(workflow)) is False
    err = capsys.readouterr().err
    assert err.startswith(f"Error: {workflow} 'name' must be a string, got ")
    assert workflow.read_text(encoding="utf-8") == content


def test_invalid_yaml_returns_false(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Invalid YAML returns False with the exact error prefix."""
    workflow = tmp_path / "workflow.yml"
    workflow.write_text('name: "unterminated\non: push\n')

    result = check_file(str(workflow))

    assert result is False
    # startswith pins the leading literal so a wrapped/mutated message is rejected.
    assert capsys.readouterr().err.startswith(f"Error parsing YAML {workflow}: ")


@pytest.mark.parametrize("content", [b"name: caf\xe9\non: push\n", b'name: "\\UFFFFFFFF"\non: push\n'])
def test_undecodable_content_is_reported(tmp_path: Path, capsys: pytest.CaptureFixture[str], content: bytes) -> None:
    """Bytes that are not UTF-8 and overflowing escapes fail with a message, not a traceback (#483)."""
    workflow = tmp_path / "workflow.yml"
    workflow.write_bytes(content)

    assert main([str(workflow)]) == 1
    assert capsys.readouterr().err.startswith(f"Error parsing YAML {workflow}: ")
    assert workflow.read_bytes() == content


def test_unopenable_file_is_reported(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A path that cannot be opened fails with a message, and later files are still checked (#483)."""
    missing = tmp_path / "missing.yml"
    workflow = tmp_path / "workflow.yml"
    workflow.write_text("name: build\non: push\n", encoding="utf-8")

    assert main([str(missing), str(workflow)]) == 1
    err = capsys.readouterr().err
    assert err.startswith(f"Error reading {missing}: ")
    assert f"Updating {workflow}" in err


def test_anchored_name_is_reported_not_rewritten(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Rewriting an anchored name would leave its aliases undefined, so the file is untouched (#483)."""
    workflow = tmp_path / "workflow.yml"
    content = "name: &n build\nenv:\n  A: *n\n"
    workflow.write_text(content, encoding="utf-8")

    assert check_file(str(workflow)) is False
    err = capsys.readouterr().err
    assert str(workflow) in err
    assert "&n" in err
    assert "(RHIZA) BUILD" in err
    assert workflow.read_text(encoding="utf-8") == content


def test_anchored_name_already_correct_passes(tmp_path: Path) -> None:
    """An anchor is only a problem when the name needs rewriting."""
    workflow = tmp_path / "workflow.yml"
    workflow.write_text('name: &n "(RHIZA) BUILD"\nenv:\n  A: *n\n', encoding="utf-8")
    assert check_file(str(workflow)) is True


def test_first_line_not_name_is_preserved(tmp_path: Path) -> None:
    """Only the top-level `name:` line is rewritten; a leading non-name line is kept.

    Pins the `not replaced and line.startswith("name:")` conjunction: with `or` the
    first line would be overwritten regardless of its content.
    """
    workflow = tmp_path / "workflow.yml"
    workflow.write_text("on: push\nname: Foo\n")

    check_file(str(workflow))

    assert workflow.read_text() == 'on: push\nname: "(RHIZA) FOO"\n'


def test_only_first_name_line_replaced(tmp_path: Path) -> None:
    """Replacement stops after the first `name:` line.

    Pins `replaced = True`: if it were reset/falsy, a second `name:` line would be
    rewritten too. PyYAML keeps the last duplicate key, so the expected name is FOO.
    """
    workflow = tmp_path / "workflow.yml"
    workflow.write_text("name: Bar\nname: Foo\non: push\n")

    check_file(str(workflow))

    assert workflow.read_text() == 'name: "(RHIZA) FOO"\nname: Foo\non: push\n'


def test_empty_file_returns_true(tmp_path: Path) -> None:
    """Empty YAML file returns True (nothing to check)."""
    workflow = tmp_path / "workflow.yml"
    workflow.write_text("")

    assert check_file(str(workflow)) is True


def test_preserves_other_content(tmp_path: Path) -> None:
    """Updating name prefix preserves other file content."""
    original = """name: CI Pipeline
on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
"""
    workflow = tmp_path / "workflow.yml"
    workflow.write_text(original)

    check_file(str(workflow))

    content = workflow.read_text()
    # Check name was updated
    assert "(RHIZA) CI PIPELINE" in content
    # Check other content preserved
    assert "branches: [main]" in content
    assert "runs-on: ubuntu-latest" in content
    assert "actions/checkout@v4" in content


def test_quoted_name_with_prefix(tmp_path: Path) -> None:
    """File with quoted name containing prefix returns True."""
    workflow = tmp_path / "workflow.yml"
    workflow.write_text('name: "(RHIZA) TEST"\non: push\n')

    assert check_file(str(workflow)) is True


def test_unquoted_name_with_prefix(tmp_path: Path) -> None:
    """File with unquoted name containing prefix returns True."""
    workflow = tmp_path / "workflow.yml"
    workflow.write_text("name: (RHIZA) TEST\non: push\n")

    assert check_file(str(workflow)) is True


def test_block_scalar_name_is_collapsed(tmp_path: Path) -> None:
    """A folded/block-scalar top-level name is collapsed to one quoted line.

    The indented and blank continuation lines of the scalar are dropped
    rather than left behind as orphan text that would corrupt the YAML.
    """
    workflow = tmp_path / "workflow.yml"
    workflow.write_text("name: >\n  My\n\n  Workflow\non: push\n")

    result = check_file(str(workflow))

    assert result is False
    assert workflow.read_text() == 'name: "(RHIZA) MY WORKFLOW"\non: push\n'


def test_literal_block_scalar_name_is_collapsed(tmp_path: Path) -> None:
    """A literal (`|`) block-scalar name is collapsed to one quoted line."""
    workflow = tmp_path / "workflow.yml"
    workflow.write_text("name: |\n  My\n  Workflow\non: push\n")

    result = check_file(str(workflow))

    assert result is False
    assert workflow.read_text() == 'name: "(RHIZA) MY WORKFLOW"\non: push\n'


@pytest.mark.parametrize("style", ["|", ">"])
def test_block_scalar_name_keeps_lf_line_endings(tmp_path: Path, style: str) -> None:
    """The line break put back after a block scalar is the file's own (#531).

    Compared as bytes, because ``read_text`` would turn a stray CRLF back into LF.
    """
    workflow = tmp_path / "workflow.yml"
    workflow.write_bytes(f"name: {style}\n  My\n  Workflow\non: push\n".encode())

    assert check_file(str(workflow)) is False
    assert workflow.read_bytes() == b'name: "(RHIZA) MY WORKFLOW"\non: push\n'


def test_chomped_folded_block_scalar_name_is_collapsed(tmp_path: Path) -> None:
    """A folded block scalar with a chomping indicator (`>-`) is collapsed too.

    Pins the block-indicator detection to the leading character (`[:1]`): a
    naive two-char check would miss `>-`/`|-` and leave orphan scalar lines.
    """
    workflow = tmp_path / "workflow.yml"
    workflow.write_text("name: >-\n  My\n  Workflow\non: push\n")

    result = check_file(str(workflow))

    assert result is False
    assert workflow.read_text() == 'name: "(RHIZA) MY WORKFLOW"\non: push\n'


def test_block_scalar_name_running_to_end_of_file_is_collapsed(tmp_path: Path) -> None:
    """A block-scalar name whose continuation lines run to EOF is collapsed.

    Pins the block-continuation count when no flush-left line ends the
    scalar: every trailing line is dropped and only the rewritten name remains.
    """
    workflow = tmp_path / "workflow.yml"
    workflow.write_text("name: |\n  My\n  Workflow\n")

    result = check_file(str(workflow))

    assert result is False
    assert workflow.read_text() == 'name: "(RHIZA) MY WORKFLOW"\n'


@pytest.mark.parametrize(
    ("original", "expected_name", "expected_text"),
    [
        ("name: 'Build \"fast\"'\n", '(RHIZA) BUILD "FAST"', 'name: "(RHIZA) BUILD \\"FAST\\""\n'),
        ("name: 'a\\d'\n", "(RHIZA) A\\D", 'name: "(RHIZA) A\\\\D"\n'),
        ("name: build\n  and test\n", "(RHIZA) BUILD AND TEST", 'name: "(RHIZA) BUILD AND TEST"\n'),
        ('name: "build\n  and test"\n', "(RHIZA) BUILD AND TEST", 'name: "(RHIZA) BUILD AND TEST"\n'),
        ('"name": build\n', "(RHIZA) BUILD", '"name": "(RHIZA) BUILD"\n'),
        ("name: build  # why\n\n", "(RHIZA) BUILD", 'name: "(RHIZA) BUILD"  # why\n\n'),
    ],
    ids=["double-quotes", "backslash", "multi-line-plain", "multi-line-quoted", "quoted-key", "comment"],
)
def test_rewrite_yields_valid_yaml_and_converges(
    tmp_path: Path, original: str, expected_name: str, expected_text: str
) -> None:
    """Odd but valid ``name`` spellings are rewritten correctly, and a second run passes (#465)."""
    workflow = tmp_path / "workflow.yml"
    workflow.write_text(original + "env:\n  A: b\n", encoding="utf-8")

    assert check_file(str(workflow)) is False

    content = workflow.read_text(encoding="utf-8")
    assert content == expected_text + "env:\n  A: b\n"
    assert yaml.safe_load(content) == {"name": expected_name, "env": {"A": "b"}}
    assert check_file(str(workflow)) is True


@given(st.text(st.characters(categories=["L", "N", "P", "S", "Zs"]), min_size=1))
def test_property_any_name_converges(name: str) -> None:
    """Whatever the name contains, one rewrite gives valid YAML that the next run accepts."""
    with tempfile.TemporaryDirectory() as directory:
        workflow = Path(directory) / "workflow.yml"
        workflow.write_text(f"name: {json.dumps(name, ensure_ascii=False)}\nenv: {{A: b}}\n", encoding="utf-8")

        check_file(str(workflow))

        assert yaml.safe_load(workflow.read_text(encoding="utf-8"))["env"] == {"A": "b"}
        assert check_file(str(workflow)) is True


def test_name_with_special_characters(tmp_path: Path) -> None:
    """Name with special characters is handled correctly."""
    workflow = tmp_path / "workflow.yml"
    workflow.write_text("name: Build & Deploy\non: push\n")

    check_file(str(workflow))

    content = workflow.read_text()
    assert "(RHIZA) BUILD & DEPLOY" in content


def test_job_and_step_names_are_not_rewritten(tmp_path: Path) -> None:
    """Indented job/step `name:` keys are preserved; only the top-level name changes."""
    workflow = tmp_path / "workflow.yml"
    workflow.write_text(
        "name: ci\non: push\njobs:\n  build:\n    name: Build Job\n    steps:\n      - name: Checkout\n"
    )

    result = check_file(str(workflow))

    assert result is False
    assert workflow.read_text() == (
        'name: "(RHIZA) CI"\non: push\njobs:\n  build:\n    name: Build Job\n    steps:\n      - name: Checkout\n'
    )


def test_missing_top_level_name_with_job_names(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A workflow with no top-level name (only job names) errors and is left untouched."""
    workflow = tmp_path / "workflow.yml"
    original = "on: push\njobs:\n  build:\n    name: Build Job\n    runs-on: ubuntu-latest\n"
    workflow.write_text(original)

    result = check_file(str(workflow))

    assert result is False
    assert capsys.readouterr().err == f"Error: {workflow} missing 'name' field.\n"
    # The job-level name is not mistaken for the workflow name and the file is unchanged.
    assert workflow.read_text() == original


def test_already_correct_with_nested_names_is_noop(tmp_path: Path) -> None:
    """A correct top-level name returns True and the file is left byte-for-byte unchanged."""
    workflow = tmp_path / "workflow.yml"
    original = 'name: "(RHIZA) CI"\non: push\njobs:\n  build:\n    name: Build Job\n'
    workflow.write_text(original)

    result = check_file(str(workflow))

    assert result is True
    assert workflow.read_text() == original


def test_no_top_level_name_returns_lines_unchanged() -> None:
    """With no top-level ``name:`` line, the lines are returned unchanged.

    Defensive path: ``_rewrite_workflow_name`` is normally only reached once a
    top-level name is known to exist, but the transformation must be a no-op
    when the root mapping has no ``name`` key.
    """
    lines = ["on: push\n", "jobs:\n", "  build:\n", "    name: Nested\n"]

    assert _replace_name_lines(lines, "(RHIZA) X") == lines


def test_main_all_valid_returns_zero(tmp_path: Path) -> None:
    """Returns 0 when all files are valid."""
    w1 = tmp_path / "workflow1.yml"
    w1.write_text('name: "(RHIZA) TEST1"\non: push\n')
    w2 = tmp_path / "workflow2.yml"
    w2.write_text('name: "(RHIZA) TEST2"\non: push\n')

    result = main([str(w1), str(w2)])
    assert result == 0


def test_main_invalid_returns_one(tmp_path: Path) -> None:
    """Returns 1 when a file needs updating.

    ``main`` returns the exit code rather than raising ``SystemExit``, so a
    caller can act on the result; :func:`_run` is what turns it into a process
    exit status.
    """
    workflow = tmp_path / "workflow.yml"
    workflow.write_text("name: Test Workflow\non: push\n")

    assert main([str(workflow)]) == 1


def test_main_no_files_returns_zero() -> None:
    """Returns 0 when no files provided."""
    result = main([])
    assert result == 0


def test_main_mixed_files(tmp_path: Path) -> None:
    """Returns 1 when at least one file needs updating."""
    w1 = tmp_path / "workflow1.yml"
    w1.write_text('name: "(RHIZA) VALID"\non: push\n')
    w2 = tmp_path / "workflow2.yml"
    w2.write_text("name: Invalid Name\non: push\n")

    assert main([str(w1), str(w2)]) == 1


def test_run_delegates_to_main_and_exits() -> None:
    """_run() calls main() and threads its return value into sys.exit.

    _run() looks up the module-level ``main`` at call time, so patching
    ``rhiza_hooks.check_workflow_names.main`` intercepts the delegation
    directly (no runpy fresh-namespace indirection, which cannot see it).
    """
    from unittest.mock import patch

    with (
        patch("rhiza_hooks.check_workflow_names.main", return_value=7) as mock_main,
        patch("sys.exit") as mock_exit,
    ):
        _run()

    mock_main.assert_called_once_with()
    mock_exit.assert_called_once_with(7)


def test_valid_workflow(mock_project: Callable[[dict[str, str]], Path]) -> None:
    """Test with valid workflow file."""
    project = mock_project({".github/workflows/test.yml": 'name: "(RHIZA) TEST WORKFLOW"\non: push\n'})

    result = subprocess.run(  # nosec B603
        [sys.executable, "-m", "rhiza_hooks.check_workflow_names", str(project / ".github/workflows/test.yml")],
        capture_output=True,
        text=True,
        check=False,
    )
    # Should pass or return 0
    assert result.returncode == 0, f"stdout: {result.stdout}, stderr: {result.stderr}"


def test_missing_prefix(mock_project: Callable[[dict[str, str]], Path]) -> None:
    """Test with workflow missing (RHIZA) prefix."""
    project = mock_project({".github/workflows/test.yml": 'name: "Test Workflow"\non: push\n'})

    result = subprocess.run(  # nosec B603
        [sys.executable, "-m", "rhiza_hooks.check_workflow_names", str(project / ".github/workflows/test.yml")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1


def test_check_workflow_names_on_project(project_root: Path, tmp_path: Path) -> None:
    """Test check-rhiza-workflow-names on actual project workflows."""
    workflows_dir = project_root / ".github/workflows"
    if not workflows_dir.exists():
        pytest.skip("No .github/workflows directory")

    workflows = list(workflows_dir.glob("*.yml")) + list(workflows_dir.glob("*.yaml"))
    if not workflows:
        pytest.skip("No workflow files found")

    # Copy each workflow into tmp_path before invoking the checker.
    #
    # `check_file` REWRITES a non-conforming name in place, and this test passes
    # paths straight to it — so run against the real .github/workflows/ and
    # `make test` silently edits the working tree. That stayed invisible while
    # every workflow was a template-owned rhiza_*.yml already carrying the
    # "(RHIZA) " prefix (the rewrite was a no-op), and only surfaced on adding a
    # repo-owned workflow, which `make test` renamed to "(RHIZA) ..." behind the
    # developer's back. The hook itself has no filename guard by design — the
    # `files: ^\.github/workflows/rhiza_.*\.ya?ml$` pattern in
    # .pre-commit-config.yaml is what scopes it, and this test bypassed that.
    #
    # Copying keeps the intent (exercise the checker against real-world workflow
    # content and assert it does not crash) without the side effect.
    for workflow in workflows:
        scratch = tmp_path / workflow.name
        scratch.write_bytes(workflow.read_bytes())
        result = subprocess.run(  # nosec B603
            [sys.executable, "-m", "rhiza_hooks.check_workflow_names", str(scratch)],
            capture_output=True,
            text=True,
            check=False,
        )
        # Script should complete (may return 0 or 1 if it needs to update)
        assert result.returncode in (0, 1), f"Workflow {workflow.name} crashed: {result.stderr}"


def test_module_is_importable() -> None:
    """Test that the module is importable."""
    result = subprocess.run(  # nosec B603
        [sys.executable, "-c", "import rhiza_hooks.check_workflow_names"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"Failed to import rhiza_hooks.check_workflow_names: {result.stderr}"


def test_module_has_main_function() -> None:
    """Test that the module has a main function."""
    result = subprocess.run(  # nosec B603
        [
            sys.executable,
            "-c",
            "import rhiza_hooks.check_workflow_names; assert hasattr(rhiza_hooks.check_workflow_names, 'main')",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, "Module rhiza_hooks.check_workflow_names has no main function"


def test_module_handles_nonexistent_directory(tmp_path: Path) -> None:
    """Test that the module handles nonexistent directories gracefully."""
    result = subprocess.run(  # nosec B603
        [sys.executable, "-m", "rhiza_hooks.check_workflow_names"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    # Scripts should not crash
    assert result.returncode in (0, 1)


def test_module_python_importable() -> None:
    """Test that the module is importable."""
    result = subprocess.run(  # nosec B603
        [sys.executable, "-c", "import rhiza_hooks.check_workflow_names"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"Failed to import rhiza_hooks.check_workflow_names: {result.stderr}"
