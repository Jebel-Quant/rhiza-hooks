"""Tests for the check_rhiza_config hook (unit, integration and property-based)."""

from __future__ import annotations

import json
import subprocess  # nosec B404
import sys
from pathlib import Path
from textwrap import dedent
from typing import TYPE_CHECKING

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rhiza_hooks._config_schema import KEY_ALIASES, VALID_KEYS
from rhiza_hooks.check_rhiza_config import (
    main,
    validate_rhiza_config,
)

if TYPE_CHECKING:
    from collections.abc import Callable


@pytest.fixture
def temp_config(tmp_path: Path):
    """Create a temporary config file."""

    def _create(content: str) -> Path:
        """Write the dedented content to a template.yml and return its path."""
        config_file = tmp_path / "template.yml"
        config_file.write_text(dedent(content))
        return config_file

    return _create


# --------------------------------------------------------------------------- #
# validate_rhiza_config (flattened from TestValidateRhizaConfig)
# --------------------------------------------------------------------------- #
def test_validate_rhiza_config_valid_config(temp_config):
    """Test that a valid config passes validation."""
    config = temp_config("""
        template-repository: owner/repo
        template-branch: main
        include:
          - .github
          - Makefile
    """)
    errors = validate_rhiza_config(config)
    assert errors == []


def test_valid_config_with_exclude(temp_config):
    """Test that a valid config with exclude passes validation."""
    config = temp_config("""
        template-repository: owner/repo
        template-branch: main
        include:
          - .github
        exclude:
          - .github/workflows/custom.yml
    """)
    errors = validate_rhiza_config(config)
    assert errors == []


@pytest.mark.parametrize("value", ["[]", "null"])
def test_exclude_may_be_empty(temp_config, value):
    """Excluding nothing is valid, unlike an empty list of what to sync."""
    config = temp_config(f"""
        template-repository: owner/repo
        template-branch: main
        include:
          - .github
        exclude: {value}
    """)
    assert validate_rhiza_config(config) == []


def test_valid_config_without_include(temp_config):
    """Test that a valid config without include but with templates passes validation."""
    config = temp_config("""
        template-repository: owner/repo
        template-branch: main
        templates:
          - template1
    """)
    errors = validate_rhiza_config(config)
    assert errors == []


def test_valid_config_with_templates(temp_config):
    """Test that a valid config with templates key passes validation."""
    config = temp_config("""
        template-repository: owner/repo
        template-branch: main
        templates:
          - template1
          - template2
    """)
    errors = validate_rhiza_config(config)
    assert errors == []


def test_missing_include_and_templates(temp_config):
    """Test that missing both include and templates is reported."""
    config = temp_config("""
        template-repository: owner/repo
        template-branch: main
    """)
    errors = validate_rhiza_config(config)
    assert errors == ["At least one of 'include', 'templates' or 'profiles' must be present"]


def test_missing_required_keys(temp_config):
    """Test that missing required keys are reported."""
    config = temp_config("""
        template-branch: main
        include:
          - Makefile
    """)
    errors = validate_rhiza_config(config)
    assert "Missing required key: template-repository (or repository)" in errors
    # With include present, should not have the "include or templates" error
    assert "At least one of 'include', 'templates' or 'profiles' must be present" not in errors


def test_missing_required_keys_are_reported_in_a_stable_order(temp_config):
    """Both missing keys are reported alphabetically, not in set order (#504)."""
    config = temp_config("""
        include:
          - Makefile
    """)
    assert validate_rhiza_config(config) == [
        "Missing required key: template-branch (or ref)",
        "Missing required key: template-repository (or repository)",
    ]


def test_missing_template_branch(temp_config):
    """A config without template-branch is reported and skips branch validation."""
    config = temp_config("""
        template-repository: owner/repo
        include:
          - Makefile
    """)
    errors = validate_rhiza_config(config)
    assert any("Missing required key: template-branch" in e for e in errors)
    # The branch-format checks are skipped, so no "must be a string"/"cannot be empty".
    assert not any("template-branch must be" in e or "template-branch cannot" in e for e in errors)


