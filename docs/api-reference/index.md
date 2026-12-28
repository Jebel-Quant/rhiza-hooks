# API Reference

`rhiza_hooks` ships a console script per module, each a standalone module with a `main()` entry point. Every one is also published as a pre-commit hook in `.pre-commit-hooks.yaml`.

| Module | Entry point | Purpose |
|---|---|---|
| [`check_go_version`](check_go_version.md) | `check-go-version-consistency` | Assert the `go.mod` directives and `.go-version` agree |
| [`check_license_metadata`](check_license_metadata.md) | `check-license-metadata` | Reject a PEP 639 license expression declared alongside a `License ::` trove classifier |
| [`check_managed_files`](check_managed_files.md) | `check-managed-files` | Refuse edits to files listed in `.rhiza/template.lock`, which the next sync overwrites |
| [`check_python_version`](check_python_version.md) | `check-python-version-consistency` | Assert Python version is consistent across project files |
| [`check_rhiza_config`](check_rhiza_config.md) | `check-rhiza-config` | Validate `.rhiza/template.yml` |
| [`check_rhiza_task_config`](check_rhiza_task_config.md) | `check-rhiza-task-config` | Reject unknown or table-valued rhiza-task settings, which the CLI silently ignores |
| [`check_rust_version`](check_rust_version.md) | `check-rust-version-consistency` | Assert the pinned Rust toolchain is not older than the declared MSRV |
| [`check_template_lock_ref`](check_template_lock_ref.md) | `check-template-lock-ref` | Assert `.rhiza/template.yml` and `.rhiza/template.lock` name the same template release |
| [`check_test_layout`](check_test_layout.md) | `check-test-layout` | Assert tests mirror sources 1:1, by module and by `Test*` class, in both directions |
| [`check_workflow_names`](check_workflow_names.md) | `check-rhiza-workflow-names` | Enforce `(RHIZA)` prefix on GitHub Actions workflow names |
| [`update_readme_help`](update_readme_help.md) | `update-readme-help` | Embed `make help` output into `README.md` |

## Internal modules

These modules hold shared logic used by the hooks above. They have no `main()` entry point and are not part of the public CLI surface, but are documented here for contributors.

| Module | Purpose |
|---|---|
| [`_cli`](_cli.md) | Shared command-line plumbing: one error format and exit code for hooks that report a list of errors |
| [`_config_schema`](_config_schema.md) | Canonical `.rhiza/template.yml` keys, aliases, and config normalization |
| [`_managed`](_managed.md) | Resolve the template-owned paths — `.rhiza/template.lock`'s `files:` minus `template.yml`'s `exclude:` |
| [`_repo`](_repo.md) | Shared helpers (e.g. locating the repository root) |
| [`_toml`](_toml.md) | Shared lenient TOML loader: a missing, malformed or non-UTF-8 file reads as absent |
| [`_version`](_version.md) | Shared dotted-numeric version parsing and comparison, used by the Rust and Go hooks |
| [`_yaml`](_yaml.md) | Shared helper for loading a YAML file into a top-level mapping |
