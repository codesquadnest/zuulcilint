# zuulcilint Configuration File

zuulcilint supports an optional YAML configuration file for controlling linting behaviour without CLI flags.

## Resolution Order

Config sources are **mutually exclusive** — only the highest-priority source found is used. Resolution order (later/higher overrides earlier/lower):

1. `~/.zuulcilint.yaml` — user home (lowest priority)
2. `./.zuulcilint.yaml` — repository-level config, looked up in the **current working directory** (run zuulcilint from the repository root so it is found)
3. `--config <path>` — explicit path passed on the CLI (highest priority, overrides both above)

Only one config file is ever loaded. If `--config` is given, home and repo-level files are ignored. If a repo-level file exists, the home-level file is ignored.

## Config Format

Two formats are accepted:

**Flat (recommended):**
```yaml
version: 1
warnings-as-errors: false
include:
  - zuul.d/**
exclude:
  - tests/**
rules:
  check-playbook-paths: error
  check-duplicated-jobs: warning
  check-inexistent-nodesets: warning
  check-inexistent-secrets: warning
  check-duplicate-semaphore: error
  check-secret-naming: disable
```

**Wrapped (`zuulcilint:` key):**
```yaml
zuulcilint:
  version: 1
  rules:
    check-duplicated-jobs: error
```

Mixing both in the same file is rejected with an error.

## Fields

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `version` | integer | — | **Required.** Must be `1`. |
| `warnings-as-errors` | boolean | `false` | Treat all warnings as errors. Equivalent to `--warnings-as-errors`. CLI flag takes precedence. |
| `include` | list of globs | `[]` | Only lint files matching at least one pattern. Matched against repo-relative POSIX paths (e.g. `zuul.d/jobs.yaml`). |
| `exclude` | list of globs | `[]` | Skip files matching any pattern. Applied after `include`. |
| `rules` | mapping | see below | Per-rule severity overrides. |

## Rule Severities

Each rule accepts one of: `error`, `warning`, `disable`, either as a plain
string or as a mapping with a `level` key (`{level: warning}`). The mapping form
of `check-secret-naming` also accepts a `pattern` (see below).

| Rule | Default | Description |
|------|---------|-------------|
| `check-playbook-paths` | `disable` | Validate that playbook paths referenced in jobs exist on disk. Opt-in: also requires `--check-playbook-paths` CLI flag, or set to `error`/`warning` here to enable without the flag. |
| `check-duplicated-jobs` | `warning` | Detect jobs defined more than once across the scanned files. |
| `check-inexistent-nodesets` | `warning` | Detect jobs referencing nodesets that are not defined. |
| `check-inexistent-secrets` | `warning` | Detect jobs whose `secrets` reference a secret that is not defined in the scanned files. |
| `check-duplicate-semaphore` | `error` | Detect jobs that declare the same semaphore in both `semaphores` and any playbook entry (`pre-run`, `run`, `post-run`, `cleanup-run`). |
| `check-secret-naming` | `disable` | Opt-in. Detect defined secrets whose name does not match a naming pattern (see [Secret naming pattern](#secret-naming-pattern)). |

Setting a rule to `disable` skips it entirely — it produces no output and does not affect the exit code.

Each finding names where it comes from, in a stable (sorted) order. A missing
nodeset or secret, or a duplicate semaphore, is counted once per name and lists
every job and file referencing it, e.g. `ubuntu-jammy (job 'base' in
zuul.d/jobs.yaml)`; a duplicated job lists the files defining it, e.g.
`base (defined in zuul.d/a.yaml, zuul.d/b.yaml)`. An invalid playbook path is
counted once per distinct path, job and file, so a path listed twice by the same
job is reported once.

A nodeset written inline in a job (a mapping with `nodes`) is not a reference to
a named nodeset, so `check-inexistent-nodesets` does not report it; a nodeset
given by name, or a named entry of an inline nodeset's `alternatives`, is checked.

Promoting a default-`warning` rule to `error` causes a non-zero exit when that rule finds issues.

### Secret naming pattern

`check-secret-naming` checks the `name` of every secret defined in the scanned
files against a regular expression (Python `re` syntax). The **whole** name must
match, so `^`/`$` anchors are not needed. The default, `[a-z][a-z0-9_]*`,
encodes the underscore convention: a lowercase letter followed by lowercase
letters, digits and underscores (`site_credentials` passes, `site-credentials`
and `SiteCredentials` do not). Zuul itself accepts any name, which is why the
rule is disabled by default.

```yaml
version: 1
rules:
  check-secret-naming: warning          # default pattern
```

```yaml
version: 1
rules:
  check-secret-naming:
    level: error
    pattern: "[a-z][a-z0-9-]*"          # allow dashes instead
```

A pattern that is not a valid regular expression is a configuration error (exit
status 1). The pattern is
used as written, so avoid nested quantifiers such as `(a+)+`, which can take
exponential time on long names. Each finding names the secret and the file(s) defining it, e.g.
`Site-Creds (in zuul.d/secrets.yaml)`; in json/yaml reports the defining file is
the finding's `file`.

## CLI Flag Precedence

| Scenario | Behaviour |
|----------|-----------|
| `--warnings-as-errors` CLI flag | Always wins; config `warnings-as-errors: true` is equivalent |
| `--check-playbook-paths` CLI flag | Always runs the check; at `error` severity unless config sets the rule to `warning` (a config `disable` is overridden to `error`) |
| `--config <path>` | Used exclusively; home and repo-level configs are ignored |
| `--ignore-warnings` | Suppresses the warnings summary and keeps warnings from failing the run (unaffected by config); per-check progress output still lists findings |
| `--output-format json\|yaml` | The machine-readable report applies the same rule severities and flags as the text output. An invalid or missing config file still produces a report (`"passed": false`, one finding with rule `config`) and exit status 1 |

## Examples

### Promote all warnings to errors in CI
```yaml
version: 1
warnings-as-errors: true
```

### Lint only files in `zuul.d/`, skip test fixtures
```yaml
version: 1
include:
  - zuul.d/**
exclude:
  - tests/**
```

### Enable playbook path checking via config (no CLI flag needed)
```yaml
version: 1
rules:
  check-playbook-paths: error
```

### Disable a noisy check during migration
```yaml
version: 1
rules:
  check-inexistent-nodesets: disable
```