def test_invalid_repository_format(temp_config):
    """Test that invalid repository format is reported."""
    config = temp_config("""
        template-repository: invalid-format
        template-branch: main
        include:
          - Makefile
    """)
    errors = validate_rhiza_config(config)
    assert errors == ["template-repository should be in 'owner/repo' format, got: invalid-format"]


def _repository_errors(tmp_path: Path, repository: str) -> list[str]:
    """Validate an otherwise correct config whose template-repository is *repository*."""
    config = tmp_path / "template.yml"
    config.write_text(
        f"template-repository: {json.dumps(repository)}\ntemplate-branch: main\ntemplates: [core]\n",
        encoding="utf-8",
    )
    return validate_rhiza_config(config)


@pytest.mark.parametrize(
    "repository",
    [
        "owner/repo",
        "group/subgroup/repo",
        "https://github.com/owner/repo",
        "file:///srv/template",
        "/srv/my template",
        "./template",
        "../template",
        "C:/dev/template",
        "C:\\dev\\template",
        "..\\template",
    ],
)
def test_repository_the_sync_accepts_passes(tmp_path: Path, repository: str) -> None:
    """Every form the sync can clone is valid, not just owner/repo (#488)."""
    assert _repository_errors(tmp_path, repository) == []


@pytest.mark.parametrize(
    "repository",
    ["", "/", "//", "a/", "a/ ", " /b", "a//b", "a/b/", "a b/c", "a/b ", "https://", "https://github.com/a b"],
)
def test_repository_with_an_empty_or_blank_part_is_reported(tmp_path: Path, repository: str) -> None:
    """A value naming no repository is an error even when it contains a slash (#488)."""
    assert _repository_errors(tmp_path, repository) == [
        f"template-repository should be in 'owner/repo' format, got: {repository}"
    ]


@pytest.mark.parametrize(
    ("alias", "canonical", "value"),
    [
        ("repository", "template-repository", "owner/repo"),
        ("ref", "template-branch", "main"),
    ],
)
def test_alias_beside_its_canonical_key_is_reported(tmp_path: Path, alias: str, canonical: str, value: str) -> None:
    """Setting one thing under two names is an error naming both (#488)."""
    settings = {"template-repository": "owner/repo", "template-branch": "main", "templates": "[core]", alias: value}
    config = tmp_path / "template.yml"
    config.write_text("".join(f"{key}: {val}\n" for key, val in settings.items()), encoding="utf-8")
    assert validate_rhiza_config(config) == [
        f"Both '{alias}' and '{canonical}' are set; they are the same setting, so keep one"
    ]


def test_profiles_beside_templates_is_valid(temp_config):
    """The sync merges profiles and templates, so a config may set both."""
    config = temp_config("""
        repository: owner/repo
        ref: main
        profiles:
          - github-project
        templates:
          - legal
    """)
    assert validate_rhiza_config(config) == []


def test_empty_include(temp_config):
    """Test that empty include list is reported with the exact message."""
    config = temp_config("""
        template-repository: owner/repo
        template-branch: main
        include: []
    """)
    errors = validate_rhiza_config(config)
    assert errors == ["include list cannot be empty"]


