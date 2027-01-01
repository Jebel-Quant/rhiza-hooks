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
    rev: v3.0.1  # Use the latest release
    hooks:
      # Configuration and version hooks
      - id: check-rhiza-config
      - id: check-template-lock-ref
      - id: check-go-version-consistency
      # Template-ownership hooks
      - id: check-managed-files
```

Then install the hooks:

```bash
pre-commit install
```

## 📋 Available Hooks

| Hook | Triggers on | Autofixes? | Exit code |
| --- | --- | --- | --- |
| `check-rhiza-config` | `.rhiza/template.yml` | ❌ validates only | `1` if invalid, else `0` |
| `check-template-lock-ref` | `.rhiza/template.lock` (reads both files) | ❌ validates only | `1` if the ref or repository disagree, else `0` |
| `check-go-version-consistency` | `.go-version`, `go.mod` | ❌ validates only | `1` on mismatch, else `0` |
| `check-managed-files` | every commit | ❌ validates only | `1` if a template-owned file is being modified, deleted or renamed, else `0` |

Details for each hook follow.

### Configuration and version hooks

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
- The `ref` (or `template-branch`) and, if present, the `language`, `template-host` and `template-bundles-path` keys are non-empty strings; spaces alone count as empty
- The `secrets` mapping (if present) holds only valid GitHub secret names

`secrets` maps the template's secret names to your own, for example
`RHIZA_SETUP_CREDENTIALS: MOSEK_LICENSE`, and the sync writes yours into the workflows. It
holds names, never values. Whether the template reads a secret of that name is checked by
the sync, since this hook doesn't know the template.

`language` names the project's rhiza language layer — `python`, `rust` or `go` — and an
absent key means Python, which is why only non-Python pointers carry it. The value is
type-checked but deliberately not validated against a fixed list of languages: this
package is version-pinned by the projects that use it, so enumerating the known languages
here would break every repo on an older pin as soon as rhiza gained another layer.

`template-host` names the forge the template is cloned from, `github` (the default) or
`gitlab`. Like `language`, it is not validated against a fixed list. `template-bundles-path`
is where the template repository keeps its bundle definitions, by default
`.rhiza/template-bundles.yml`.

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

#### `check-go-version-consistency`

Ensures the Go version a project pins agrees with the version its module requires. A Go project states this in up to three places:

- `go.mod` — the `go` directive, the minimum language version the module requires
- `go.mod` — the optional `toolchain` directive, the toolchain the `go` command switches to
- `.go-version` — the toolchain pin honoured by goenv and `actions/setup-go`

The hook enforces three relationships:

1. The `toolchain` directive is not below the `go` directive (the `go` command itself rejects that).
2. `.go-version` is not below the `go` directive — the pinned toolchain could not build the module.
3. `.go-version` names the same version as the `toolchain` directive (when both are present).

A leading `go` prefix is stripped before comparison, so `go1.22.5` and `1.22.5` are the same pin, as are `1.22` and `1.22.0`. A two-part `.go-version` such as `1.22` stands for any 1.22 patch release, which is how goenv and `actions/setup-go` resolve it, so it agrees with `go 1.22.5` or `toolchain go1.22.5`. `1.22.x`, a range that `actions/setup-go` also reads, means the same. A pre-release is below its release and differs from other pre-releases, so `1.23rc1` doesn't satisfy `go 1.23.0`; it does satisfy `go 1.23`, as it does for the `go` command. Lines in `.go-version` starting with `#` are ignored, as goenv does; `actions/setup-go` does not skip them. Non-numeric values (`toolchain default`, `toolchain local`) carry no version and are accepted without comparison. Contents of parenthesised `require (…)` blocks are skipped, so a dependency such as `go.uber.org/zap` is never mistaken for the `go` directive. A repository with none of these files passes.

**Triggers on:** Changes to `.go-version` or `go.mod`

**Usage:**

```yaml
- id: check-go-version-consistency
```

**Troubleshooting:**

- "which is below the go.mod go directive" means the pinned toolchain is older than the module's minimum; raise `.go-version`/`toolchain`, or lower the `go` directive.
- If `.go-version` and `toolchain` disagree, decide which one is authoritative — CI (`actions/setup-go`) reads the former while local `go build` obeys the latter, so a skew builds different code in the two places.
- The hook reads only `go.mod`; `go.work` directives in a multi-module workspace are not compared.

### Template-ownership hooks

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

### Removed hooks

These hooks shipped up to `v2.1.0`. Later versions don't have them, so remove their ids from your `.pre-commit-config.yaml` when you upgrade; pre-commit stops on an id it can't find.

| Hook | What checks it now |
| --- | --- |
| `check-rhiza-task-config` | `rhiza-task` 1.18.0 and later stops with an error on an unknown setting or a table where a plain value belongs. Versions 1.14.0 to 1.17.1 ignored a misspelled setting, so move to 1.18.0 first. |
| `check-license-metadata` | `make rhiza-test` rejects any `License ::` classifier, through `pytest-rhiza` 0.7.0. Nothing replaces `--require-license`. |
| `check-rhiza-workflow-names` | Nothing in your repo. The `rhiza_*.yml` workflows come from the template, which names them correctly, and `check-managed-files` refuses edits to them. |
| `update-readme-help` | Nothing. If your README has the `MAKE_HELP` markers, the block between them is no longer refreshed, so update it by hand or delete it. |
| `check-python-version-consistency` | `uv lock`, `uv sync` and `uv run` stop with an error when `.python-version` does not satisfy `requires-python`. |
| `check-rust-version-consistency` | Cargo refuses to build with a toolchain older than `rust-version`. Nothing compares `rust-toolchain` with `rust-toolchain.toml`, or the two `rust-version` entries. |
| `check-test-layout` | Nothing. Delete the `[tool.check_test_layout]` table from `pyproject.toml` too. |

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

The project test suite **mirrors `src/rhiza_hooks/` 1:1** under `tests/rhiza_hooks/`: each module `src/rhiza_hooks/<module>.py` has a matching `tests/rhiza_hooks/test_<module>.py` (including unit, integration and property-based tests for that module). Repository meta-tests that are not tied to a single package module — the pre-commit manifest, the docs nav, encoding hygiene — live in `tests/meta/`. No hook enforces this layout, so keep it up by hand when you add, rename or delete a module.

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## 💬 Getting help

- [Open an issue](https://github.com/Jebel-Quant/rhiza-hooks/issues/new) — questions, bug reports and feature requests all go here; Discussions are not enabled on this repo. There is no form to fill in — please name the hook id and the `rev:` you pinned.

## 🙏 Acknowledgments

- [Rhiza](https://github.com/Jebel-Quant/rhiza) - The template system these hooks are designed for
- [pre-commit](https://pre-commit.com/) - The framework that makes this possible
