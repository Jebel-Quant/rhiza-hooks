#!/usr/bin/env python3
"""Check that .rhiza/template.yml is valid and well-formed."""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rhiza_hooks._cli import report_errors
from rhiza_hooks._config_schema import KEY_ALIASES, REQUIRED_KEYS, VALID_KEYS, normalize_config
from rhiza_hooks._yaml import YamlError, YamlFailure, load_yaml_mapping

# The two spellings the sync hands to ``git clone`` verbatim, and the name it looks up on
# the forge. A name has at least two parts; GitLab's nested groups give it more.
_URL = re.compile(r"\S+://\S+")
_LOCAL_PATH = re.compile(r"\.{0,2}[/\\]|[A-Za-z]:")
_FORGE_NAME = re.compile(r"[^\s/]+(/[^\s/]+)+")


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


def _written_names(raw_config: dict[str, Any]) -> dict[str, str]:
    """Map each canonical key to the spelling the file uses, so errors can quote it.

    >>> _written_names({"repository": "o/r", "template-branch": "v1"})
    {'template-repository': 'repository', 'template-branch': 'template-branch'}

    When a file holds both spellings the last one wins, as it does in
    :func:`_config_schema.normalize_config`, so the name matches the value checked:

    >>> _written_names({"templates": ["legal"], "profiles": []})
    {'templates': 'profiles'}
    """
    return {KEY_ALIASES.get(key, key): key for key in raw_config}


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


def _validate_template_repository(config: dict[str, Any], name: str) -> list[str]:
    """Validate the template-repository field, reporting it as *name*."""
    errors = []
    if "template-repository" in config:
        repo = config["template-repository"]
        if not isinstance(repo, str):
            errors.append(f"{name} must be a string")
        elif not _is_repository(repo):
            errors.append(f"{name} should be in 'owner/repo' format, got: {repo}")
    return errors


@dataclass(frozen=True)
class _FieldRule:
    """Declarative rule for a presence-conditional field.

    When the field is present its value must be an instance of one of ``types``,
    otherwise ``type_error`` is reported. If ``empty_error`` is set, a falsy value
    (empty list, empty string) or a blank string is rejected with that message. ``exclude`` permits
    ``None`` by including ``type(None)`` in its ``types``.

    Both messages leave out the key, which is reported as the file spells it.
    """

    key: str
    types: tuple[type, ...]
    type_error: str
    empty_error: str | None = None


# Per-field rules sharing the "optional, type-checked, optionally non-empty" shape.
# template-repository is validated separately because it needs an owner/repo format check.
_FIELD_RULES: tuple[_FieldRule, ...] = (
    _FieldRule("template-branch", (str,), "must be a string", "cannot be empty"),
    _FieldRule("include", (list,), "must be a list", "list cannot be empty"),
    _FieldRule("templates", (list,), "must be a list", "list cannot be empty"),
    _FieldRule("exclude", (list, type(None)), "must be a list or null"),
    # Type-checked but not enumerated: see the note on OPTIONAL_KEYS in _config_schema.
    # This catches `language: [go]` and an empty value; it does not police the spelling,
    # because this package is pinned and upstream may add a layer at any time.
    _FieldRule("language", (str,), "must be a string", "cannot be empty"),
)

# Every key holding a list, as written in the file.
_LIST_KEYS = ("include", "exclude", "templates", "profiles")


def _validate_field(config: dict[str, Any], rule: _FieldRule, name: str) -> list[str]:
    """Validate a single field, reported as *name*, against its rule (a no-op when the field is absent)."""
    if rule.key not in config:
        return []
    value = config[rule.key]
    if not isinstance(value, rule.types):
        return [f"{name} {rule.type_error}"]
    if rule.empty_error is not None and (not value or (isinstance(value, str) and not value.strip())):
        return [f"{name} {rule.empty_error}"]
    return []


def _validate_list_entries(config: dict[str, Any]) -> list[str]:
    """Report every list entry that is not a non-blank string.

    Runs on the raw config, because normalization keeps only one of ``templates`` and
    ``profiles`` while the sync reads both. A value that is not a list is left to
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

    # Normalize aliases for subsequent validation
    config = normalize_config(raw_config)
    names = _written_names(raw_config)

    # Validate all aspects
    errors.extend(_validate_required_keys(config))
    errors.extend(_validate_include_or_templates(config))
    errors.extend(_validate_template_repository(config, names.get("template-repository", "template-repository")))
    for rule in _FIELD_RULES:
        errors.extend(_validate_field(config, rule, names.get(rule.key, rule.key)))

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