@pytest.mark.parametrize("language", ["go", "rust", "python"])
def test_the_pointer_rhiza_init_writes_for_a_non_python_repo_is_valid(temp_config, language):
    """The exact pointer `/rhiza:init` writes, verbatim, must validate (#330).

    This is the regression: `language:` was in neither the canonical nor the alias set,
    so it fell through to the unknown-key error and every Rust and Go repo rhiza
    scaffolded was born failing `make fmt` — and with it `make all` and its own
    pre-commit hook — on the very first run. Python pointers omit the key, which is
    why it went unnoticed. Written with the alias spellings the plugin emits, so this
    fails if alias handling and the new key ever stop composing.
    """
    config = temp_config(f"""
        repository: "jebel-quant/rhiza"
        ref: "v1.3.0"
        language: {language}

        profiles:
          - {language}-local
    """)
    assert validate_rhiza_config(config) == []


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("[go]", "language must be a string"),
        ('""', "language cannot be empty"),
        ('"  "', "language cannot be empty"),
    ],
)
def test_language_is_type_checked_but_not_enumerated(temp_config, value, expected):
    """A malformed value is reported; an unrecognised *spelling* deliberately is not.

    rhiza pins a rhiza-hooks version, so enumerating {python, rust, go} here would make
    adding a language layer upstream break every repo still on an older pin — which is
    the failure this key already caused once. So `language: zig` passes: policing the
    value is the consumer's job, and being wrong about it costs more than it saves.
    """
    config = temp_config(f"""
        template-repository: owner/repo
        template-branch: main
        templates:
          - core
        language: {value}
    """)
    assert validate_rhiza_config(config) == [expected]


def test_the_pointer_rhiza_init_writes_for_a_gitlab_template_is_valid(temp_config):
    """A pointer to a template on GitLab validates, as does a custom bundles path (#556)."""
    config = temp_config("""
        repository: "group/rhiza"
        ref: "v1.18.1"
        template-host: gitlab
        template-bundles-path: config/bundles.yml

        profiles:
          - gitlab-project
    """)
    assert validate_rhiza_config(config) == []


@pytest.mark.parametrize("key", ["template-host", "template-bundles-path"])
@pytest.mark.parametrize(
    ("value", "problem"),
    [
        ("[gitlab]", "must be a string"),
        ("null", "must be a string"),
        ('""', "cannot be empty"),
        ('"  "', "cannot be empty"),
    ],
)
def test_malformed_template_location_is_reported(temp_config, key, value, problem):
    """Both keys that say where the template is must be non-empty strings (#556)."""
    config = temp_config(f"""
        repository: owner/repo
        ref: main
        profiles:
          - core
        {key}: {value}
    """)
    assert validate_rhiza_config(config) == [f"{key} {problem}"]


def test_an_unrecognised_template_host_is_accepted(temp_config):
    """The host is not enumerated, so supporting another forge needs no hooks release (#556)."""
    config = temp_config("""
        repository: owner/repo
        ref: main
        profiles:
          - core
        template-host: codeberg
    """)
    assert validate_rhiza_config(config) == []


def test_an_unrecognised_language_spelling_is_accepted(temp_config):
    """The other half of the pin argument: a future layer must not need a hooks release."""
    config = temp_config("""
        template-repository: owner/repo
        template-branch: main
        templates:
          - core
        language: zig
    """)
    assert validate_rhiza_config(config) == []


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("{RHIZA_SETUP_CREDENTIALS: MOSEK_LICENSE, GH_PAT: my_token}", []),
        ("null", []),
        ("[MOSEK_LICENSE]", ["secrets must map the template's secret names to your own"]),
        ("{A: B-C}", ["secrets entry 1: your name is not a valid GitHub secret name"]),
        ("{A: B, C: 1}", ["secrets entry 2: your name is not a valid GitHub secret name"]),
        (
            "{1A: github_token}",
            [
                "secrets entry 1: the template's name is not a valid GitHub secret name",
                "secrets entry 1: your name is not a valid GitHub secret name",
            ],
        ),
        ('{A: "B }} ${{ secrets.C"}', ["secrets entry 1: your name is not a valid GitHub secret name"]),
        ('{A: "B\\n"}', ["secrets entry 1: your name is not a valid GitHub secret name"]),
        # U+017F, which matches S when case is ignored beyond ASCII.
        ('{A: "MO\\u017FEK"}', ["secrets entry 1: your name is not a valid GitHub secret name"]),
    ],
)
def test_secrets_hold_only_secret_names(temp_config, value, expected):
    """The sync writes these names into workflow files, so nothing else may pass (rhiza#2112)."""
    config = temp_config(f"""
        repository: owner/repo
        ref: main
        profiles:
          - github-project
        secrets: {value}
    """)
    assert validate_rhiza_config(config) == expected


