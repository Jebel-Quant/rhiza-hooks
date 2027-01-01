#!/usr/bin/env python3
"""Check that .rhiza/template.yml is valid and well-formed."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

from rhiza_hooks._cli import report_errors
from rhiza_hooks._config_schema import KEY_ALIASES, REQUIRED_KEYS, VALID_KEYS, FieldRule, normalize_config
from rhiza_hooks._yaml import YamlError, YamlFailure, load_yaml_mapping

# The two spellings the sync hands to ``git clone`` verbatim, and the name it looks up on
# the forge. A name has at least two parts; GitLab's nested groups give it more.
_URL = re.compile(r"\S+://\S+")
_LOCAL_PATH = re.compile(r"\.{0,2}[/\\]|[A-Za-z]:")
_FORGE_NAME = re.compile(r"[^\s/]+(/[^\s/]+)+")

# What GitHub accepts as the name of a secret; it keeps names starting with GITHUB_ for itself.
_SECRET_NAME = re.compile(r"(?!GITHUB_)[A-Z_][A-Z0-9_]*", re.IGNORECASE | re.ASCII)


def _load_config(filepath: Path) -> dict[str, Any] | list[str]:
    """Load configuration from YAML file.

    Returns:
        Config dict on success, or list of error messages on failure
    """
    result = load_yaml_mapping(filepath)
    if not isinstance(result, YamlFailure):
        return result

    messages = {
        YamlError.NOT_FOUND: f"File not found: {filepath}",
        YamlError.INVALID: f"Invalid YAML: {result.detail}",
        YamlError.UNREADABLE: f"Cannot read file: {result.detail}",
        YamlError.EMPTY: "Configuration file is empty",
        YamlError.NOT_MAPPING: "Configuration must be a YAML mapping",
    }
    return [messages[result.kind]]


def _spellings(raw_config: dict[str, Any], canonical: str) -> list[str]:
    """Return the keys in the file that spell the setting *canonical*, in file order.

    Values are checked under these keys rather than after normalization, which keeps only
    the last spelling: the sync reads ``profiles`` and ``templates`` both, so neither may
    hide the other. It also lets an error quote the key as written.

    >>> _spellings({"profiles": ["github-project"], "ref": "v1", "templates": ["legal"]}, "templates")
    ['profiles', 'templates']
    >>> _spellings({"ref": "v1"}, "template-repository")
    []
    """
    return [key for key in raw_config if KEY_ALIASES.get(key, key) == canonical]


def _validate_required_keys(config: dict[str, Any]) -> list[str]:
    """Validate required keys are present.

    >>> _validate_required_keys({"template-repository": "jebel-quant/rhiza", "template-branch": "v1.3.3"})
    []
    >>> _validate_required_keys({"template-repository": "jebel-quant/rhiza"})
    ['Missing required key: template-branch (or ref)']

    Aliases are resolved before this runs (see :func:`_config_schema.normalize_config`),
    so a config spelling the key ``ref:`` reaches here already canonical.
    """
    aliases = {canonical: alias for alias, canonical in KEY_ALIASES.items()}
    return [
        f"Missing required key: {key} (or {aliases[key]})"
        for key in sorted(REQUIRED_KEYS)  # a set, whose own order varies between runs
        if key not in config
    ]


def _validate_unknown_keys(config: dict[str, Any]) -> list[str]:
    """Check for unknown keys.

    >>> _validate_unknown_keys({"template-repository": "o/r", "template-branch": "v1"})
    []
    >>> _validate_unknown_keys({"template-repository": "o/r", "tempalte-branch": "v1"})
    ['Unknown key: tempalte-branch']

    Alias spellings are accepted here as well as canonical ones, so validation
    does not depend on having normalized first:

    >>> _validate_unknown_keys({"repository": "o/r", "ref": "v1", "profiles": ["core"]})
    []
    """
    errors = []
    # Accept both canonical keys and their aliases
    all_valid_keys = VALID_KEYS | set(KEY_ALIASES.keys())
    for key in config:
        if key not in all_valid_keys:
            errors.append(f"Unknown key: {key}")
    return errors


def _validate_include_or_templates(config: dict[str, Any]) -> list[str]:
    """Ensure at least one of 'include', 'templates' or its alias 'profiles' is present."""
    if "include" not in config and "templates" not in config:
        return ["At least one of 'include', 'templates' or 'profiles' must be present"]
    return []


def _validate_alias_conflicts(config: dict[str, Any]) -> list[str]:
    """Report every setting written under both its alias and its canonical name.

    Only one of the two can win, so this has to run on the raw config, before
    normalization silently drops the other.

    ``profiles`` is exempt. It shares the validation of ``templates``, which is why it is
    in :data:`KEY_ALIASES`, but the sync reads the two separately and merges them:

    >>> _validate_alias_conflicts({"profiles": ["github-project"], "templates": ["legal"]})
    []

    >>> _validate_alias_conflicts({"repository": "o/r", "template-repository": "a/b"})
    ["Both 'repository' and 'template-repository' are set; they are the same setting, so keep one"]
    >>> _validate_alias_conflicts({"repository": "o/r", "template-branch": "v1"})
    []
    """
    return [
        f"Both '{alias}' and '{canonical}' are set; they are the same setting, so keep one"
        for alias, canonical in KEY_ALIASES.items()
        if alias != "profiles" and alias in config and canonical in config
    ]


def _is_repository(value: str) -> bool:
    """Whether *value* is a template repository the sync could clone.

    >>> [_is_repository(v) for v in ("owner/repo", "group/subgroup/repo")]
    [True, True]
    >>> [_is_repository(v) for v in ("https://github.com/owner/repo", "../template", "C:/dev/template")]
    [True, True, True]

    A part that is empty or holds whitespace names nothing:

    >>> [_is_repository(v) for v in ("repo", "/", "owner/", "owner//repo", "own er/repo")]
    [False, False, False, False, False]
    """
    if "://" in value:
        return _URL.fullmatch(value) is not None
    if _LOCAL_PATH.match(value):
        # Spaces are legal in a path, so only a bare root is refused.
        return value.strip("/\\ ") != ""
    return _FORGE_NAME.fullmatch(value) is not None


def _validate_template_repository(name: str, value: Any) -> list[str]:
    """Validate the value of the template-repository field, reporting it as *name*."""
    if not isinstance(value, str):
        return [f"{name} must be a string"]
    if not _is_repository(value):
        return [f"{name} should be in 'owner/repo' format, got: {value}"]
    return []


# Per-field rules sharing the "optional, type-checked, optionally non-empty" shape.
# template-repository is validated separately because it needs an owner/repo format check.
_FIELD_RULES: tuple[FieldRule, ...] = (
    FieldRule("template-branch", (str,), "must be a string", "cannot be empty"),
    FieldRule("include", (list,), "must be a list", "list cannot be empty"),
    FieldRule("templates", (list,), "must be a list", "list cannot be empty"),
    FieldRule("exclude", (list, type(None)), "must be a list or null"),
    # Type-checked but not enumerated: see the note on OPTIONAL_KEYS in _config_schema.
    # This catches `language: [go]` and an empty value; it does not police the spelling,
    # because this package is pinned and upstream may add a layer at any time.
    FieldRule("language", (str,), "must be a string", "cannot be empty"),
    FieldRule("template-host", (str,), "must be a string", "cannot be empty"),
    FieldRule("template-bundles-path", (str,), "must be a string", "cannot be empty"),
)

# Every key holding a list, as written in the file.
_LIST_KEYS = ("include", "exclude", "templates", "profiles")


def _validate_field(name: str, value: Any, rule: FieldRule) -> list[str]:
    """Validate the value of a single field against its rule, reporting it as *name*."""
    if not isinstance(value, rule.types):
        return [f"{name} {rule.type_error}"]
    if rule.empty_error is not None and (not value or (isinstance(value, str) and not value.strip())):
        return [f"{name} {rule.empty_error}"]
    return []


def _validate_list_entries(config: dict[str, Any]) -> list[str]:
    """Report every list entry that is not a non-blank string.

    Runs on the raw config for the reason given in :func:`_spellings`. A value that is not a list is left to
    :func:`_validate_field`.

    >>> _validate_list_entries({"include": ["Makefile", 1], "profiles": [" "]})
    ['include entries must be non-empty strings, got: 1', "profiles entries must be non-empty strings, got: ' '"]
    >>> _validate_list_entries({"templates": ["core"], "exclude": None})
    []
    """
    return [
        f"{key} entries must be non-empty strings, got: {entry!r}"
        for key in _LIST_KEYS
        if isinstance(config.get(key), list)
        for entry in config[key]
        if not isinstance(entry, str) or not entry.strip()
    ]


def _validate_name_mapping(value: Any) -> list[str]:
    """Report every name in the ``secrets`` mapping that can't be the name of a secret.

    The sync writes these names into workflow files. Whether the template reads a secret
    called that is for the sync to say, since this hook doesn't know the template.

    What is not a name may be a secret's value, pasted by mistake, and hooks run in CI with
    public logs. So an error gives the position of the entry and never quotes it.

    >>> _validate_name_mapping({"RHIZA_SETUP_CREDENTIALS": "MOSEK_LICENSE"})
    []
    >>> _validate_name_mapping({"RHIZA_SETUP_CREDENTIALS": "MOSEK-LICENSE"})
    ['secrets entry 1: your name is not a valid GitHub secret name']
    >>> _validate_name_mapping({"GITHUB_TOKEN": "MINE"})
    ["secrets entry 1: the template's name is not a valid GitHub secret name"]
    >>> _validate_name_mapping(["MOSEK_LICENSE"])
    ["secrets must map the template's secret names to your own"]
    """
    if value is None:
        return []
    if not isinstance(value, dict):
        return ["secrets must map the template's secret names to your own"]
    return [
        f"secrets entry {position}: {side} name is not a valid GitHub secret name"
        for position, pair in enumerate(value.items(), start=1)
        for side, name in zip(("the template's", "your"), pair, strict=True)
        if not isinstance(name, str) or not _SECRET_NAME.fullmatch(name)
    ]


def validate_rhiza_config(filepath: Path) -> list[str]:
    """Validate a rhiza configuration file.

    Args:
        filepath: Path to the .rhiza/template.yml file

    Returns:
        List of error messages (empty if valid)
    """
    # Load configuration
    raw_config = _load_config(filepath)
    if isinstance(raw_config, list):
        return raw_config

    # Validate the keys as written on raw config (before normalization)
    errors = []
    errors.extend(_validate_unknown_keys(raw_config))
    errors.extend(_validate_alias_conflicts(raw_config))
    errors.extend(_validate_list_entries(raw_config))
    errors.extend(_validate_name_mapping(raw_config.get("secrets")))

    # Presence does not depend on the spelling, so check it with aliases resolved
    config = normalize_config(raw_config)
    errors.extend(_validate_required_keys(config))
    errors.extend(_validate_include_or_templates(config))

    # Validate the value under every spelling in the file
    for key in _spellings(raw_config, "template-repository"):
        errors.extend(_validate_template_repository(key, raw_config[key]))
    for rule in _FIELD_RULES:
        for key in _spellings(raw_config, rule.key):
            errors.extend(_validate_field(key, raw_config[key], rule))

    return errors


def main(argv: list[str] | None = None) -> int:
    """Main entry point for the hook."""
    parser = argparse.ArgumentParser(description="Validate .rhiza/template.yml configuration")
    parser.add_argument(
        "filenames",
        nargs="*",
        help="Filenames to check",
    )
    args = parser.parse_args(argv)

    return report_errors(
        f"{filename}: {error}" for filename in args.filenames for error in validate_rhiza_config(Path(filename))
    )


if __name__ == "__main__":
    sys.exit(main())
