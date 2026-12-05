#!/usr/bin/env python3
"""Check that ``.rhiza/template.yml`` and ``.rhiza/template.lock`` name the same release.

``template.yml`` says which template release a repo *should* be on; ``template.lock``
records which one it was *actually* synced to. A correct update ends with both naming
the same release. What leaves them apart is a hand bump of ``ref:`` that is never
followed by a sync: the repo then claims a template version it does not have — the
README badge reads the pointer, while every managed file is still at the old release.

**Why the hook triggers on the lock only.** ``/rhiza:update`` commits the ``ref:`` bump
on its own and rewrites the lock in the *next* commit (the sync refuses a dirty tree), so
for one commit the two disagree by design. A ``template.yml`` trigger blocked exactly that
commit. Keyed on the lock, a ref-only commit passes, the sync commit is checked, and an
unsynced hand bump still fails wherever the hooks run over every file — CI and
``make fmt`` — since the lock exists there and this hook reads both files regardless.

Nothing else catches it: ``check-rhiza-config`` reads the pointer alone and
``check-managed-files`` the lock alone. This hook compares the two.

Only the release pointer is compared — the ref and the template repository. Profiles,
templates, ``exclude:`` and the lock's ``sha`` are deliberately left alone. Parse and
schema problems are ``check-rhiza-config``'s to report, so a file that is missing,
malformed or carries no ref passes here rather than being reported twice. A repo with a
pointer but no lock has never been synced — the state ``/rhiza:init`` leaves behind — and
passes too.

Exit codes:
  0 - the pointer and the lock agree, or there is nothing to compare
  1 - the ref or the repository disagree
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from rhiza_hooks._config_schema import normalize_config
from rhiza_hooks._repo import find_repo_root
from rhiza_hooks._yaml import YamlFailure, load_yaml_mapping

CONFIG_PATH = Path(".rhiza") / "template.yml"
LOCK_PATH = Path(".rhiza") / "template.lock"

_FIX = "run /rhiza:update or rhiza sync"


def _text(mapping: dict[Any, Any], key: str) -> str | None:
    """Return ``mapping[key]`` as a non-empty string, or None.

    A value that is absent, blank or not a string counts as missing: its shape is
    ``check-rhiza-config``'s concern, not this hook's.

    >>> _text({"ref": "v1.15.0"}, "ref")
    'v1.15.0'
    >>> _text({"ref": 1.15}, "ref") is None
    True
    >>> _text({}, "ref") is None
    True
    """
    value = mapping.get(key)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _load(path: Path) -> dict[Any, Any] | None:
    """Load a YAML mapping, or None when it is missing or unreadable."""
    data = load_yaml_mapping(path)
    return None if isinstance(data, YamlFailure) else data


def check_template_lock_ref(repo_root: Path) -> list[str]:
    """Compare the pointer in ``template.yml`` with the release recorded in ``template.lock``.

    Args:
        repo_root: Root directory of the repository.

    Returns:
        List of error messages (empty when the two agree or cannot be compared).
    """
    config = _load(repo_root / CONFIG_PATH)
    lock = _load(repo_root / LOCK_PATH)
    if config is None or lock is None:
        return []

    pointer = normalize_config(config)
    config_ref = _text(pointer, "template-branch")
    lock_ref = _text(lock, "ref")
    if config_ref is None or lock_ref is None:
        return []

    errors: list[str] = []
    if config_ref != lock_ref:
        errors.append(f"{CONFIG_PATH} pins ref {config_ref} but {LOCK_PATH} was synced at {lock_ref} — {_FIX}")

    config_repo = _text(pointer, "template-repository")
    lock_repo = _text(lock, "repo")
    if config_repo is not None and lock_repo is not None and config_repo.lower() != lock_repo.lower():
        errors.append(
            f"{CONFIG_PATH} points at repository {config_repo} but {LOCK_PATH} was synced from {lock_repo} — {_FIX}"
        )
    return errors


def main(argv: list[str] | None = None) -> int:
    """Run the hook and return a process exit code."""
    parser = argparse.ArgumentParser(description="Check .rhiza/template.yml and .rhiza/template.lock name one release")
    parser.add_argument(
        "filenames",
        nargs="*",
        help="Filenames (ignored, checks the repo's .rhiza/template.yml and .rhiza/template.lock)",
    )
    parser.parse_args(argv)

    errors = check_template_lock_ref(find_repo_root())

    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