@pytest.mark.parametrize("mapping", ["{GH_PAT: hunter2-value}", "{hunter2-value: GH_PAT}"])
def test_a_secret_pasted_as_a_name_is_not_printed(temp_config, capsys, mapping):
    """A value pasted where a name belongs must not reach the CI log."""
    config = temp_config(f"""
        repository: owner/repo
        ref: main
        profiles:
          - github-project
        secrets: {mapping}
    """)
    assert main([str(config)]) == 1
    captured = capsys.readouterr()
    assert "secrets entry 1" in captured.err
    assert "hunter2" not in captured.out + captured.err


def test_unknown_key(temp_config):
    """Test that unknown keys are reported with the exact message."""
    config = temp_config("""
        template-repository: owner/repo
        template-branch: main
        include:
          - Makefile
        unknown-key: value
    """)
    errors = validate_rhiza_config(config)
    assert errors == ["Unknown key: unknown-key"]


def test_empty_file(temp_config):
    """Test that empty file is reported with the exact message."""
    config = temp_config("")
    errors = validate_rhiza_config(config)
    assert errors == ["Configuration file is empty"]


def test_file_not_found(tmp_path: Path):
    """Test that missing file is reported with the exact message."""
    missing = tmp_path / "nonexistent.yml"
    errors = validate_rhiza_config(missing)
    assert errors == [f"File not found: {missing}"]


def test_directory_is_reported_as_unreadable(tmp_path: Path):
    """A directory where the config should be is an error message, not a traceback (#469)."""
    errors = validate_rhiza_config(tmp_path)
    assert len(errors) == 1
    assert errors[0].startswith("Cannot read file: ")


def test_invalid_yaml(temp_config):
    """Test that invalid YAML is reported with the exact prefix."""
    config = temp_config("invalid: yaml: syntax:")
    errors = validate_rhiza_config(config)
    assert len(errors) == 1
    # startswith pins the leading literal; the {e} tail is parser-defined.
    assert errors[0].startswith("Invalid YAML: ")


def test_non_dict_config(temp_config):
    """Test that non-dict config is reported with the exact message."""
    config = temp_config("- item1\n- item2")
    errors = validate_rhiza_config(config)
    assert errors == ["Configuration must be a YAML mapping"]


def test_template_repository_not_string(temp_config):
    """Test that non-string template-repository is reported with the exact message."""
    config = temp_config("""
        template-repository: 123
        template-branch: main
        include:
          - Makefile
    """)
    errors = validate_rhiza_config(config)
    assert errors == ["template-repository must be a string"]


def test_template_branch_not_string(temp_config):
    """Test that non-string template-branch is reported with the exact message."""
    config = temp_config("""
        template-repository: owner/repo
        template-branch: 123
        include:
          - Makefile
    """)
    errors = validate_rhiza_config(config)
    assert errors == ["template-branch must be a string"]


@pytest.mark.parametrize("key", ["ref", "template-branch"])
def test_blank_template_branch(temp_config, key):
    """A ref made of spaces names nothing, so it counts as empty (#516)."""
    config = temp_config(f"""
        template-repository: owner/repo
        {key}: "  "
        include:
          - Makefile
    """)
    assert validate_rhiza_config(config) == [f"{key} cannot be empty"]


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("ref", '""', "cannot be empty"),
        ("ref", "1", "must be a string"),
        ("repository", "1", "must be a string"),
        ("repository", "x", "should be in 'owner/repo' format, got: x"),
        ("profiles", "x", "must be a list"),
        ("profiles", "[]", "list cannot be empty"),
    ],
)
def test_errors_name_the_setting_as_written(temp_config, key, value, message):
    """A setting is reported under the spelling in the file, alias or canonical (#534)."""
    canonical = {"ref": "template-branch", "repository": "template-repository", "profiles": "templates"}
    valid = {"repository": "owner/repo", "ref": "main", "profiles": "[core]"}

    aliases = valid | {key: value}
    config = temp_config("\n".join(f"{k}: {v}" for k, v in aliases.items()))
    assert validate_rhiza_config(config) == [f"{key} {message}"]

    config = temp_config("\n".join(f"{canonical[k]}: {v}" for k, v in aliases.items()))
    assert validate_rhiza_config(config) == [f"{canonical[key]} {message}"]


