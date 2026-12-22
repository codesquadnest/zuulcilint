"""Schema tests for the Zuul 15.1.0 configuration syntax.

Valid fixtures live in ``tests/schema_data``:

* ``zuul_15_1_0`` exercises attributes and objects added between Zuul 11.2.0 and 15.1.0.
* ``zuul_11_2_0`` is a regression set written for Zuul 11.2.0 that must keep validating.

The invalid cases below are inline so that each one breaks exactly one rule.
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import textwrap

import pytest
import yaml
from jsonschema import Draft201909Validator

import zuulcilint.__main__  # noqa: F401  (registers the !encrypted, !override and !inherit tags)
from zuulcilint.__main__ import main

ROOT = pathlib.Path(__file__).resolve().parent
SCHEMA_PATH = ROOT.parent / "zuulcilint" / "zuul-schema.json"
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
VALIDATOR = Draft201909Validator(SCHEMA)
VALID_FILES = sorted((ROOT / "schema_data").glob("*/*.yaml"))


def _errors(document: str) -> list:
    return list(VALIDATOR.iter_errors(yaml.safe_load(textwrap.dedent(document))))


def test_schema_is_valid_draft_2019_09():
    """The shipped schema is itself a valid draft 2019-09 schema."""
    Draft201909Validator.check_schema(SCHEMA)


def test_schema_title_and_version():
    """The schema states the Zuul release it follows and its own version."""
    assert "Zuul CI 15.1.0" in SCHEMA["title"]
    assert SCHEMA["version"] == "1.4.0"


def test_every_documented_node_has_a_description():
    """Every node with a title carries a non-empty description (the docs script fills them)."""
    missing = []

    def walk(node: object, path: str) -> None:
        if isinstance(node, dict):
            if node.get("description") == "":
                missing.append(path)
            for key, value in node.items():
                walk(value, f"{path}/{key}")
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, f"{path}/{index}")

    walk(SCHEMA, "")
    assert missing == []


@pytest.mark.parametrize("path", VALID_FILES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_valid_fixture_items(path: pathlib.Path):
    """Every item of the valid fixture files validates without errors."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, list)
    assert data
    for index, item in enumerate(data):
        errors = [e.message for e in VALIDATOR.iter_errors([item])]
        assert errors == [], f"item {index} ({next(iter(item))}): {errors}"


@pytest.mark.parametrize("directory", ["zuul_15_1_0", "zuul_11_2_0"])
def test_cli_reports_no_schema_errors_for_valid_fixtures(directory: str):
    """The CLI reports no schema or YAML errors for the valid fixture directories."""
    result = subprocess.run(
        ["python3", "-m", "zuulcilint", f"tests/schema_data/{directory}"],
        capture_output=True,
        check=False,
    )
    assert "Validation error" not in result.stderr.decode("utf-8")
    assert "YAML validation errors" not in result.stderr.decode("utf-8")


VALID_CASES = {
    "pipeline-window-for-independent": """
        - pipeline:
            name: check
            manager: independent
            window: 20
            window-increase-factor: 2
            trigger:
              gerrit:
                event: patchset-created
        """,
    "job-intermediate-false-without-abstract": """
        - job:
            name: j
            intermediate: false
        """,
    "job-intermediate-with-abstract": """
        - job:
            name: j
            intermediate: true
            abstract: true
        """,
    "project-pipeline-without-jobs": """
        - project:
            check:
              fail-fast: true
        """,
    "project-pipeline-empty": """
        - project:
            gate: {}
        """,
    "project-branches-string": """
        - project:
            branches: master
            check: {jobs: [foo]}
        """,
    # Zuul wraps the trigger *value* in vs.Required(), which does not make the key required;
    # Zuul's own layouts/parameterized-builds.yaml defines a pipeline without a trigger.
    "pipeline-without-trigger": """
        - pipeline:
            name: manual
            manager: independent
        """,
    "pipeline-precedence-number": """
        - pipeline:
            name: p
            manager: independent
            precedence: 900
        """,
    "gerrit-reporter-string": """
        - pipeline:
            name: p
            manager: independent
            success:
              gerrit: Verified +1
        """,
    "sql-reporter-null": """
        - pipeline:
            name: p
            manager: independent
            success:
              database:
        """,
    "github-reporter-only-comment": """
        - pipeline:
            name: p
            manager: independent
            failure:
              github:
                comment: false
        """,
    "timer-trigger-single-mapping": """
        - pipeline:
            name: p
            manager: independent
            trigger:
              timer:
                time: "0 0 * * *"
        """,
    "secret-oidc-full": """
        - secret:
            name: token
            oidc:
              algorithm: RS256
              ttl: 300
              iss: https://zuul.example.com
              claims:
                aud: sts.amazonaws.com
        """,
    "job-deprecated-semaphore-string": """
        - job:
            name: j
            semaphore: shared
        """,
    "job-deprecated-required-project-override-branch": """
        - job:
            name: j
            required-projects:
              - name: org/lib
                override-branch: stable
        """,
    "job-ansible-version-string-13": """
        - job:
            name: j
            ansible-version: "13"
        """,
    "queue-dependencies-by-topic": """
        - queue:
            name: q
            allow-circular-dependencies: true
            dependencies-by-topic: true
        """,
    "section-driver-attributes": """
        - section:
            name: s
            connection: openstack
            cloud: example
            region: RegionOne
        """,
}


