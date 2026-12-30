# API Reference

`rhiza_hooks` ships a console script per module, each a standalone module with a `main()` entry point. Every one is also published as a pre-commit hook in `.pre-commit-hooks.yaml`.

| Module | Entry point | Purpose |
|---|---|---|
| [`check_go_version`](check_go_version.md) | `check-go-version-consistency` | Assert the `go.mod` directives and `.go-version` agree |
| [`check_managed_files`](check_managed_files.md) | `check-managed-files` | Refuse edits to files listed in `.rhiza/template.lock`, which the next sync overwrites |
| [`check_rhiza_config`](check_rhiza_config.md) | `check-rhiza-config` | Validate `.rhiza/template.yml` |
| [`check_template_lock_ref`](check_template_lock_ref.md) | `check-template-lock-ref` | Assert `.rhiza/template.yml` and `.rhiza/template.lock` name the same template release |

## Internal modules

These modules hold shared logic used by the hooks above. They have no `main()` entry point and are not part of the public CLI surface, but are documented here for contributors.

| Module | Purpose |
|---|---|
| [`_cli`](_cli.md) | Shared command-line plumbing: one error format and exit code for hooks that report a list of errors |
| [`_config_schema`](_config_schema.md) | Canonical `.rhiza/template.yml` keys, aliases, and config normalization |
| [`_managed`](_managed.md) | Resolve the template-owned paths — `.rhiza/template.lock`'s `files:` minus `template.yml`'s `exclude:` |
| [`_repo`](_repo.md) | Shared helpers (e.g. locating the repository root) |
| [`_version`](_version.md) | Shared dotted-numeric version parsing and comparison, used by the Go hook |
| [`_yaml`](_yaml.md) | Shared helper for loading a YAML file into a top-level mapping |