@pytest.mark.parametrize("order", [("profiles", "templates"), ("templates", "profiles")])
@pytest.mark.parametrize("wrong", ["profiles", "templates"])
@pytest.mark.parametrize(("value", "message"), [("core", "must be a list"), ("[]", "list cannot be empty")])
def test_profiles_and_templates_are_each_checked(temp_config, order, wrong, value, message):
    """Neither list hides a mistake in the other, whichever comes first (#536)."""
    lists = "\n".join(f"{key}: {value if key == wrong else '[legal]'}" for key in order)
    config = temp_config(f"repository: owner/repo\nref: main\n{lists}")
    assert validate_rhiza_config(config) == [f"{wrong} {message}"]


def test_mistakes_in_both_profiles_and_templates_are_reported(temp_config):
    """Each list is reported under its own name when both are wrong (#536)."""
    config = temp_config("""
        repository: owner/repo
        ref: main
        profiles: github-project
        templates: []
    """)
    assert validate_rhiza_config(config) == ["profiles must be a list", "templates list cannot be empty"]


@pytest.mark.parametrize("key", ["include", "exclude", "templates", "profiles"])
@pytest.mark.parametrize(("entry", "shown"), [("1", "1"), ("null", "None"), ('" "', "' '"), ("[core]", "['core']")])
def test_list_entry_that_is_not_text(temp_config, key, entry, shown):
    """Each entry must be a non-blank string, and the error names the key as written (#516)."""
    other = "include" if key == "exclude" else "exclude"
    config = temp_config(f"""
        template-repository: owner/repo
        template-branch: main
        {other}: [Makefile]
        {key}: [core, {entry}]
    """)
    assert validate_rhiza_config(config) == [f"{key} entries must be non-empty strings, got: {shown}"]


def test_profiles_entries_are_checked_next_to_templates(temp_config):
    """The sync reads both lists, so neither may hide the other's bad entry (#516)."""
    config = temp_config("""
        template-repository: owner/repo
        template-branch: main
        profiles: [1]
        templates: [legal]
    """)
    assert validate_rhiza_config(config) == ["profiles entries must be non-empty strings, got: 1"]


def test_empty_template_branch(temp_config):
    """Test that empty template-branch is reported with the exact message."""
    config = temp_config("""
        template-repository: owner/repo
        template-branch: ""
        include:
          - Makefile
    """)
    errors = validate_rhiza_config(config)
    assert errors == ["template-branch cannot be empty"]


def test_include_not_list(temp_config):
    """Test that non-list include is reported with the exact message."""
    config = temp_config("""
        template-repository: owner/repo
        template-branch: main
        include: just-a-string
    """)
    errors = validate_rhiza_config(config)
    assert errors == ["include must be a list"]


def test_exclude_not_list(temp_config):
    """Test that non-list exclude is reported with the exact message."""
    config = temp_config("""
        template-repository: owner/repo
        template-branch: main
        include:
          - Makefile
        exclude: just-a-string
    """)
    errors = validate_rhiza_config(config)
    assert errors == ["exclude must be a list or null"]


def test_templates_not_list(temp_config):
    """Test that non-list templates is reported with the exact message."""
    config = temp_config("""
        template-repository: owner/repo
        template-branch: main
        templates: just-a-string
    """)
    errors = validate_rhiza_config(config)
    assert errors == ["templates must be a list"]


def test_empty_templates(temp_config):
    """Test that empty templates list is reported with the exact message."""
    config = temp_config("""
        template-repository: owner/repo
        template-branch: main
        templates: []
    """)
    errors = validate_rhiza_config(config)
    assert errors == ["templates list cannot be empty"]


def test_alias_repository_accepted(temp_config):
    """Test that 'repository' alias is accepted for 'template-repository'."""
    config = temp_config("""
        repository: owner/repo
        template-branch: main
        include:
          - Makefile
    """)
    errors = validate_rhiza_config(config)
    assert errors == []