@pytest.mark.parametrize("document", VALID_CASES.values(), ids=VALID_CASES.keys())
def test_valid_cases(document: str):
    """Edge cases that Zuul accepts are accepted by the schema."""
    assert [e.message for e in _errors(document)] == []


PIPE = "- pipeline: {name: p, manager: independent, "
DEP_PIPE = "- pipeline: {name: p, manager: dependent, "
JOB = "- job: {name: j, "

INVALID_CASES = {
    # top level
    "unknown-top-level-key": "- jobs: {name: foo}",
    "empty-item": "- {}",
    "two-top-level-keys": "- {job: {name: a}, nodeset: {name: b, nodes: []}}",
    "tenant-is-not-zuul-d": "- tenant: {name: t, source: {}}",
    "authorization-rule-is-not-zuul-d": "- authorization-rule: {name: r, conditions: []}",
    "api-root-is-not-zuul-d": "- api-root: {authentication-realm: foo}",
    # job: new attributes
    "job-pre-timeout-string": JOB + "pre-timeout: soon}",
    "job-type-unknown": JOB + "type: cleanup}",
    "job-secret-exposure-unknown": JOB + "secret-exposure: show}",
    "job-workspace-checkout-string": JOB + "workspace-checkout: always}",
    "job-dependency-only-string": JOB + "dependency-only: maybe}",
    "job-image-build-name-list": JOB + "image-build-name: [a, b]}",
    "job-preserve-home-ssh-config": JOB + "preserve-home-paths: [.ssh/config]}",
    "job-preserve-home-kube-config": JOB + "preserve-home-paths: .kube/config}",
    "job-attribute-control-unknown-attr": JOB + "attribute-control: {timeout: {final: true}}}",
    "job-attribute-control-final-false": JOB + "attribute-control: {vars: {final: false}}}",
    "job-attribute-control-unknown-control": JOB + "attribute-control: {vars: {protected: true}}}",
    "job-include-projects-unknown-type": JOB + "include-projects: [{type: glob, name: foo}]}",
    "job-include-projects-name-missing": JOB + "include-projects: [{type: name}]}",
    "job-include-projects-type-missing": JOB + "include-projects: [{name: foo}]}",
    "job-include-projects-change-with-name": JOB + "exclude-projects: {type: change, name: x}}",
    "job-include-projects-extra-key": (
        JOB + "include-projects: {type: regex, name: x, negate: true}}"
    ),
    # job: tightened to match Zuul
    "job-ansible-version-9-removed": JOB + "ansible-version: 9}",
    "job-deduplicate-unknown": JOB + "deduplicate: sometimes}",
    "job-secret-alias-not-a-variable-name": JOB + "secrets: [{name: my-secret, secret: s}]}",
    "job-vars-bad-variable-name": JOB + "vars: {bad-name: 1}}",
    "job-host-vars-not-mapping": JOB + "host-vars: {controller: 1}}",
    "job-role-extra-key": JOB + "roles: [{zuul: org/r, version: 1}]}",
    "job-required-projects-extra-key": JOB + "required-projects: [{name: x, branch: y}]}",
    "job-dependency-extra-key": JOB + "dependencies: [{name: x, hard: true}]}",
    "job-semaphores-extra-key": JOB + "semaphores: {name: s, max: 1}}",
    "job-include-vars-project-and-zuul-project": (
        JOB + "include-vars: [{name: v.yaml, project: p, zuul-project: true}]}"
    ),
    "job-intermediate-not-abstract": JOB + "intermediate: true}",
    "job-intermediate-abstract-false": JOB + "intermediate: true, abstract: false}",
    # nodeset
    "nodeset-node-label-missing": "- nodeset: {name: n, nodes: [{name: a}]}",
    "nodeset-node-name-localhost": "- nodeset: {name: n, nodes: [{name: localhost, label: l}]}",
    "nodeset-node-name-slash": "- nodeset: {name: n, nodes: [{name: a/b, label: l}]}",
    "nodeset-node-name-leading-dot": "- nodeset: {name: n, nodes: [{name: .hidden, label: l}]}",
    "nodeset-group-localhost": (
        "- nodeset: {name: n, nodes: [{name: a, label: l}], groups: [{name: localhost, nodes: a}]}"
    ),
    "nodeset-nodes-and-alternatives": (
        "- nodeset: {name: n, nodes: [{name: a, label: l}], alternatives: [other]}"
    ),
    "nodeset-without-nodes": "- nodeset: {name: n}",
    "nodeset-nested-alternatives": "- nodeset: {name: n, alternatives: [{alternatives: [a]}]}",
    "nodeset-unknown-key": "- nodeset: {name: n, nodes: [], label: x}",
    "job-inline-nodeset-with-name": JOB + "nodeset: {name: n, nodes: []}}",
    # queue / semaphore / pragma / secret
    "queue-unknown-type": "- queue: {name: q, type: per-project}",
    "queue-type-and-per-branch": "- queue: {name: q, type: per-branch, per-branch: true}",
    "queue-topic-without-circular": "- queue: {name: q, dependencies-by-topic: true}",
    "queue-unknown-key": "- queue: {name: q, window: 3}",
    "semaphore-max-float": "- semaphore: {name: s, max: 1.5}",
    "pragma-unknown-key": "- pragma: {implied-branch: master}",
    "secret-data-and-oidc": "- secret: {name: s, data: {a: b}, oidc: {ttl: 1}}",
    "secret-oidc-unknown-key": "- secret: {name: s, oidc: {audience: x}}",
    # project / project-template
    "project-merge-mode-unknown": "- project: {merge-mode: fast-forward}",
    "project-pipeline-unknown-key": "- project: {check: {jobs: [a], window: 1}}",
    "project-job-variant-with-name": "- project: {check: {jobs: [{j: {name: k}}]}}",
    "project-template-job-variant-with-name": (
        "- project-template: {name: t, check: {jobs: [{j: {name: j}}]}}"
    ),
    "project-job-list-null-variant": "- project: {check: {jobs: [{a: null}]}}",
    # Zuul's voluptuous schema accepts a string here, but parseJobList then fails on it.
    "project-job-list-string-variant": "- project: {check: {jobs: [{a: b}]}}",
    "project-job-list-two-jobs-in-one-item": "- project: {check: {jobs: [{a: {}, b: {}}]}}",
    "project-parameter-missing-type": "- project: {check: {parameters: [{name: p}]}}",
    "project-parameter-unknown-type": "- project: {check: {parameters: [{name: p, type: int}]}}",
    "project-parameter-bad-name": "- project: {check: {parameters: [{name: 1p, type: string}]}}",
    "project-parameter-extra-key": (
        "- project: {check: {parameters: [{name: p, type: bool, hidden: true}]}}"
    ),
    "project-vars-bad-name": "- project: {vars: {bad-name: 1}}",
    "project-template-with-templates": "- project-template: {name: t, templates: [other]}",
    "project-template-with-merge-mode": "- project-template: {name: t, merge-mode: merge}",
    # pipeline
    "pipeline-unknown-key": PIPE + "window-size: 3}",
    "pipeline-variant-description-not-accepted": PIPE + "variant-description: x}",
    "pipeline-precedence-unknown": PIPE + "precedence: urgent}",
    "pipeline-precedence-number-not-allowed": PIPE + "precedence: 150}",
    "pipeline-allow-parameters-string": PIPE + "allow-parameters: yes-please}",
    "pipeline-window-floor-zero": DEP_PIPE + "window-floor: 0}",
    "pipeline-window-decrease-type-unknown": DEP_PIPE + "window-decrease-type: random}",
    "pipeline-disable-after-zero": PIPE + "disable-after-consecutive-failures: 0}",
    "pipeline-merge-error-message-list": PIPE + "merge-error-message: [a]}",
    "pipeline-trigger-unknown-event": PIPE + "trigger: {gerrit: [{event: patchset-uploaded}]}}",
    "pipeline-trigger-unknown-key": PIPE + "trigger: {gerrit: [{event: change-merged, foo: 1}]}}",
    "pipeline-trigger-missing-event": PIPE + "trigger: {github: [{action: opened}]}}",
    "pipeline-trigger-github-unknown-action": (
        PIPE + "trigger: {github: [{event: pull_request, action: merged}]}}"
    ),
    "pipeline-trigger-github-bad-permission": (
        PIPE + "trigger: {github: [{event: pull_request, permission: owner}]}}"
    ),
    "pipeline-trigger-zuul-unknown-event": PIPE + "trigger: {zuul: [{event: image-upload}]}}",
    "pipeline-trigger-timer-dereference-string": (
        PIPE + "trigger: {timer: [{time: '0 0 * * *', dereference: 1}]}}"
    ),
    "pipeline-trigger-gitlab-unknown-event": PIPE + "trigger: {gitlab: [{event: gl_tag}]}}",
    "pipeline-trigger-null": PIPE + "trigger: {gerrit: null}}",
    "pipeline-reporter-github-status-url-removed": (
        PIPE + "success: {github: {status: success, status-url: x}}}"
    ),
    "pipeline-reporter-github-check-unknown": PIPE + "start: {github: {check: started}}}",
    "pipeline-reporter-unknown-option": PIPE + "success: {gerrit: {submit: true, verified: yes}}}",
    "pipeline-reporter-mqtt-bad-qos": PIPE + "success: {mqtt: {topic: t, qos: 3}}}",
    "pipeline-reporter-zuul-image-built-string": (
        PIPE + "success: {zuul: {image-built: yes-please}}}"
    ),
    "pipeline-merge-error-reporter-list": PIPE + "merge-error: [gerrit]}",
    "pipeline-require-unknown-key": PIPE + "require: {gerrit: {approved: true, votes: 2}}}",
    "pipeline-require-github-review-bad-permission": (
        PIPE + "require: {github: {review: [{type: approved, permission: owner}]}}}"
    ),
    # image / flavor / label / section / provider
    "image-missing-type": "- image: {name: i}",
    "image-unknown-type": "- image: {name: i, type: docker}",
    "image-retain-count-zero": "- image: {name: i, type: zuul, retain-count: 0}",
    "image-unknown-key": "- image: {name: i, type: zuul, format: qcow2}",
    "flavor-missing-name": "- flavor: {description: big}",
    "flavor-unknown-key": "- flavor: {name: f, ram: 8192}",
    "label-missing-image": "- label: {name: l, flavor: f}",
    "label-missing-flavor": "- label: {name: l, image: i}",
    "label-min-ready-string": "- label: {name: l, image: i, flavor: f, min-ready: some}",
    "label-unknown-key": "- label: {name: l, image: i, flavor: f, cloud-image: x}",
    "section-missing-name": "- section: {parent: base}",
    "section-abstract-string": "- section: {name: s, abstract: maybe}",
    "section-images-not-list": "- section: {name: s, images: debian}",
    "provider-missing-section": "- provider: {name: p}",
    "provider-flavors-not-allowed": "- provider: {name: p, section: s, flavors: [normal]}",
    "provider-labels-item-number": "- provider: {name: p, section: s, labels: [1]}",
}


