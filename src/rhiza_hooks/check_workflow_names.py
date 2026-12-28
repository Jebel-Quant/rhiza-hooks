#!/usr/bin/env python3
"""Script to ensure GitHub Actions workflows have the (RHIZA) prefix.

This hook checks that all rhiza workflow files have their 'name' field
properly formatted with the (RHIZA) prefix in uppercase. If not, it
automatically updates the file.

Migrated from: https://github.com/Jebel-Quant/rhiza/.rhiza/scripts/check_workflow_names.py
"""

from __future__ import annotations

import json
import re
import sys

import yaml

# The prefix in any casing, with or without a space after it.
_PREFIX = re.compile(r"\s*\(RHIZA\)\s*", re.IGNORECASE)


def _expected_name(name: str) -> str:
    r"""Return the canonical ``(RHIZA) <UPPERCASE>`` form of a workflow name.

    >>> _expected_name("My Workflow")
    '(RHIZA) MY WORKFLOW'

    Already-canonical input is left alone, which is what makes the hook safe to
    run repeatedly:

    >>> _expected_name("(RHIZA) MY WORKFLOW")
    '(RHIZA) MY WORKFLOW'

    A prefix in another casing, or with no space after it, is replaced rather than doubled:

    >>> _expected_name("(rhiza) build"), _expected_name("(RHIZA)BUILD")
    ('(RHIZA) BUILD', '(RHIZA) BUILD')

    A folded or block YAML scalar reaches this function with embedded newlines;
    they collapse so the rewritten ``name:`` stays a single line:

    >>> _expected_name("build\n  and  test\n")
    '(RHIZA) BUILD AND TEST'
    """
    # Remove prefix if present to verify the rest of the string
    match = _PREFIX.match(name)
    clean_name = name[match.end() :] if match else name
    # Collapse any internal/trailing whitespace (e.g. from a folded/block YAML
    # scalar, where PyYAML yields newlines) so the rewrite is a single line.
    clean_name = " ".join(clean_name.split())
    return f"(RHIZA) {clean_name.upper()}"


def _find_name_value(text: str) -> yaml.Event | None:
    """Return the parser event for the value of the top-level ``name`` key.

    The event carries the exact start and end of the value, however it is written
    (plain, quoted or block scalar, on one line or several). Only keys of the root
    mapping are considered, so job- and step-level ``name:`` keys never match. The
    first match wins; None means there is no top-level ``name``.
    """
    depth = 0
    key: yaml.Event | None = None
    for event in yaml.parse(text, Loader=yaml.SafeLoader):
        if isinstance(event, yaml.CollectionEndEvent):
            depth -= 1
        elif depth == 1 and isinstance(event, yaml.NodeEvent):
            # Children of the root mapping alternate between keys and values.
            if key is None:
                key = event
            elif isinstance(key, yaml.ScalarEvent) and key.value == "name":
                return event
            else:
                key = None
        if isinstance(event, yaml.CollectionStartEvent):
            depth += 1
    return None


def _replace_name_lines(lines: list[str], expected_name: str) -> list[str]:
    r"""Return ``lines`` with the top-level ``name`` set to ``expected_name``.

    Exactly the old value is replaced, including any continuation lines, so
    everything else in the file (comments among it) is kept. The new value is written
    as a JSON string, which is also a valid double-quoted YAML scalar, so quotes and
    backslashes in the name are escaped. When there is no top-level ``name``, the
    lines are returned unchanged.

    >>> _replace_name_lines(['name: build\n', '  "it"  # note\n', 'on: push\n'], '(RHIZA) BUILD "IT"')
    ['name: "(RHIZA) BUILD \\"IT\\""  # note\n', 'on: push\n']
    """
    text = "".join(lines)
    value = _find_name_value(text)
    if value is None or value.start_mark is None or value.end_mark is None:
        return list(lines)
    scalar = json.dumps(expected_name, ensure_ascii=False)
    if isinstance(value, yaml.ScalarEvent) and value.style in ("|", ">"):
        # A block scalar's span includes its final line break, so put the same one back.
        scalar += "\r\n" if text[: value.end_mark.index].endswith("\r\n") else "\n"
    replaced = text[: value.start_mark.index] + scalar + text[value.end_mark.index :]
    return replaced.splitlines(keepends=True)


def _rewrite_workflow_name(filepath: str, expected_name: str) -> None:
    r"""Rewrite the top-level ``name:`` of a workflow file, preserving comments.

    ``newline=""`` on both the read and the write turns off line-ending translation, so
    a CRLF file keeps CRLF and an LF file keeps LF on every platform. Without it on the
    read, every ending would come back as ``\n``; without it on the write, every ``\n``
    would become ``os.linesep``. Either way a one-line fix would land as a whole-file diff.
    """
    with open(filepath, encoding="utf-8", newline="") as f_read:
        lines = f_read.readlines()
    with open(filepath, "w", encoding="utf-8", newline="") as f_write:
        f_write.writelines(_replace_name_lines(lines, expected_name))


def check_file(filepath: str) -> bool:
    """Check if the workflow file has the correct name prefix and update if needed.

    Args:
        filepath: Path to the workflow file.

    Returns:
        bool: True if file is correct, False if it was updated or has errors.
    """
    try:
        with open(filepath, encoding="utf-8") as f:
            text = f.read()
        content = yaml.safe_load(text)
    except OSError as exc:
        print(f"Error reading {filepath}: {exc}", file=sys.stderr)
        return False
    except (yaml.YAMLError, ValueError, OverflowError) as exc:
        # ValueError covers bytes that are not UTF-8. PyYAML also raises it, or
        # OverflowError, on some malformed escapes; see :mod:`rhiza_hooks._yaml`.
        print(f"Error parsing YAML {filepath}: {exc}", file=sys.stderr)
        return False

    if not isinstance(content, dict):
        # Empty file or not a dict
        return True

    name = content.get("name")
    if name is None or name == "":
        print(f"Error: {filepath} missing 'name' field.", file=sys.stderr)
        return False
    if not isinstance(name, str):
        # e.g. an unquoted ``name: 123``. Not rewritten: str() of the parsed value need
        # not be what the author typed (``name: on`` parses as True).
        print(f"Error: {filepath} 'name' must be a string, got {name!r}. Quote it if it is one.", file=sys.stderr)
        return False

    expected_name = _expected_name(name)

    if name == expected_name:
        return True

    value = _find_name_value(text)
    if isinstance(value, yaml.ScalarEvent) and value.anchor is not None:
        # Rewriting the value would drop the anchor and break every alias to it, while
        # keeping it would change what those aliases expand to. Leave that to the author.
        print(
            f"Error: {filepath} 'name' carries the YAML anchor &{value.anchor}, so it is not rewritten. "
            f"Remove the anchor or set the name to '{expected_name}' yourself.",
            file=sys.stderr,
        )
        return False

    print(f"Updating {filepath}: name '{name}' -> '{expected_name}'", file=sys.stderr)
    _rewrite_workflow_name(filepath, expected_name)
    return False  # Fail so pre-commit knows files were modified


def main(argv: list[str] | None = None) -> int:
    """Execute the script."""
    files = argv if argv is not None else sys.argv[1:]
    failed = False
    for f in files:
        if not check_file(f):
            failed = True

    return 1 if failed else 0


def _run() -> None:
    """Entry point: delegate to :func:`main` and exit with its return code."""
    sys.exit(main())


if __name__ == "__main__":  # pragma: no cover
    _run()
