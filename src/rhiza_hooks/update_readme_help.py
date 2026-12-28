#!/usr/bin/env python3
"""Script to update README with Makefile help output.

This hook runs 'make help' and embeds the output into README.md
between special marker comments.

Migrated from rhiza's local pre-commit hook that runs 'make readme'.
This is a Python wrapper that provides the same functionality.
"""

from __future__ import annotations

import re
import subprocess  # nosec B404
import sys
from pathlib import Path

from rhiza_hooks._repo import find_repo_root

# Markers used to identify the section to update in README
START_MARKER = "<!-- MAKE_HELP_START -->"
END_MARKER = "<!-- MAKE_HELP_END -->"


def get_make_help_output() -> str | None:
    """Run 'make help' and capture the output.

    Returns:
        The output from 'make help', or None if the command fails or prints
        something that is not UTF-8.
    """
    try:
        result = subprocess.run(  # nosec B603 B607
            ["make", "help"],  # noqa: S607
            capture_output=True,
            # Not text=True: that decodes with the platform's locale, which garbles or rejects
            # non-ASCII help text wherever the locale is not UTF-8 (#484).
            encoding="utf-8",
            check=True,
            timeout=30,
        )
    except subprocess.CalledProcessError as e:
        print(f"Error running 'make help': {e}", file=sys.stderr)
        return None
    except subprocess.TimeoutExpired:
        print("Error: 'make help' timed out", file=sys.stderr)
        return None
    except FileNotFoundError:
        print("Error: 'make' command not found", file=sys.stderr)
        return None
    except UnicodeDecodeError as e:
        print(f"Error: 'make help' output is not valid UTF-8: {e}", file=sys.stderr)
        return None
    else:
        return result.stdout


def update_readme_with_help(readme_path: Path, help_output: str) -> bool:
    r"""Update README.md with the make help output.

    Args:
        readme_path: Path to the README.md file.
        help_output: The output from 'make help'.

    Returns:
        True if the file was modified, False otherwise.

    The marker pair is the whole contract. Without both markers there is nothing
    to replace and the hook is a silent no-op — which is the usual answer to "why
    did my README not update?":

    >>> import contextlib, io, tempfile
    >>> from pathlib import Path
    >>> tmp = tempfile.TemporaryDirectory()
    >>> readme = Path(tmp.name) / "README.md"
    >>> _ = readme.write_text("intro\n", encoding="utf-8")
    >>> update_readme_with_help(readme, "test: run tests\n")
    False

    With both markers present, everything between them is replaced by the fenced
    help output. The "Updated ..." notice goes to stderr, so it is redirected here
    rather than appearing as expected output:

    >>> _ = readme.write_text(
    ...     "intro\n<!-- MAKE_HELP_START -->\nstale\n<!-- MAKE_HELP_END -->\n", encoding="utf-8"
    ... )
    >>> with contextlib.redirect_stderr(io.StringIO()):
    ...     update_readme_with_help(readme, "test: run tests\n")
    True
    >>> print(readme.read_text(encoding="utf-8"), end="")
    intro
    <!-- MAKE_HELP_START -->
    ```text
    test: run tests
    ```
    <!-- MAKE_HELP_END -->

    Re-running with the same help output changes nothing, so the hook converges
    instead of failing every commit:

    >>> with contextlib.redirect_stderr(io.StringIO()):
    ...     update_readme_with_help(readme, "test: run tests\n")
    False
    >>> tmp.cleanup()
    """
    if not readme_path.exists():
        print(f"Warning: {readme_path} not found, skipping update", file=sys.stderr)
        return False

    try:
        # newline="" here and on the write below keeps the README's own line endings;
        # translating either way would turn a new help block into a whole-file diff (#501).
        with readme_path.open(encoding="utf-8", newline="") as f:
            content = f.read()
    except UnicodeDecodeError as e:
        print(f"Error: {readme_path} is not valid UTF-8, skipping update: {e}", file=sys.stderr)
        return False

    # Check if markers exist
    if START_MARKER not in content or END_MARKER not in content:
        # No markers, nothing to update
        return False

    if help_output and not help_output.endswith("\n"):
        # A closing fence only counts on a line of its own.
        help_output += "\n"

    # Build the new content between markers
    # ```text rather than a bare fence. The block holds `make help` output -- a rendered
    # table, not code -- so there is no language to highlight, but an *untagged* fence is
    # indistinguishable from one whose language nobody decided. Documentation checkers report
    # it as uncheckable (jebel-quant/rhiza#1589), which means a fence that genuinely should
    # have been tagged `python` or `bash` arrives into a README where one untagged fence is
    # already normal. Tagging it says "checked, nothing to check".
    #
    # It must be written here rather than in the README: the substitution below replaces the
    # whole span between the markers, fence lines included, so a hand-added tag downstream is
    # overwritten by the next run.
    new_section = f"{START_MARKER}\n```text\n{help_output}```\n{END_MARKER}"
    # The help output is all \n, so give the block the ending the marker's own line has.
    line_end = re.search(re.escape(START_MARKER) + r"[^\r\n]*(\r\n|\n)", content)
    if line_end is not None:
        new_section = new_section.replace("\n", line_end.group(1))

    # Replace the content between markers
    pattern = re.compile(
        re.escape(START_MARKER) + r".*?" + re.escape(END_MARKER),
        re.DOTALL,
    )
    # A function, not the string itself: re.sub expands backslash escapes in a string
    # replacement, so help text containing `\d` or `\n` would crash or be altered.
    new_content = pattern.sub(lambda _: new_section, content)

    if new_content != content:
        readme_path.write_text(new_content, encoding="utf-8", newline="")
        print(f"Updated {readme_path} with make help output", file=sys.stderr)
        return True

    return False


def main(argv: list[str] | None = None) -> int:
    """Execute the script."""
    # This hook doesn't use filenames, it always operates on the repo root
    _ = argv  # Unused

    repo_root = find_repo_root()
    readme_path = repo_root / "README.md"

    help_output = get_make_help_output()
    if help_output is None:
        # If make help fails, we don't fail the hook
        # This allows the hook to be used in repos without a Makefile
        return 0

    if update_readme_with_help(readme_path, help_output):
        # File was modified, fail so pre-commit knows to re-stage
        return 1

    return 0


def _run() -> None:
    """Entry point: delegate to :func:`main` and exit with its return code."""
    sys.exit(main())


if __name__ == "__main__":  # pragma: no cover
    _run()
