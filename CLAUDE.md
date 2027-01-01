# CLAUDE.md

Guidance for Claude Code (and human contributors) working in this repository.

## What is this repo?

`rhiza-hooks` provides the **pre-commit hooks** used by Rhiza-managed projects —
`check-rhiza-config`, `check-template-lock-ref`, `check-go-version-consistency` and
`check-managed-files`, as listed in `.pre-commit-hooks.yaml`. Its own development infrastructure is synced
from Rhiza.

Four hooks were removed once the v1.4 task runner made them dead weight:
`check-makefile-targets` and `check-workflow-make-targets` (the shim's `%:` catch-all
defines every name, so both could only ever pass), `check-bumpversion-config` (pytest-rhiza's
`test_pyproject` enforces discoverability, and its `.rhiza/.cfg.toml` case targeted a file
the template deleted at v1.3.0), and `check-template-bundles` (disabled in every
template bundle since rhiza #660; `rhiza sync` rejects unknown bundles itself).

Two more went after `v2.1.0`, once the tools they guarded did the check themselves (#533):
`check-rhiza-task-config` (`rhiza-task` 1.18.0 exits 2 on an unknown or table-valued setting,
where 1.17.1 silently ignored a typo) and `check-license-metadata` (`pytest-rhiza` 0.7.0's
`test_no_license_classifier`, run by `make rhiza-test`, rejects any `License ::` classifier;
its `--require-license` option has no replacement).

Five more followed: `check-rhiza-workflow-names` (it only matched template-owned files, whose
names the template already gets right), `update-readme-help` (no consumer README was found with
its markers), `check-python-version-consistency` (`uv` exits 2 on the same mismatch),
`check-rust-version-consistency` (Cargo refuses a toolchain below `rust-version`; the
cross-file comparisons have no replacement) and `check-test-layout` (no template bundle
enabled it). `tests/rhiza_hooks/` still mirrors `src/rhiza_hooks/` one to one, but by
convention: nothing enforces it now.

## Rhiza-managed files — do NOT edit directly

This project syncs its development infrastructure from the **Rhiza** template repo
(`jebel-quant/rhiza`) via `rhiza-cli`. The configuration lives in
[`.rhiza/template.yml`](.rhiza/template.yml) (profile `github-project` + the `legal`
template).

**The files below are owned by Rhiza. Do not edit them directly here** — any local
change is overwritten on the next sync. To change one of them:

1. Make the change **upstream** in `jebel-quant/rhiza` (the relevant
   `bundles/<bundle>/...` source).
2. Cut a new Rhiza release.
3. Bump `ref:` in [`.rhiza/template.yml`](.rhiza/template.yml) here and run the sync:
   **`/rhiza:update`** in Claude Code (it bumps the ref, syncs, and opens a PR
   containing only template-owned paths), or **`rhiza sync`** if you have `rhiza-cli`
   installed.

   There is **no `make sync` target**, but there *is* `make update` — the sole task in
   `make help`'s *Template* section. It bumps the pointer when `RHIZA_TEMPLATE_REF` is set,
   then syncs, resolves and stages, leaving the commit to you. This step used to name
   `make sync`, which never existed.

**After every sync, update the `rhiza-current` comment just below** (invisible when
rendered). It records the three pins this file quotes as current — the template `ref:`,
the `rhiza-task` CLI in `Makefile`, and `pytest-rhiza` in `[tool.rhiza-task]` — and
`tests/meta/test_claude_md_parity.py` fails when any of them disagrees with its source,
or when a path in the lock's `files:` block is mentioned nowhere in this file. The
comment is the only thing the test reads for the pins, so historical mentions in the
prose ("left this list at v1.4.0") never trip it; the test also requires each pinned
value to appear somewhere in the prose, so updating the comment alone is not enough.
This snapshot went stale after six syncs in a row before the test existed (#433).

<!-- rhiza-current: ref=v1.18.1 rhiza-task=1.21.0 pytest-rhiza=0.12.1 -->

The authoritative, machine-generated list is the `files:` block of
[`.rhiza/template.lock`](.rhiza/template.lock), refreshed on every sync. Current
snapshot:

### Root
`.bandit`, `.editorconfig`, `.gitignore`, `Makefile`, `.python-version`, `cliff.toml`,
`LICENSE`, `SECURITY.md`, `pytest.ini`, `ruff.toml`

(`.pre-commit-config.yaml` **used to be** on this list and is now excluded — see
[Excluded from sync](#excluded-from-sync). The root `Makefile` left this list at
**v1.4.0** and came back at **v1.5.1**: it is template-owned again, and `local.mk` is
where repo-specific targets go — see [The task runner replaced the make
layer](#the-task-runner-replaced-the-make-layer).)

> **`SECURITY.md` is managed but not verbatim.** It carries ~51 lines this repo wrote
> and the template does not ship: an `## SBOM Retrieval` section plus its summary
> bullet, added in #139, with `gh release download` and `curl` examples hard-coded to
> `Jebel-Quant/rhiza-hooks`. It survives because `.rhiza/template.lock` records
> `strategy: merge`, which has preserved it across the v0.19.3 (#197), v1.2.0 (#263) and
> v1.5.1 (#373) syncs.
>
> Nothing enforces that. `check-managed-files` diffs *staged changes* against `HEAD`, so
> it blocks a new edit but cannot see divergence that is already committed — this
> arrangement is invisible to every gate, which is why it is written down here.
> **Check the section is still present after the next sync** (`grep -c 'SBOM Retrieval'
> SECURITY.md`), and if merge ever drops it, the fix suggested in #368 is to move
> `SECURITY.md` into `exclude:` and own it outright, as this repo does for
> `.github/CONFIG.md` — but **verify such an entry actually bites before relying on it.**
> The sync matches `exclude:` against a file's *source* path inside the template clone,
> and this file is bundle-sourced (`bundles/legal/SECURITY.md`), so source != destination.
> `.github/CONFIG.md` is bundle-sourced too (`bundles/github/.github/CONFIG.md`), so it
> is not by itself evidence that the mechanism works on a file upstream is actively
> editing.
>
> The current lock argues the other way. Its `files:` block lists every file the selected
> bundles own **except** `.github/CONFIG.md` and `.pre-commit-config.yaml` — so the sync
> recorded that it did not place either, which it can only have decided from the
> destination path. That is a behaviour change: the failure mode this warning describes had
> the excluded paths listed under `files:` and staged into the PR. It is no longer a hand
> observation — `test_live_exclusions_kept_their_file_out_of_the_last_sync` in
> `tests/meta/test_template_exclude_parity.py` re-checks it after every sync, which is the
> closest a test gets to "does it bite" without running one.
>
> **The stale ClusterFuzzLite bullet is gone**, forward-ported out in #371 ahead of the
> ref bump (upstream #1568 deleted it on 2026-08-20) with a one-off
> `SKIP=check-managed-files`. Since that hook diffs *staged* changes against `HEAD`, the
> committed state needed no waiver and CI was unaffected — prefer that to a `--allow`
> entry, which would waive the file indefinitely.
>
> **The bump has since happened**: #373 synced to `v1.5.1`, which carried the same
> deletion, so the forward-port was the no-op it was designed to be. The SBOM section has
> survived every sync since, up to and including `v1.18.1`
> (`grep -c 'SBOM Retrieval' SECURITY.md` → 2). That is a run of data points for
> `strategy: merge` and none at all for the `exclude:` route above — still verify that
> actually bites before relying on it. Keep re-running the grep after each sync.

### `.claude/`
There is no `.claude/` directory. The template does not sync one at the pinned `ref:` —
the lock's `files:` block lists no path under it — and nothing local has recreated it
(the untracked `settings.local.json` this section used to mention is gone too). The
`commands/rhiza_*.md` files it once listed are gone; that functionality now lives in the `rhiza-claude` plugin as skills
(`/rhiza:update`, `/rhiza:quality`, `/rhiza:book`), which are installed per-developer
rather than synced into the repo.

### `.github/`
- Workflows: `rhiza_benchmark.yml`, `rhiza_book.yml`, `rhiza_ci.yml`,
  `rhiza_codeql.yml`, `rhiza_marimo.yml`,
  `rhiza_release.yml`, `rhiza_scorecard.yml`, `rhiza_sync.yml`, `rhiza_weekly.yml`
  (`rhiza_mutation.yml` and `rhiza_fuzzing.yml` are absent because the template
  retired both; the `exclude:` entries that used to keep them out were pruned in #375)
- `dependabot.yml`, `release.yml`, `secret_scanning.yml`
- `PULL_REQUEST_TEMPLATE.md` (the template dropped the lowercase
  `pull_request_template.md` at v1.3.4 and has since shipped this one again)
- `rulesets/main-branch-protection.json`, `rulesets/tag-protection.json`

(`CONFIG.md` **used to be** on this list and is now excluded — see [Excluded from
sync](#excluded-from-sync). `DISCUSSION_TEMPLATE/` and `ISSUE_TEMPLATE/` were excluded
too until #374; the template stopped shipping them, so nothing restores them now.)

> This snapshot reflects the files synced at the pinned `ref:` (currently
> `v1.18.1`); the `files:` block of `.rhiza/template.lock` is the authoritative
> list, and it *is* what is on disk. The excluded paths are not in it — the
> lock records them under its own top-level `exclude:` key instead — so a path's
> absence from `files:` does not by itself mean the template never offered it.
> Cross-check `exclude:` in [`.rhiza/template.yml`](.rhiza/template.yml).

### `.rhiza/` (the sync engine — treat the whole directory as managed)
- `semgrep.yml`
- **Owned by you:** `.rhiza/template.yml` (and `.rhiza/template.lock`, which the
  tool regenerates).

That is the whole directory — three files, of which only `semgrep.yml` is synced.
`ls -R .rhiza/` is the quickest way to check this section has not gone stale again.

(`CODE_OF_CONDUCT.md` and `CONTRIBUTING.md` **used to be** on this list. The template moved
both to `docs/` at `v1.18.1`. The repo-specific sections of the old `CONTRIBUTING.md` are
now [Release process](#release-process) and [Security posture](#security-posture-openssf-scorecard).)

(`scripts/release_publish.py` **used to be** on this list. The `v1.18.1` sync deleted it:
`rhiza_release.yml` now runs the same publisher guards as `rhiza-task` tasks.)

(`.env` and `.gitignore` **used to be** on this list. They were excluded here first, and
the template has since stopped shipping either, which is why the two `exclude:` entries
were pruned — see [Excluded from sync](#excluded-from-sync).)

`rhiza.mk` and `make.d/*.mk` were on this list until the **v1.4.0** sync deleted the
whole synced make layer — see [The task runner replaced the make
layer](#the-task-runner-replaced-the-make-layer).

`tests/**` (the synced template test-suite), `assets/` and `completions/` were on
this list until the **v1.3.4** sync deleted all three — see [The rhiza checks are a
dependency, not a directory](#the-rhiza-checks-are-a-dependency-not-a-directory).

### `docs/`
`docs/CODE_OF_CONDUCT.md`, `docs/CONTRIBUTING.md`, `docs/development/rhiza.md`,
`docs/index.md`, `docs/mkdocs-base.yml`

(`docs/assets/rhiza-logo.svg`, `docs/development/MARIMO.md` and `docs/development/TESTS.md`
**used to be** on this list. The template stopped shipping all three, so the sync deleted
them: `docs/assets/` no longer exists at all, and the single `docs/development/rhiza.md`
replaced the two development notes. `mkdocs.yml`'s `nav` is repo-owned and lists none of
the three, `rhiza.md` included — `book-nav` checks that every nav entry resolves, not the
reverse, so an unlisted synced doc is not a failure.)

### Excluded from sync

`.rhiza/template.yml` excludes two paths. If another synced file needs to be
dropped locally, add it under `exclude:` there and re-sync.

**A dead entry is now a test failure.** `tests/meta/test_template_exclude_parity.py`
fetches the template at the `ref:` this repo pins, expands `profiles:` + `templates:` to
their bundles, enumerates the files those bundles own (`bundles/<bundle>/…` in the
template repo), and fails when an `exclude:` entry matches none of them — the audit #374
and #375 did by hand. It accepts either spelling of a path, the source
(`bundles/legal/SECURITY.md`) or the destination (`SECURITY.md`), because the sync has
been seen matching each; the claim it makes is only that the entry still names a shipped
file, which is necessary for it to bite but not sufficient. A second test uses
`.rhiza/template.lock` for the one question the lock does answer — whether an exclusion in
force at the last sync kept its file out of `files:`. See #378.

> It excluded eight until #374 and #375 pruned the four the template had stopped
> shipping: `.github/workflows/rhiza_mutation.yml` and `.github/workflows/rhiza_fuzzing.yml`
> (both retired upstream), and `.github/DISCUSSION_TEMPLATE/` and `.github/ISSUE_TEMPLATE/`
> (the generic forms are gone upstream, so nothing restores them any more — GitHub falls
> back to a free-text issue body, which is what this repo wanted; Discussions are *not*
> enabled here, so issues are the only intake — see [Discussions are
> off](#discussions-are-off)). The new test then found two more — `.rhiza/.env` and `.rhiza/.gitignore`, neither
> of which exists anywhere in the template — and #378 pruned those.
> **`.rhiza/template.lock` lags by design**: it records the `exclude:` list as it stood at
> the last sync, so it disagrees with `template.yml` for as long as a hand edit sits there
> unsynced. The two agree today — both name the same two paths, as of the `v1.18.1`
> sync — but that is timing, not an invariant. `template.yml` is the
> authority, which is why the parity test reads it and the remote rather than the lock.

**`.pre-commit-config.yaml`** — this repo *is* rhiza-hooks. The template's copy
consumes the hooks through a published `rev:`, which is right for the ~26
downstream consumers but wrong here on two counts: at the moment a release is
cut the pinned tag does not exist yet, so a release PR could never go green,
and the pin silently drifts on every release (it sat at `v0.7.0` through
`v0.8.0`). The local copy uses `repo: local` instead — no rev, and the hooks
run against the working tree rather than the last release. **Consequence: this
file is now yours.** Upstream improvements to the shared hook list (ruff,
bandit, markdownlint, …) no longer arrive by sync and must be ported by hand.

(**`.rhiza/.env` and `.rhiza/.gitignore`** were entries until #378, and the reason they
are gone is not the reason the two above are listed. `.env` only ever set
`SOURCE_FOLDER=src` and `MARIMO_FOLDER=docs/notebooks` — exactly the defaults of the make
layer that then read them, so it set nothing that was not already set.
`.rhiza/.gitignore` was a single `!.env` rule, there only to
re-include `.env` against the root `.gitignore`'s `.env` line. The template stopped
shipping both — upstream's `core` bundle now says in as many words that it ships no
`.rhiza/.env` — so the entries suppressed nothing and the new parity test flagged them.

The file itself is still *supported*: it is **layer 2 of rhiza-task's resolution order**
(defaults → `.rhiza/.env` → `pyproject.toml` → `RHIZA_*` environment), outranked by
`[tool.rhiza-task]` in `pyproject.toml` rather than the reverse. There simply is not one
here, which is why that table is the only override layer and carries every setting
differing from a CLI default. Add a `.env` only to set something `pyproject.toml` cannot —
and `git add -f` it, because with `.rhiza/.gitignore` gone the root `.gitignore`'s `.env`
line matches it.)

(**`.github/DISCUSSION_TEMPLATE/` and `.github/ISSUE_TEMPLATE/`** were the fourth and
fifth entries until #374. They were excluded *and deleted*: the generic forms ask for a
project version and a reproduction script, which is the wrong intake for a hook provider
— what matters is the hook id, the pinned `rev:` and whether it ran under pre-commit or
prek — and a hand-ported second copy was not worth maintaining. Upstream then retired the
forms itself, so the entries had nothing left to suppress. GitHub still falls back to a
free-text issue body, which is the intended state. Discussions are a different matter —
they are off, see [Discussions are off](#discussions-are-off).)

**`.github/CONFIG.md`** — repo metadata recording which secrets and variables CI
wants; excluded so this repo owns the wording.

`tests/meta/test_pre_commit_template_parity.py` enforces that port: it fetches the
template's `.pre-commit-config.yaml` **at the `ref:` this repo pins** and fails when a
hook id declared there is missing here. It compares ids, not `rev:` pins (renovate bumps
those per repo), and allows extra local hooks, so the intended `repo: local`-versus-`rev:`
difference never fires. A hook that genuinely cannot apply here goes in that file's
`_WAIVED` map with its reason, and the waiver's premise is itself re-checked. When the
check was added it immediately found `shellcheck` missing. See #293, #299.

Hook entries mirror `.pre-commit-hooks.yaml`, so a new hook must be added in both — plus
a console script in `[project.scripts]`, which `tests/meta/test_pre_commit_manifest.py`
checks in both directions.

Mutation testing is now gone from every layer, so nothing here needs an `exclude:` entry
for it: `rhiza_mutation.yml` was retired upstream, `rhiza-task` 1.21.0 defines no `mutation`
task (`make help` lists none under *Testing extras*), and `docs/development/TESTS.md` —
which carried the section describing it — is no longer synced.

> Tests owned by bundles this repo does **not** select (e.g. `gh-aw`, `lfs`)
> are never synced in the first place, so they need no `exclude:` entry.

## The task runner replaced the make layer

Up to **v1.3.x** the template synced a makefile layer — `.rhiza/rhiza.mk` plus ten
fragments under `.rhiza/make.d/`, ~1023 lines. **v1.4.0 deleted all of it.** The gates now
come from the [`rhiza-task`](https://pypi.org/project/rhiza-task/) CLI, and the root
`Makefile` is a short template-owned shim in front of it: a catch-all `%: $(UVX) FORCE`
rule forwards each target to `uvx $(RHIZA_TASK) $@`, and `RHIZA_TASK ?= rhiza-task@1.21.0`
in that file is the entire version contract, in place of a template ref plus eleven synced
`.mk` files. The pin travels with the sync, so moving a repo's gates forward is a `ref:`
bump rather than a per-repo hand edit. **Consequence: do not edit `Makefile` here** —
`check-managed-files` will reject it, and the next sync would overwrite it anyway.
(It was briefly repo-owned and printed by `uvx rhiza-task shim > Makefile` across the
v1.4.x releases; v1.5.1 (#373) reverted that, because a generator writes the version of
whichever CLI happened to run it and every consumer silently lagged.)

`make` is still the front door: every target this file and the README document works
unchanged. It just no longer *contains* anything.

**Consequences worth knowing before you go looking for something:**

- **`.rhiza/` holds no build machinery at all** — just the files listed above. If a
  document tells you to read `rhiza.mk` or a `make.d/*.mk` fragment, that document is
  stale (this one was; see #361).
- **Settings live in `[tool.rhiza-task]` in `pyproject.toml`.** Resolution order is
  defaults → `.rhiza/.env` → `pyproject.toml` → `RHIZA_*` environment. There is no
  `.rhiza/.env` here, so that table is the only override layer, and every key in it is
  annotated with why it differs from the CLI default. `uvx rhiza-task print <setting>`
  shows what one resolves to.
- **`make help` is not a static list.** It runs `uvx rhiza-task list`, so it reports what
  the pinned CLI actually defines — 43 tasks across eight sections under rhiza-task
  1.21.0, far more than the old makefile exposed. Read it rather than guessing a target
  name.
- **Two probes that used to work now mislead.** `test -f .rhiza/rhiza.mk` is not a test of
  whether the repo is synced — it always fails now — and `make -n <target>` always
  succeeds, because the catch-all resolves any name. Neither tells you anything. Use
  `.rhiza/template.lock` for the first and `make help` for the second.
  (`/rhiza:quality` 0.9.0 gets both wrong: Jebel-Quant/rhiza-claude#212, #213.)
- **The shim bootstraps `uv` itself.** `$(UVX)` is a *file* target: when `uvx` is not on
  PATH the Makefile curls the astral installer into `./bin` and prepends that directory to
  `PATH` (exported, so task bodies reaching for bare `uv` find it too). `UV` resolves the
  same way, with an empty recipe so the catch-all does not mistake the path for a task
  name. Nothing else needs installing first — `make <anything>` works on a bare checkout.
- **`make <typo>` is forwarded, not caught.** The CLI's "unknown task" error is the
  backstop, so a mistyped target fails there rather than at make. It is also why
  `check-makefile-targets` and `check-workflow-make-targets` were removed: against a
  makefile carrying a catch-all, the literal target list is `help`, `FORCE` and
  `Makefile`, so both hooks could only stand down and say nothing.

## The rhiza checks are a dependency, not a directory

Up to **v1.3.3** the template synced its own test-suite into `.rhiza/tests/` — seven
files (`conftest.py`, `test_pyproject.py`, `test_readme.py`, `test_readme_validation.py`,
`test_docstrings.py`, `test_release_tags.py`, `README.md`) that `make rhiza-test` pointed
pytest at. **v1.3.4 deleted all seven** (upstream #1540). The same checks now ship as the
**`pytest-rhiza`** package on PyPI, and the sync also dropped `.rhiza/completions/`,
`.rhiza/assets/rhiza-logo.svg` and `.github/pull_request_template.md`.

`make rhiza-test` now runs module names rather than paths. The task lives in `rhiza-task`
and resolves the same five internally:

```
pytest_rhiza.checks.test_readme      pytest_rhiza.checks.test_release_tags
pytest_rhiza.checks.test_pyproject   pytest_rhiza.checks.test_docstrings
pytest_rhiza.checks.test_readme_validation
```

Run `make rhiza-test` and read the echoed command line to see the current set — the task
prints the full `uv run --with pytest-rhiza==… pytest --pyargs …` invocation, which is
authoritative in a way this list cannot be.

- **Nothing to add to `pyproject.toml`'s dependencies.** The pin is provisioned on the
  fly, which is also why there is no `.rhiza/tests` carve-out for deptry — there is no
  longer a folder for deptry to resolve against the manifest.
- **The version is pinned by you, in `[tool.rhiza-task]`.** The `pytest-rhiza` key in
  `pyproject.toml` sets `pytest-rhiza==0.12.1`. That is not merely newer than the CLI's
  own default — at least 0.6.0 is *required* by this repo's dynamic `[project].version`
  (#391): 0.6.0 is the first release whose `test_pyproject` skips the assertions that read a written
  version, and under the older pin three of them fail outright. Change it there — that
  table is the only override layer this repo has, there being no `.rhiza/.env`.
- **The opt-in checks run in `make test`, not in `make rhiza-test`.** rhiza-task selects only
  the five modules above. `tests/meta/test_pytest_rhiza_opt_in.py` runs `test_code_size`,
  `test_docs`, `test_imports` and `test_test_suite` at the same pin. A new test that can skip
  has to be listed with its reason under `tests-may-skip` in `[tool.pytest-rhiza]`.
- **A leftover `.rhiza/tests/` directory is inert but noisy.** `rhiza-test` checks for it
  and prints a WARN telling you to `git rm -r .rhiza/tests`; nothing runs whatever is in
  there. A local checkout that predates the v1.3.4 sync keeps the directory alive through
  its `__pycache__`, which git never tracked and therefore the sync never deleted —
  `rm -rf .rhiza/tests` clears the warning.
- **`tests/test_rhiza_packaging.py` is template-owned** despite living in your `tests/`.
  It is in the lock's `files:` list (it was before v1.3.4 too), so `check-managed-files`
  rejects a commit that edits it. Deliberately fixture-free, so it does not depend on
  anything `pytest-rhiza` contributes.
- **`tests/test_rhiza_imports.py` is template-owned too**, added by the **v1.15.2** sync.
  It imports every module under `src/` one at a time, and its real job is in
  `make test-minimal`, which runs it with only the core dependencies installed, so a
  module-level import of an optional package fails there instead of on a user's bare
  install.

## Release process

Releases are tag-driven:

1. The release process folds a regenerated `CHANGELOG.md` into the version-bump commit,
   then creates and pushes the version tag.
2. The tag triggers `.github/workflows/rhiza_release.yml`.
3. The workflow builds artifacts, generates an SBOM, and drafts the GitHub release.

PyPI publishing is deliberately disabled in this repository. `pyproject.toml` includes the
classifier `Private :: Do Not Upload`, and the release workflow treats it as a kill-switch
to skip the PyPI publish step. This is expected behavior, not a release failure.

## Security posture (OpenSSF Scorecard)

This project tracks its security posture with the
[OpenSSF Scorecard](https://securityscorecards.dev/). The README badge shows the latest score.

**Target:** every individual check should score ≥ 8 / 10.

The checks below the target are tracked as open issues (search the
[issue tracker](https://github.com/Jebel-Quant/rhiza-hooks/issues) for `label:security` or
the check name):

| Check              | Notes                                                |
|--------------------|------------------------------------------------------|
| Token-permissions  | Workflows should declare minimum required permissions |
| Dependency-pinning | Third-party actions should be pinned by commit SHA   |
| Branch-protection  | Branch-protection rules should enforce PR reviews    |

When a check reaches ≥ 8 its row is removed from this table. The Scorecard workflow is
`.github/workflows/rhiza_scorecard.yml`.

## Discussions are off

`gh repo view --json hasDiscussionsEnabled` reports `false`: this repo has no Discussions
tab, and it never has. Issues are the only intake, which is why README's *Getting help*
section points questions, bug reports and feature requests all at `issues/new`.

It said otherwise until the weekly link check caught it. README had advertised GitHub
Discussions since #156 (a `…/rhiza-hooks/discussions` link, left unlinked here on
purpose), and this file called them the fallback for the retired `DISCUSSION_TEMPLATE/`.
Both were aspirational, and the link 404'd for as long as it existed. Only
`rhiza_weekly.yml` notices — lychee runs over README on a schedule, not on PRs, so
nothing in the normal gate sequence sees a dead external link. **If Discussions are ever
enabled, this section and the README bullet both need updating.**

## Locally owned (safe to edit)

Everything **not** listed above — notably `pyproject.toml`, `README.md`, `uv.lock`,
`src/rhiza_hooks/`, your own `tests/`, project-specific docs, and
`.rhiza/template.yml`. The root `Makefile` is **not** in this list: it is template-owned.
Repo-specific *targets* go in `local.mk`, which the shim `-include`s and which wins over
its catch-all rule (an explicit rule beats a pattern rule); anything with a `##` comment
there is listed by `make help` under "Repo-owned targets". Repo-specific *tasks* — as
opposed to make targets — go in a `rhiza_task.tasks` entry point. Nothing goes below the
shim in `Makefile` itself: the file is synced, so the next `/rhiza:update` overwrites
whatever was appended to it.

## Local-dev gotcha: template-remote tags in your local tag namespace

If you add a git remote for the template repo (e.g. `git remote add rhiza
…jebel-quant/rhiza`), a plain `git fetch` pulls that remote's release tags (`v1.8.0`, and
every earlier one) into your local tag namespace, where they mix with this repo's own
and can outrank them. They are template tags, not rhiza-hooks tags.

**This no longer fails a test.** It used to break
`pytest_rhiza.checks.test_pyproject::TestGitTagVersion`, which compared the
highest version-sorted `v*` tag against `[project].version`. Since #391 that version is
dynamic — derived from the git tag by hatch-vcs — so `pytest-rhiza` (0.6.0 onward) skips the
assertion outright (`[project].version is dynamic — no written version to compare against
git`), one of six such skips `make rhiza-test` now reports. The one remaining tag check,
`test_release_tags::test_latest_tag_is_reachable_from_a_branch`, asks about reachability
rather than equality: it skips when the tagged commit is not present locally, and finds a
containing branch when it is, since `git branch -a` counts the template's own
remote-tracking branch.

It is still worth avoiding: a polluted namespace misleads anything that reads "the latest
tag" by version sort. `git describe`, which drives the built version and bump-my-version's
fallback, walks reachability instead and is unaffected. To clean the tags up (reversible —
`git fetch rhiza --tags` restores them):

```sh
# delete every local tag that is NOT on origin (rhiza-hooks)
comm -23 <(git tag | sort -u) \
         <(git ls-remote --tags origin | sed 's#.*refs/tags/##' | grep -v '\^{}' | sort -u) \
  | xargs -r git tag -d
```

Prefer fetching the template with `git fetch rhiza --no-tags` to avoid the
pollution in the first place.

## Local-dev gotcha: a new `src/` module must be `git add`ed before `make test`

`tests/meta/test_pre_commit_manifest.py::test_manifest_hooks_run_through_pre_commit_try_repo`
fails when you add a module under `src/rhiza_hooks/` and have not staged it yet —
even though the module is on disk and every other test passes.

`pre-commit try-repo` builds its shadow repo from **git**, not from the working
tree, so an untracked file is absent from the package pre-commit installs into the
hook environment. Any hook importing it dies with
`ModuleNotFoundError: No module named 'rhiza_hooks._your_new_module'`, while the
rest of the suite — which imports from the working tree — is perfectly happy. The
failure therefore points at the hook rather than at the staging area.

```sh
git add src/rhiza_hooks/_your_new_module.py
```

CI never hits this: it checks out a commit, where nothing is untracked by
definition. It bites during a local refactor that extracts a helper module — see
#324/#326, where the split of `check_bumpversion_config.py` (since removed) hit it. The test now
detects the combination and names the untracked files in its failure message, so
you should not have to rediscover this; the section stays as the explanation of
*why* staging is what fixes it.
