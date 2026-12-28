# 🪝 Rhiza Hooks

[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://github.com/jebel-quant/rhiza-hooks)
[![pre-commit](https://img.shields.io/badge/pre--commit-enabled-brightgreen?logo=pre-commit)](https://github.com/pre-commit/pre-commit)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![CodeFactor](https://www.codefactor.io/repository/github/jebel-quant/rhiza-hooks/badge/main)](https://www.codefactor.io/repository/github/jebel-quant/rhiza-hooks/overview/main)
[![Rhiza](https://img.shields.io/badge/dynamic/yaml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fjebel-quant%2Frhiza-hooks%2Fmain%2F.rhiza%2Ftemplate.yml&query=%24.ref&label=rhiza)](https://github.com/jebel-quant/rhiza)
[![Coverage](https://jebel-quant.github.io/rhiza-hooks/coverage-badge.svg)](https://jebel-quant.github.io/rhiza-hooks/reports/html-coverage/)
[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/Jebel-Quant/rhiza-hooks/badge)](https://scorecard.dev/viewer/?uri=github.com/Jebel-Quant/rhiza-hooks)

Custom [pre-commit](https://pre-commit.com/) hooks for projects using [Rhiza](https://github.com/Jebel-Quant/rhiza) templates.

This repository extracts rhiza's local hooks into a standalone package, allowing rhiza and downstream projects to use them as an external hook repository.

## 🚀 Quick Start

Add to your `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/Jebel-Quant/rhiza-hooks
    rev: v2.1.0  # Use the latest release
    hooks:
      # Migrated from rhiza
      - id: check-rhiza-workflow-names
      - id: update-readme-help
      # Additional utility hooks
      - id: check-rhiza-config
      - id: check-template-lock-ref
      - id: check-rhiza-task-config
      - id: check-python-version-consistency
      - id: check-rust-version-consistency
      - id: check-go-version-consistency
      # Template-ownership and consistency hooks
      - id: check-managed-files
      - id: check-license-metadata
      - id: check-test-layout
```

Then install the hooks:

```bash
pre-commit install
```

## 📋 Available Hooks

| Hook | Triggers on | Autofixes? | Exit code |
| --- | --- | --- | --- |
| `check-rhiza-workflow-names` | `.github/workflows/rhiza_*.yml` | ✅ rewrites a wrong `name:` | `1` if any file was changed or has an error, else `0` |
| `update-readme-help` | `Makefile` | ✅ rewrites `README.md` between markers | `1` if `README.md` was changed, else `0` (never fails when `make help` is unavailable) |
| `check-rhiza-config` | `.rhiza/template.yml` | ❌ validates only | `1` if invalid, else `0` |
| `check-template-lock-ref` | `.rhiza/template.lock` (reads both files) | ❌ validates only | `1` if the ref or repository disagree, else `0` |
| `check-rhiza-task-config` | `pyproject.toml`, `Cargo.toml`, `rhiza.toml` | ❌ validates only | `1` on an unknown or table-valued rhiza-task setting, else `0` |
| `check-python-version-consistency` | `.python-version`, `pyproject.toml` | ❌ validates only | `1` on mismatch, else `0` |
| `check-rust-version-consistency` | `rust-toolchain`, `rust-toolchain.toml`, `Cargo.toml` | ❌ validates only | `1` on mismatch, else `0` |
| `check-go-version-consistency` | `.go-version`, `go.mod` | ❌ validates only | `1` on mismatch, else `0` |
| `check-managed-files` | every commit | ❌ validates only | `1` if a template-owned file is being modified, deleted or renamed, else `0` |
| `check-license-metadata` | `pyproject.toml` | ❌ validates only | `1` if both licence forms are declared, else `0` |
| `check-test-layout` | any `*.py` | ❌ validates only | `1` if a source module or class has no mirrored test (or vice versa), else `0` |

Details for each hook follow.

### Migrated from Rhiza

#### `check-rhiza-workflow-names`

Ensures GitHub Actions workflow names have the `(RHIZA)` prefix in uppercase. Automatically fixes files that don't conform.

**Files:** `.github/workflows/rhiza_*.yml`

**Usage:**

```yaml
- id: check-rhiza-workflow-names
```

**Troubleshooting:**

- The hook only scans `.github/workflows/rhiza_*.yml`; if nothing happens, confirm your workflow filename matches that pattern.
- A hook failure after edits is expected when it auto-fixes `name:` values—re-stage the workflow file and re-run.

#### `update-readme-help`

Embeds the output of `make help` into README.md between marker comments.

**Triggers on:** Changes to `Makefile`

**Usage:**

```yaml
- id: update-readme-help
```

**Troubleshooting:**

<!-- Name the closing marker before the opening one here: this repo runs the hook on this
file, and it would replace everything from an opening marker to the next closing one. -->

- If your README isn't updated, check the markers. The hook needs a closing `<!-- MAKE_HELP_END -->` somewhere below an opening `<!-- MAKE_HELP_START -->`, and silently does nothing without both. Everything between them is replaced.
- If `make` (or `make help`) is unavailable, this hook exits successfully and skips updates by design.

### Additional Utility Hooks

#### `check-rhiza-config`

Validates the `.rhiza/template.yml` configuration file to ensure:

- All required keys are present (`template-repository`, `template-branch`)
- At least one of `include` or `templates` (or alias `profiles`) is present
- The `template-repository` names a repository the sync can clone: `owner/repo`, a nested group such as `group/subgroup/repo`, a full URL, or a local path. An empty part or a space in a name or URL is an error
- No unknown keys are present
- No setting is given under both its alias and its canonical name, such as `ref` and `template-branch`
- The `include` list (if present) is not empty
- The `templates` and `profiles` lists (if present) are not empty; each is checked when both are set
- Every entry in `include`, `exclude`, `templates` and `profiles` is a non-empty string
- The `ref` (or `template-branch`) and, if present, the `language` key are non-empty strings; spaces alone count as empty

`language` names the project's rhiza language layer — `python`, `rust` or `go` — and an
absent key means Python, which is why only non-Python pointers carry it. The value is
type-checked but deliberately not validated against a fixed list of languages: this
package is version-pinned by the projects that use it, so enumerating the known languages
here would break every repo on an older pin as soon as rhiza gained another layer.

**Usage:**

```yaml
- id: check-rhiza-config
```

**Troubleshooting:**

- Validate that `.rhiza/template.yml` contains `template-repository` and `template-branch`, plus at least one of `include`, `templates`, or `profiles`.
- If you see unknown-key errors, compare your keys to the documented schema and remove unsupported entries.

#### `check-template-lock-ref`

Checks that `.rhiza/template.yml` and `.rhiza/template.lock` name the same template release. A completed update leaves both naming the same release, so they only drift apart when someone bumps `ref:` by hand and never syncs. The repo then claims a template version it doesn't have: the README badge reads the pointer, while every managed file is still at the old release.

The hook compares the ref exactly and the template repository case-insensitively. The `repository`/`ref` aliases and the canonical `template-repository`/`template-branch` keys are both accepted. Profiles, templates, `exclude:` and the lock's `sha` are not compared.

**Triggers on:** `.rhiza/template.lock` (reads both files)

It triggers on the lock only. `/rhiza:update` commits the `ref:` bump before the sync rewrites the lock, so a `template.yml` trigger would block that first commit. A hand bump that is never synced still fails in CI and `make fmt`, which run hooks over every file.

**Usage:**

```yaml
- id: check-template-lock-ref
```

**Troubleshooting:**

- `pins ref vX but .rhiza/template.lock was synced at vY`: run `/rhiza:update` or `rhiza sync` to bring the files in line with the pointer, or put `ref:` back to the synced value.
- A repo with no `.rhiza/template.lock` has never been synced and passes. Missing, malformed or ref-less files also pass; `check-rhiza-config` reports those.

#### `check-rhiza-task-config`

Rejects rhiza-task settings the CLI would silently ignore. rhiza-task drops any key it doesn't recognise, so a typo like `coverage-fail-undr = 100` leaves `coverage-fail-under` at its default of 90. CI stays green and the config file looks right. It also drops keys whose value is a table.

The hook checks `[tool.rhiza-task]` in `pyproject.toml` and `Cargo.toml`, plus `rhiza.toml` (its `[tool.rhiza-task]` table, otherwise its top-level keys). It matches keys the way the CLI does: `-` and `_` are interchangeable. For an unknown key it suggests the closest real setting:

```text
ERROR: pyproject.toml: [tool.rhiza-task] coverage-fail-undr is not a rhiza-task setting (did you mean coverage-fail-under?)
```

The known settings are a fixed list taken from rhiza-task's `Config` dataclass, so the hook runs offline.

**Triggers on:** `pyproject.toml`, `Cargo.toml`, `rhiza.toml`

**Usage:**

```yaml
- id: check-rhiza-task-config
  # args: [--allow, some-new-setting]  # for a setting newer than the hook's list
```

**Troubleshooting:**

- A real setting reported as unknown means your rhiza-task is newer than this hook's list. Pass `--allow <key>` (repeatable) until a rhiza-hooks release catches up.

#### `check-python-version-consistency`

Ensures Python version is consistent between `.python-version` and `pyproject.toml`'s `requires-python`.

**Usage:**

```yaml
- id: check-python-version-consistency
```

**Troubleshooting:**

- Keep `.python-version` aligned with `project.requires-python` in `pyproject.toml`.
- Conda (including Miniforge and Mambaforge), GraalPy and MicroPython pins such as `miniconda3-4.7.12` are skipped, because the version in the name is the distribution's, not Python's. `pypy3.10` and `cpython-3.12.4` are checked.
- If ranges are used (for example `>=3.11`), ensure the `.python-version` value satisfies that range. Versions compare as PEP 440 defines: `3.11` stands for any 3.11 release and passes when one of them satisfies the whole range, while `3.11.2` is compared exactly. So `3.12.4` does not satisfy `<=3.12` or `==3.12`; write `<3.13` or `==3.12.*` instead.

#### `check-rust-version-consistency`

Ensures the Rust version a project pins agrees with the version it declares it supports. A Rust project states this in up to three places:

- `rust-toolchain.toml` — `[toolchain] channel`, the toolchain rustup installs for the checkout
- `rust-toolchain` — the legacy form of the same file, either TOML or a bare channel name on one line
- `Cargo.toml` — `rust-version` under `[package]` and/or `[workspace.package]`, the crate's minimum supported Rust version (MSRV)

The hook enforces three relationships:

1. The two toolchain files pin the same channel (when both are present).
2. `[package] rust-version` and `[workspace.package] rust-version` declare the same MSRV (when both are present).
3. The pinned toolchain is **not older** than the declared MSRV — a pin below the MSRV cannot build the crate.

Named channels (`stable`, `beta`, `nightly`, `nightly-2024-01-01`) carry no version number and are accepted without comparison. Trailing zeros are insignificant, so `1.75` and `1.75.0` are the same version. The one exception is a two-part channel checked against the MSRV: rustup resolves `1.72` to its latest patch release, so it satisfies an MSRV of `1.72.1`. A repository with none of these files passes, so the hook is harmless in a polyglot monorepo.

**Triggers on:** Changes to `rust-toolchain`, `rust-toolchain.toml`, or `Cargo.toml`

**Usage:**

```yaml
- id: check-rust-version-consistency
```

**Troubleshooting:**

- "the pinned toolchain must be at least the MSRV" means your `rust-toolchain*` channel is older than `rust-version` in `Cargo.toml`; raise the pin or lower the MSRV.
- If you keep both `rust-toolchain` and `rust-toolchain.toml`, delete one — when both exist rustup uses the bare `rust-toolchain`, so the `.toml` file is silently ignored.
- The hook only reads the repository-root `Cargo.toml`; MSRVs declared by individual workspace members are not compared.

#### `check-go-version-consistency`

Ensures the Go version a project pins agrees with the version its module requires. A Go project states this in up to three places:

- `go.mod` — the `go` directive, the minimum language version the module requires
- `go.mod` — the optional `toolchain` directive, the toolchain the `go` command switches to
- `.go-version` — the toolchain pin honoured by goenv and `actions/setup-go`

The hook enforces three relationships:

1. The `toolchain` directive is not below the `go` directive (the `go` command itself rejects that).
2. `.go-version` is not below the `go` directive — the pinned toolchain could not build the module.
3. `.go-version` names the same version as the `toolchain` directive (when both are present).

A leading `go` prefix is stripped before comparison, so `go1.22.5` and `1.22.5` are the same pin, as are `1.22` and `1.22.0`. A two-part `.go-version` such as `1.22` stands for any 1.22 patch release, which is how goenv and `actions/setup-go` resolve it, so it agrees with `go 1.22.5` or `toolchain go1.22.5`. Lines in `.go-version` starting with `#` are ignored, as goenv does; `actions/setup-go` does not skip them. Non-numeric values (`toolchain default`, `toolchain local`) carry no version and are accepted without comparison. Contents of parenthesised `require (…)` blocks are skipped, so a dependency such as `go.uber.org/zap` is never mistaken for the `go` directive. A repository with none of these files passes.

**Triggers on:** Changes to `.go-version` or `go.mod`

**Usage:**

```yaml
- id: check-go-version-consistency
```

**Troubleshooting:**

- "which is below the go.mod go directive" means the pinned toolchain is older than the module's minimum; raise `.go-version`/`toolchain`, or lower the `go` directive.
- If `.go-version` and `toolchain` disagree, decide which one is authoritative — CI (`actions/setup-go`) reads the former while local `go build` obeys the latter, so a skew builds different code in the two places.
- The hook reads only `go.mod`; `go.work` directives in a multi-module workspace are not compared.

### Template-ownership and consistency hooks

#### `check-managed-files`

Refuses a commit that edits, deletes or renames a file the rhiza template owns. Ownership is read from the `files:` block of `.rhiza/template.lock`, minus anything listed under `exclude:` in `.rhiza/template.yml` — an excluded path is never synced, so it belongs to the project again.

Every rhiza-managed repo's `CLAUDE.md` states the rule this enforces: managed files are overwritten on the next sync. Until this hook nothing checked it, so the failure was silent and total — the edit worked, got reviewed, got merged, and vanished at the next sync.

**Triggers on:** every commit (`always_run: true`). pre-commit doesn't pass deleted files to hooks, so this one asks git for deletions itself, including the old name of a renamed file.

The check is path-based: `template.lock` records paths, not content hashes. A repo that is managed but never synced (no lock file) owns everything, so the hook passes.

**Options:**

| Flag | Default | Effect |
| --- | --- | --- |
| `--allow PATH` | none | Waive one managed path; repeatable |

**Usage:**

```yaml
- id: check-managed-files
  # args: [--allow, Makefile]   # Optional: waive a knowingly-temporary override
```

**Troubleshooting:**

- To change a managed file, change it upstream in the template repository, cut a release, bump `ref:` in `.rhiza/template.yml` and re-sync.
- To take permanent local ownership of one, add it to `exclude:` in `.rhiza/template.yml`. A directory entry such as `docs/` covers every file under it. That is the durable fix; `--allow` is not.
- A `rhiza sync` commit legitimately rewrites managed files wholesale. Bypass the hook for it with `SKIP=check-managed-files git commit ...`.

#### `check-license-metadata`

Rejects a `pyproject.toml` that declares both a PEP 639 `license` expression and a legacy `License :: OSI Approved :: …` trove classifier. That combination is not merely redundant — `setuptools>=77` refuses to build the project at all ("License classifiers have been superseded by license expressions"), and `uv_build` warns.

Either form **alone** is fine, and so is the pre-PEP-639 table form (`license = {file = "LICENSE"}`) next to a classifier: that is valid legacy metadata.

**Triggers on:** `pyproject.toml`

Validating SPDX expression syntax is out of scope; the value here is the rule that breaks builds.

**Options:**

| Flag | Default | Effect |
| --- | --- | --- |
| `--require-license` | off | Also fail when no licence is declared at all; `dynamic = ["license"]` counts as declaring one |

**Usage:**

```yaml
- id: check-license-metadata
  # args: [--require-license]   # Optional: also require that a licence is declared
```

**Troubleshooting:**

- Delete the `License :: …` classifier and keep the SPDX expression; that is the direction packaging has moved.
- rhiza's synced `test_license_classifier_present` still asserts the classifier through template v1.2.1, which is unsatisfiable for a PEP 639 project (filed upstream as jebel-quant/rhiza#1440). Do not "fix" that test by adding the classifier back — it trades a failing test for an unbuildable package.

#### `check-test-layout`

Enforces that the test tree mirrors the source tree 1:1, **in both directions**:

- every source module `<src>/…/xyz.py` has a test file `<tests>/…/test_xyz.py` (nested packages are mirrored);
- every top-level `class A` in a source module has a matching `TestA` class in that test file;
- every test file traces back to a source module (no orphan test files);
- every `Test*` class traces back to a source class (no orphan test classes).

The reverse direction is the one that pays for itself: a renamed or retired module leaves its tests behind, and those orphaned tests keep passing against nothing. Test *functions* are unconstrained — the rules bind files and classes only. `__init__.py` and `conftest.py` are ignored on both sides, and `tests/benchmarks/` and `tests/stress/` are exempt by default.

**Triggers on:** any `*.py` file — parity breaks when either side moves

The check reads the whole tree rather than the staged files (`pass_filenames: false`), because the orphan direction cannot be decided from one file.

**Options:**

| Flag | Default | Effect |
| --- | --- | --- |
| `--src DIR` | `<repo root>/src` | Source directory |
| `--tests DIR` | `<repo root>/tests` | Tests directory |
| `--config FILE` | `<repo root>/pyproject.toml` | File providing `[tool.check_test_layout]` |

**Configuration** lives in `pyproject.toml`, so a project that is not rhiza-managed can still configure it:

```toml
[tool.check_test_layout]
# Extend the built-in benchmarks/stress exemptions (top-level dirs under tests/)
exempt_dirs = ["meta", "integration"]
# Exempt individual test files, by path relative to the tests root
exempt_files = ["test_packaging.py"]
```

A repository that organises tests by *behaviour* rather than by module can opt out entirely — but only on the record:

```toml
[tool.check_test_layout]
enforce = false
reason = "Tests are grouped by behaviour; per-module coverage is enforced by a 100% gate."
```

`reason` is **required**: `enforce = false` without one exits `1`. An undocumented opt-out is indistinguishable from neglect.

**Usage:**

```yaml
- id: check-test-layout
  # args: [--src, scripts, --tests, tests]   # Optional: for a non-src/ layout
```

**Troubleshooting:**

- A reported orphan is usually right: check whether the source module was renamed or deleted and its test left behind.
- For a whole subtree that legitimately has no counterpart (repository meta-tests, integration suites), use `exempt_dirs`. For one loose file, use `exempt_files` — `exempt_dirs` cannot express it, since the file's first path component is the file itself.

## 🛠️ Development

### Prerequisites

- Python 3.11+
- [uv](https://github.com/astral-sh/uv) (recommended) or pip

### Setup

```bash
# Clone the repository
git clone https://github.com/Jebel-Quant/rhiza-hooks.git
cd rhiza-hooks

# Install dependencies
make install

# Install pre-commit hooks
pre-commit install
```

### Common Commands

```bash
make install    # Install dependencies
make test       # Run tests with coverage
make fmt        # Format and lint code
make deps       # Check for unused/missing dependencies (deptry)
make help       # Show all available targets
```

### Testing hooks locally

Use `pre-commit try-repo` to test hooks without committing:

```bash
# Test all hooks against your current project
pre-commit try-repo . --all-files

# Test a specific hook
pre-commit try-repo . check-rhiza-config --files .rhiza/template.yml
```

### Tests & coverage

This project enforces **100% line/branch coverage**. The gate runs in CI, but you can reproduce it locally before opening a PR:

```bash
make test       # Run the suite with coverage (fails under 100%)
```

The project test suite **mirrors `src/rhiza_hooks/` 1:1** under `tests/rhiza_hooks/`: each module `src/rhiza_hooks/<module>.py` has a matching `tests/rhiza_hooks/test_<module>.py` (including unit, integration and property-based tests for that module). Repository meta-tests that are not tied to a single package module — the pre-commit manifest, the docs nav, encoding hygiene — live in `tests/meta/`, which `[tool.check_test_layout] exempt_dirs` exempts from the orphan direction. The layout is enforced by this repo's own [`check-test-layout`](#check-test-layout) hook, dogfooded through the `repo: local` block in `.pre-commit-config.yaml` and covered by `tests/rhiza_hooks/test_check_test_layout.py`.

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## 💬 Getting help

- [Open an issue](https://github.com/Jebel-Quant/rhiza-hooks/issues/new) — questions, bug reports and feature requests all go here; Discussions are not enabled on this repo. There is no form to fill in — please name the hook id and the `rev:` you pinned.

## 🙏 Acknowledgments

- [Rhiza](https://github.com/Jebel-Quant/rhiza) - The template system these hooks are designed for
- [pre-commit](https://pre-commit.com/) - The framework that makes this possible
