"""The structural properties of ``src/`` that linting does not enforce (issue #539).

Both were kept by hand until now. Complexity was reduced in one cleanup after another
(#248, #254, #257, #289, #301, #314, #362), and imports of private names were removed three
times (#255, #300, #505), because nothing failed when either came back.

``ruff.toml`` belongs to the template, so ruff's own complexity rule cannot be switched on
here. The checks take source text, so the tests below can also show that they do catch a
violation.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from radon.complexity import cc_visit
from radon.visitors import Function

_PACKAGE = "rhiza_hooks"
_SRC = Path(__file__).resolve().parent.parent.parent / "src" / _PACKAGE
_MODULES = sorted(_SRC.rglob("*.py"))
_MAX_COMPLEXITY = 10


def _too_complex(source: str) -> list[str]:
    """Return every function and method in *source* above the complexity limit."""
    return [
        f"{block.fullname} (line {block.lineno}) has complexity {block.complexity}, the limit is {_MAX_COMPLEXITY}"
        for block in cc_visit(source)
        if isinstance(block, Function) and block.complexity > _MAX_COMPLEXITY
    ]


def _is_private(name: str) -> bool:
    """Whether *name* is private by convention; a dunder such as ``__version__`` is not."""
    return name.startswith("_") and not name.endswith("__")


def _package_imports(tree: ast.Module) -> list[tuple[str, str | None, str]]:
    """Return ``(module, name, local name)`` for every import from this package.

    *module* is relative to the package, and *name* is None when the module itself is what
    gets imported: ``from rhiza_hooks import _yaml`` and ``import rhiza_hooks._yaml`` both
    import the module ``_yaml``.
    """
    found: list[tuple[str, str | None, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                package, _, module = alias.name.partition(".")
                if package == _PACKAGE and module:
                    found.append((module, None, alias.asname or alias.name))
        elif isinstance(node, ast.ImportFrom):
            package, _, module = (node.module or "").partition(".")
            if node.level:  # relative: `from ._yaml import x`, `from . import _yaml`
                package, module = _PACKAGE, node.module or ""
            if package != _PACKAGE:
                continue
            for alias in node.names:
                local = alias.asname or alias.name
                found.append((module, alias.name, local) if module else (alias.name, None, local))
    return found


def _boundary_violations(filename: str, source: str) -> list[str]:
    """Return every way *source*, the module *filename*, crosses a module boundary."""
    tree = ast.parse(source)
    imports = _package_imports(tree)
    errors = [f"imports the private name {module}.{name}" for module, name, _ in imports if name and _is_private(name)]

    if _is_private(Path(filename).stem):
        errors += [
            f"is a helper module but imports the hook module {module}"
            for module, _, _ in imports
            if not module.startswith("_")
        ]

    modules = {local for _, name, local in imports if name is None}
    errors += [
        f"uses the private name {ast.unparse(node)}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and _is_private(node.attr) and ast.unparse(node.value) in modules
    ]
    return errors


def test_source_modules_are_found() -> None:
    """The checks below look at real modules, helpers and hooks alike."""
    names = {path.name for path in _MODULES}
    assert {"_yaml.py", "check_rhiza_config.py"} <= names


@pytest.mark.parametrize("path", _MODULES, ids=lambda path: path.name)
def test_no_function_is_too_complex(path: Path) -> None:
    """No function or method in ``src/`` is above the complexity limit."""
    assert _too_complex(path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("path", _MODULES, ids=lambda path: path.name)
def test_module_boundaries_hold(path: Path) -> None:
    """No module uses another's private names, and no helper depends on a hook."""
    assert _boundary_violations(path.name, path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(("branches", "caught"), [(_MAX_COMPLEXITY - 1, False), (_MAX_COMPLEXITY, True)])
@pytest.mark.parametrize("in_class", [False, True])
def test_complexity_limit_is_exact(branches: int, caught: bool, in_class: bool) -> None:
    """A function at the limit passes and one above it fails, methods included."""
    lines = ["def f(x):", *(f"    if x == {n}: return {n}" for n in range(branches))]
    if in_class:
        lines = ["class A:", *(f"    {line}" for line in lines)]
    assert bool(_too_complex("\n".join(lines))) is caught


@pytest.mark.parametrize(
    ("filename", "source"),
    [
        ("check_a.py", "from rhiza_hooks._version import _padded"),
        ("check_a.py", "from ._version import _padded"),
        ("check_a.py", "from rhiza_hooks.check_b import _helper as helper"),
        ("check_a.py", "def f():\n    from rhiza_hooks._version import _padded"),
        ("check_a.py", "from rhiza_hooks import _version\n_version._padded(1)"),
        ("check_a.py", "import rhiza_hooks._version\nrhiza_hooks._version._padded(1)"),
        ("check_a.py", "import rhiza_hooks._version as v\nv._padded(1)"),
        ("_a.py", "from rhiza_hooks.check_b import main"),
        ("_a.py", "from rhiza_hooks import check_b"),
        ("_a.py", "from . import check_b"),
        ("_a.py", "import rhiza_hooks.check_b"),
    ],
)
def test_boundary_violation_is_caught(filename: str, source: str) -> None:
    """Every way of writing a forbidden import is reported, once."""
    assert len(_boundary_violations(filename, source)) == 1


@pytest.mark.parametrize(
    ("filename", "source"),
    [
        ("check_a.py", "from rhiza_hooks._version import padded"),
        ("check_a.py", "from rhiza_hooks import _version\n_version.padded(1)"),
        ("check_a.py", "from rhiza_hooks._version import __doc__"),
        ("check_a.py", "from elsewhere import _private\nself._mine"),
        ("_a.py", "from rhiza_hooks._yaml import load_yaml_mapping"),
        ("_a.py", "import rhiza_hooks._yaml"),
    ],
)
def test_allowed_import_passes(filename: str, source: str) -> None:
    """Public names, helper modules themselves and other packages are left alone."""
    assert _boundary_violations(filename, source) == []