@pytest.mark.parametrize("document", INVALID_CASES.values(), ids=INVALID_CASES.keys())
def test_invalid_cases(document: str):
    """Each case breaks one Zuul rule and must be rejected."""
    assert _errors(document) != []


@pytest.mark.parametrize(
    ("document", "expected"),
    [
        ("- jbo: {name: x}", "'jbo' is not one of"),
        ("- {job: {name: a}, nodeset: {name: b, nodes: []}}", "has too many properties"),
        ("- {}", "should be non-empty"),
    ],
)
def test_top_level_item_reports_one_error(document: str, expected: str):
    """A malformed top-level item yields a single, readable error."""
    errors = _errors(document)
    assert len(errors) == 1
    assert expected in errors[0].message


@pytest.mark.parametrize(
    ("content", "key"),
    [
        (
            "---\n- project:\n    check:\n      jobs:\n        - foo:\n            name: foo\n",
            "name",
        ),
        ("---\n- project-template:\n    name: t\n    merge-mode: squash-merge\n", "merge-mode"),
        ("---\n- provider:\n    name: p\n    section: s\n    flavors: []\n", "flavors"),
    ],
)
def test_forbidden_key_errors_name_the_key(tmp_path, capsys, content, key):
    """Forbidden keys are named in the error, not reported as 'False schema does not allow'."""
    path = tmp_path / "zuul.yaml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(SystemExit) as exc_info:
        main([str(path)])
    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert f"'{key}'" in output
    assert "False schema" not in output
