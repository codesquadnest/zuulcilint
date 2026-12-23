[![Poetry](https://img.shields.io/endpoint?url=https://python-poetry.org/badge/v0.json)](https://python-poetry.org/)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Known Vulnerabilities](https://snyk.io/test/github/codesquadnest/zuulcilint/badge.svg)](https://snyk.io/advisor/python/zuulcilint)
![CodeRabbit Pull Request Reviews](https://img.shields.io/coderabbit/prs/github/codesquadnest/zuulcilint)

# zuulcilint

zuulcilint is a linter for [Zuul CI](https://zuul-ci.org/) configuration files.
It validates your Zuul YAML (jobs, nodesets, pipelines, projects, secrets,
semaphores, ...) against a JSON Schema and runs a few extra sanity checks, so
mistakes are caught locally or in CI before they reach your Zuul deployment.

The bundled schema follows **Zuul 15.1.0**. It covers every object Zuul accepts in
`zuul.d` / `.zuul.yaml` (`job`, `nodeset`, `secret`, `semaphore`, `queue`, `pragma`,
`project`, `project-template`, `pipeline`, `image`, `flavor`, `label`, `section` and
`provider`) and the pipeline triggers, reporters and requirements of the in-tree drivers
(gerrit, github, gitlab, pagure, git, zuul, timer, mqtt, smtp, sql, elasticsearch).
Driver-specific attributes of `section` and `provider` (for example `region` or
`launch-timeout`) are accepted without validation. Tenant configuration
(`tenant`, `authorization-rule`, `api-root`, ...) is not part of `zuul.d` and is rejected.

### Schema version / upgrading

A weekly workflow (`.github/workflows/zuul-schema-watch.yml`) compares the Zuul version
named in the schema title with the latest stable `zuul` release on PyPI and opens an
issue when a newer one exists. You can run the same check locally with
`python -m scripts.check_zuul_release`.

zuulcilint 1.4.0 and earlier bundled a schema for Zuul 11.2.0. The Zuul 15.1.0 schema
follows Zuul's own configuration loader more closely, so some configurations that
passed before are now reported. Each of these is also rejected by Zuul 15.1.0:

- jobs: `host-vars` / `group-vars` values that are not mappings (`host-vars: {node: 1}`);
  variable names that are not valid Ansible names in `vars`, `extra-vars`, `host-vars`,
  `group-vars` and secret aliases (`my-var`, `1var`); `deduplicate` values other than a
  boolean or `auto`; a numeric `override-checkout` (quote it: `"1.0"`);
  `ansible-version: 9` (Zuul 15.1.0 supports 11 and 13); unknown keys in `roles`,
  `required-projects`, `dependencies` and `semaphores` entries; a `name` in an inline
  nodeset
- nodesets: a node without `label`, node or group names `localhost`, names containing
  `/` or starting with `.`, a nodeset with neither `nodes` nor `alternatives` (or with
  both), nested `alternatives`, unknown keys
- `semaphore.max` that is not an integer; unknown keys in `queue` and `pragma`;
  `dependencies-by-topic` without `allow-circular-dependencies: true`; queue `type`
  together with `per-branch`
- projects and templates: unknown keys in a project pipeline, a `name` inside a job
  variant, more than one job in one job-list entry, invalid variable names in `vars`,
  project-only keys (`templates`, `branches`, `merge-mode`, `default-branch`) in a
  `project-template`
- pipelines: unknown keys (including `pipeline.variant-description`, which Zuul documents
  but its loader rejects), `window-floor`, `window-*-factor` or
  `disable-after-consecutive-failures` below 1, unknown keys in trigger entries, the
  `status-url` option of the GitHub reporter
- extra keys next to the object name in a top-level item (`- {job: ..., foo: ...}`)

The new object types are validated too; for example `flavors` in a `provider` is
rejected (flavors belong in a `section`), as Zuul does.

If you run an older Zuul (for example Zuul 12 to 14 with `ansible-version: 9`), keep
using the schema that matches it: pass your own schema file with
`--schema path/to/zuul-schema.json`, for example the one bundled with zuulcilint 1.4.0.

Useful Zuul CI references:

- [Zuul documentation](https://zuul-ci.org/docs/zuul/latest/)
- [Project configuration](https://zuul-ci.org/docs/zuul/latest/config/index.html)
- [Job definitions](https://zuul-ci.org/docs/zuul/latest/config/job.html)
- [Nodesets](https://zuul-ci.org/docs/zuul/latest/config/nodeset.html)
- [Semaphores](https://zuul-ci.org/docs/zuul/latest/config/semaphore.html)

## Installation

With pip:

``` bash
pip install zuulcilint
```

With [Poetry](https://python-poetry.org/), from a clone of this repository:

``` bash
poetry install
poetry run zuulcilint --help
```

## Validate from the command line

``` text
usage: zuulcilint [-h] [--version] [--check-playbook-paths] [--schema SCHEMA]
                  [--ignore-warnings] [--warnings-as-errors] [--config PATH]
                  [--output-format {text,json,yaml}] [--output-file PATH]
                  file [file ...]

positional arguments:
  file                  file(s) or paths to lint

options:
  -h, --help            show this help message and exit
  --version             show program's version number and exit
  --check-playbook-paths, -c
                        check that playbook paths are valid
  --schema SCHEMA, -s SCHEMA
                        path to Zuul schema file
  --ignore-warnings, -i
                        ignore warnings
  --warnings-as-errors  handle warnings as errors
  --config PATH         path to a zuulcilint config file (overrides
                        auto-discovered configs)
  --output-format {text,json,yaml}
                        report format: text (default, human-readable) or a
                        machine-readable json/yaml report (inferred from
                        --output-file's extension when omitted)
  --output-file PATH    write the json/yaml report to PATH instead of stdout
```

### Usage examples

``` bash
# Lint a single file
zuulcilint .zuul.yaml

# Lint a directory (all Zuul YAML files found are checked)
zuulcilint zuul.d/

# Also verify that playbooks referenced by jobs exist on disk
zuulcilint --check-playbook-paths zuul.d/ playbooks/

# Fail the run on warnings too (useful in CI)
zuulcilint --warnings-as-errors zuul.d/

# Hide warnings
zuulcilint --ignore-warnings zuul.d/

# Use an explicit configuration file
zuulcilint --config .zuulcilint.yaml zuul.d/

# Machine-readable report on stdout (human output goes to stderr)
zuulcilint --output-format json zuul.d/ > report.json

# Write a YAML report to a file (format inferred from the extension)
zuulcilint --output-file report.yaml zuul.d/
```

Using Poetry (from a clone of this repository):

``` bash
poetry install
poetry run zuulcilint .zuul.yaml
poetry run zuulcilint --check-playbook-paths zuul.d/
poetry run zuulcilint --warnings-as-errors zuul.d/
```

The exit code is non-zero when errors are found. A path given on the command line
that does not exist is reported as a warning and the other paths are still linted;
the run fails if none of the given paths exists, or with `--warnings-as-errors`. See
[docs/configuration.md](docs/configuration.md) for the optional configuration
file (rule severities, include/exclude globs, ...).

### Machine-readable output

`--output-format json` or `--output-format yaml` emits a report meant for
tools. Without `--output-file` the report is written to stdout and the usual
human-readable output is moved to stderr; with `--output-file PATH` the report
goes to `PATH` and the console output is unchanged. When `--output-format` is
omitted, the format is inferred from the file extension (`.json`, `.yaml`,
`.yml`). Exit codes are the same as for text output.

``` json
{
  "passed": false,
  "summary": {"errors": 1, "warnings": 1},
  "findings": [
    {"file": "zuul.d/jobs.yaml", "rule": "schema", "message": "['install-docker'] is not valid under any of the given schemas", "path": [1, "job", "roles"], "hint": "job.roles[0]: 'install-docker' is not of type 'object'", "severity": "error"},
    {"file": "zuul.d/base.yaml", "rule": "check-duplicated-jobs", "message": "duplicate job: base", "job": "base", "references": [{"file": "zuul.d/base.yaml", "job": "base"}, {"file": "zuul.d/jobs.yaml", "job": "base"}], "severity": "warning"}
  ]
}
```

Each finding has `file`, `rule` (`schema`, `yaml-syntax`, `file-extension`, `path`, a
configurable rule name, or one of the run-stopping errors below), `message` and
`severity`; schema errors also carry the `path` inside the document. When a schema
error comes from a choice between alternatives (`anyOf`/`oneOf`, reported as "... is
not valid under any of the given schemas"), the finding also has an optional `hint`:
the most specific failure found inside the alternatives, as `<location>: <message>`
(message capped at 200 characters). The text output prints the same text on a `Hint:`
line. It is a heuristic: for pipeline triggers, reporters and requirements, where the
driver of a connection is unknown, it can point at another driver's schema. Findings of
the configurable rules also carry `references`, every `{file, job}` involved
(sorted by file, then job), and `job` when known; their `file` and `job` are
those of the first reference. For a duplicated job the references are the files
defining it; for a missing nodeset or secret, a duplicate semaphore or an invalid
playbook path they are the jobs (and their files) referencing it. `file` is
`null` only when it cannot be known (e.g. a run that stopped early without
one). Severities follow the configuration file, `--warnings-as-errors` and `--ignore-warnings` exactly as
the text output does.

A report is also written when the run stops early, so tools always get a
parseable result and an `--output-file` left by an earlier run is overwritten.
Such a report has `"passed": false` and lists the errors found so far plus the
one that stopped the run, at `error` severity: `yaml-syntax` (a file that cannot
be parsed), `config` (an invalid or missing configuration file), `path` (none of
the paths given on the command line exists, or one cannot be accessed) or `schema-file` (a missing or
invalid `--schema` file) or `schema` (a data file that is not a Zuul
configuration). The exit status is 1 and the message is still printed
on stderr.

### Warnings

By default the following findings are reported as warnings. Use
`--ignore-warnings` to hide them, `--warnings-as-errors` to make them fail the
run, or tune them per rule in the [configuration file](docs/configuration.md).

| Warning | Rule | Rationale |
|---------|------|-----------|
| File extension | n/a | Zuul files should use the `.yaml` extension. A `.yml` file is reported and **skipped entirely**: it is not validated against the schema and no rule checks run on it. |
| Missing path | n/a | A path given on the command line does not exist, for example a typo or an optional directory. It is skipped and the other paths are linted. If none of the given paths exists, the run fails instead. |
| Duplicate job | `check-duplicated-jobs` | The same job name is defined in more than one scanned file. Zuul merges job variants by name, so an accidental duplicate can silently change job behavior depending on file order. |
| Inexistent nodeset | `check-inexistent-nodesets` | A job references a nodeset (or node) that is not defined in the scanned files. Zuul rejects the configuration when it loads it. Only nodesets referenced by name are checked: a nodeset written inline in the job (a mapping with `nodes`) is not a reference (named `alternatives` of an inline nodeset are). Node names also count as known nodesets, so the check is deliberately lenient. It may be a false positive if the nodeset is defined in another repository or in the Zuul tenant config. |
| Inexistent secret | `check-inexistent-secrets` | A job's `secrets` entry (a string, or the `secret` key of a dict entry) references a secret that is not defined in the scanned files. Zuul requires a job's secrets to be defined in the same project, so this usually means a typo. It may be a false positive if only part of the project's Zuul configuration is scanned (for example, secrets kept in a file excluded from the run, or in a `.yml` file, which is skipped). Set the rule to `disable` in the configuration file to opt out. |
| Secret naming | `check-secret-naming` | A defined secret's name does not match the configured naming pattern (by default `[a-z][a-z0-9_]*`: a lowercase letter followed by lowercase letters, digits and underscores, the underscore convention suggested in issue #23). Zuul secret names are free-form (dashes are valid), so this rule is **opt-in** (default `disable`); enable it and optionally set your own `pattern` in the [configuration file](docs/configuration.md#secret-naming-pattern). Each finding names the file defining the secret. |
| Invalid playbook path | `check-playbook-paths` | A `pre-run`, `run`, `post-run` or `cleanup-run` playbook does not exist on disk. Opt-in: `--check-playbook-paths` enables it and reports missing paths as **errors** (unless the config file sets `warning`); the default is `disable`. Paths are resolved relative to the current directory. |

The `check-duplicate-semaphore` rule (a job declaring the same semaphore both
at job level and in any playbook entry: `pre-run`, `run`, `post-run` or
`cleanup-run`, in string or dict form) is reported as an **error** by default, since
the semaphore would be acquired twice and can deadlock the job.

## Validate with pre-commit

Add the code below to your `.pre-commit-config.yaml` file:

``` yaml
  - repo: https://github.com/codesquadnest/zuulcilint.git
    rev: "1.5.0"
    hooks:
      - id: zuulcilint
```

## Validate with VS Code

To ease editing Zuul CI configuration file we added experimental support for
a Zuul JSON Schema. This should enable validation and auto-completion in
code editors.

For example on [VSCode](https://code.visualstudio.com) you can use the [YAML](https://marketplace.visualstudio.com/items?itemName=redhat.vscode-yaml) extension to use such a schema
validation by adding the following to `.vscode/settings.json`:

``` json
"yaml.schemas": {
  "https://raw.githubusercontent.com/codesquadnest/zuulcilint/main/zuulcilint/zuul-schema.json": [
      "*zuul-extra.d/***/*.yaml",
      "*zuul.d/**/*.yaml",
      "*zuul.d/**/**/*.yaml",
      "*/.zuul.yaml"
  ]
},
"yaml.customTags": [
  "!encrypted/pkcs1-oaep",
  "!encrypted/pkcs1-oaep sequence",
  "!override",
  "!override sequence",
  "!override mapping",
  "!inherit",
  "!inherit sequence",
  "!inherit mapping"
],
"sortJSON.orderOverride": ["title", "name", "$schema", "version", "description", "type"],
"sortJSON.orderUnderride": ["definitions"]

```