def test_alias_ref_accepted(temp_config):
    """Test that 'ref' alias is accepted for 'template-branch'."""
    config = temp_config("""
        template-repository: owner/repo
        ref: main
        include:
          - Makefile
    """)
    errors = validate_rhiza_config(config)
    assert errors == []


def test_both_aliases_accepted(temp_config):
    """Test that both aliases work together."""
    config = temp_config("""
        repository: owner/repo
        ref: main
        templates:
          - core
    """)
    errors = validate_rhiza_config(config)
    assert errors == []


def test_profiles_alias_accepted(temp_config):
    """Test that 'profiles' alias is accepted for 'templates'."""
    config = temp_config("""
        template-repository: owner/repo
        template-branch: main
        profiles:
          - core
          - github
    """)
    errors = validate_rhiza_config(config)
    assert errors == []


def test_alias_with_invalid_format(temp_config):
    """Test that validation still works with aliases."""
    config = temp_config("""
        repository: invalid-format
        ref: main
        include:
          - Makefile
    """)
    errors = validate_rhiza_config(config)
    assert any("owner/repo" in e for e in errors)


def test_mixed_canonical_and_alias(temp_config):
    """Test that mixing canonical and alias names works."""
    config = temp_config("""
        repository: owner/repo
        template-branch: main
        include:
          - Makefile
    """)
    errors = validate_rhiza_config(config)
    assert errors == []


def test_profiles_alias_not_list(temp_config):
    """Test that 'profiles' alias still validates list type."""
    config = temp_config("""
        template-repository: owner/repo
        template-branch: main
        profiles: core
    """)
    errors = validate_rhiza_config(config)
    assert errors == ["profiles must be a list"]


# --------------------------------------------------------------------------- #
# main (flattened from TestMain)
# --------------------------------------------------------------------------- #
def test_main_valid_config(temp_config) -> None:
    """Main returns 0 for valid config."""
    config = temp_config("""
        template-repository: owner/repo
        template-branch: main
        include:
          - Makefile
    """)
    result = main([str(config)])
    assert result == 0


def test_main_invalid_config(temp_config, capsys: pytest.CaptureFixture[str]) -> None:
    """Main returns 1 for invalid config and prints each error with its file."""
    config = temp_config("invalid")
    result = main([str(config)])
    assert result == 1
    captured = capsys.readouterr()
    # Exact stderr pins the "ERROR: {filename}: {error}" line; stdout stays clean.
    assert captured.err == f"ERROR: {config}: Configuration must be a YAML mapping\n"
    assert captured.out == ""


def test_main_no_files() -> None:
    """Main returns 0 when no files provided."""
    result = main([])
    assert result == 0


def test_help_text(capsys: pytest.CaptureFixture[str]) -> None:
    """--help renders the exact argparse description and option help strings."""
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])
    assert exc_info.value.code == 0
    out = capsys.readouterr().out
    assert "XX" not in out  # no placeholder literal leaked into the rendered help
    assert "Validate .rhiza/template.yml configuration" in out
    assert "Filenames to check" in out


# --------------------------------------------------------------------------- #
# Module execution (flattened from TestModuleExecution)
# --------------------------------------------------------------------------- #
def test_module_executes_main() -> None:
    """Module execution calls main and exits with its return value."""
    import runpy
    import warnings
    from unittest.mock import patch

    with (
        patch("rhiza_hooks.check_rhiza_config.sys.argv", ["check_rhiza_config"]),
        patch("rhiza_hooks.check_rhiza_config.sys.exit") as mock_exit,
    ):
        # The module is already imported (top-level test import), so runpy warns
        # it was "found in sys.modules ... prior to execution"; filter just that
        # warning rather than mutating sys.modules, which would break module
        # identity for other tests that monkeypatch this module.
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message=r".*found in sys\.modules.*", category=RuntimeWarning)
            runpy.run_module("rhiza_hooks.check_rhiza_config", run_name="__main__")
        mock_exit.assert_called_once_with(0)


# --------------------------------------------------------------------------- #
# Subprocess integration (from test_scripts.py TestCheckRhizaConfig)
# --------------------------------------------------------------------------- #
def test_check_rhiza_config_valid_config(mock_project: Callable[[dict[str, str]], Path]) -> None:
    """Test with valid rhiza config."""
    config = """
tools:
  commands: []
bundles: []
"""
    project = mock_project({".rhiza/rhiza.yml": config})

    result = subprocess.run(  # nosec B603
        [sys.executable, "-m", "rhiza_hooks.check_rhiza_config"],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0


def test_invalid_config(mock_project: Callable[[dict[str, str]], Path]) -> None:
    """Test with missing rhiza config file."""
    # Create project without config file to test missing config handling
    project = mock_project({"dummy.txt": "test"})

    result = subprocess.run(  # nosec B603
        [sys.executable, "-m", "rhiza_hooks.check_rhiza_config"],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    # Script may pass (skip) or fail depending on whether config is required
    # Just verify it runs without crashing
    assert result.returncode in (0, 1)


def test_check_rhiza_config_on_project(project_root: Path) -> None:
    """Test check-rhiza-config on actual project."""
    result = subprocess.run(  # nosec B603
        [sys.executable, "-m", "rhiza_hooks.check_rhiza_config"],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=False,
    )
    # Project should have valid config
    assert result.returncode == 0


# --------------------------------------------------------------------------- #
# Generic subprocess checks (hard-coded to rhiza_hooks.check_rhiza_config)
# --------------------------------------------------------------------------- #
def test_module_is_importable() -> None:
    """Test that the module is importable."""
    result = subprocess.run(  # nosec B603
        [sys.executable, "-c", "import rhiza_hooks.check_rhiza_config"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"Failed to import rhiza_hooks.check_rhiza_config: {result.stderr}"


def test_module_has_main_function() -> None:
    """Test that the module has a main function."""
    result = subprocess.run(  # nosec B603
        [
            sys.executable,
            "-c",
            "import rhiza_hooks.check_rhiza_config; assert hasattr(rhiza_hooks.check_rhiza_config, 'main')",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, "Module rhiza_hooks.check_rhiza_config has no main function"


def test_module_handles_nonexistent_directory(tmp_path: Path) -> None:
    """Test that the module handles a directory with no config gracefully."""
    result = subprocess.run(  # nosec B603
        [sys.executable, "-m", "rhiza_hooks.check_rhiza_config"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    # Script should not crash
    assert result.returncode in (0, 1)


def test_module_python_importable() -> None:
    """Test that the module is importable via -c."""
    result = subprocess.run(  # nosec B603
        [sys.executable, "-c", "import rhiza_hooks.check_rhiza_config"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"Failed to import rhiza_hooks.check_rhiza_config: {result.stderr}"


# --------------------------------------------------------------------------- #
# Property: the order of the settings never matters (#539)
# --------------------------------------------------------------------------- #
_settings = st.dictionaries(
    st.sampled_from(sorted(VALID_KEYS | set(KEY_ALIASES) | {"unknown"})),
    st.sampled_from(["owner/repo", "v1.0.0", " ", 1, None, [], ["legal"], [1], {"a": 1}]),
    max_size=8,
)


@settings(max_examples=300, deadline=None)
@given(data=st.data(), config=_settings)
def test_property_order_of_settings_does_not_matter(tmp_path_factory, data, config):
    """Reordering ``template.yml`` never changes which errors are reported.

    #536 broke this: of ``profiles`` and ``templates``, only the last was checked.
    """
    reordered = dict(data.draw(st.permutations(list(config.items()))))
    path = tmp_path_factory.getbasetemp() / "template.yml"
    reports = []
    for settings_in_order in (config, reordered):
        path.write_text(json.dumps(settings_in_order), encoding="utf-8")
        reports.append(sorted(validate_rhiza_config(path)))
    assert reports[0] == reports[1]
