"""Tests for the hint printed with ``anyOf``/``oneOf`` schema errors."""

from __future__ import annotations

import json
import pathlib
import subprocess

import pytest
import yaml
from jsonschema import Draft201909Validator

import zuulcilint.__main__  # noqa: F401  (registers the custom YAML tags)
from zuulcilint import utils as zuul_utils

SCHEMA_PATH = pathlib.Path(__file__).resolve().parent.parent / "zuulcilint" / "zuul-schema.json"
VALIDATOR = Draft201909Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))


def _hints(document: str) -> list[str | None]:
    errors = VALIDATOR.iter_errors(yaml.safe_load(document))
    return [zuul_utils.schema_error_hint(e) for e in errors]


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ([0, "job", "required-projects", 1], "job.required-projects[1]"),
        ([2, "project", "check", "jobs", 0, "tox", "voting"], "project.check.jobs[0].tox.voting"),
        ([0], ""),
        ([], ""),
    ],
)
def test_format_schema_path(path: list, expected: str):
    """The item index is dropped and list indexes use brackets."""
    assert zuul_utils.format_schema_path(path) == expected


@pytest.mark.parametrize(
    ("document", "expected"),
    [
        (
            "- job: {name: j, required-projects: [org/a, {name: org/b, override-checkuot: x}]}",
            (
                "job.required-projects[1]: Additional properties are not allowed "
                "('override-checkuot' was unexpected)"
            ),
        ),
        (
            "- project: {check: {jobs: [{tox-py3: {voting: 'no'}}]}}",
            "project.check.jobs[0].tox-py3.voting: 'no' is not of type 'boolean'",
        ),
        (
            "- job: {name: j, roles: [install-docker]}",
            "job.roles[0]: 'install-docker' is not of type 'object'",
        ),
        (
            (
                "- pipeline: {name: p, manager: independent,"
                " trigger: {github: [{event: pull_request, permission: owner}]}}"
            ),
            (
                "pipeline.trigger.github[0].permission: "
                "'owner' is not one of ['read', 'write', 'admin']"
            ),
        ),
        (
            "- project: {check: {jobs: [{j: {name: k}}]}}",
            "project.check.jobs[0].j: 'name' should not be valid under {'const': 'name'}",
        ),
    ],
)
def test_hint_points_at_the_specific_problem(document: str, expected: str):
    """The hint names the innermost failing value instead of the whole alternative."""
    assert _hints(document) == [expected]


def test_no_hint_for_plain_errors():
    """Errors that are not anyOf/oneOf alternatives get no hint."""
    assert _hints("- job: {name: j, timeout: soon}") == [None]


def test_hint_does_not_dump_a_long_list():
    """A single bad item in a long list is reported alone, with a bounded message."""
    projects = [f"org/project-{i}" for i in range(50)]
    projects[37] = {"name": "org/project-37", "override-checkuot": "master"}
    document = yaml.safe_dump([{"job": {"name": "j", "required-projects": projects}}])
    (hint,) = _hints(document)
    assert hint.startswith("job.required-projects[37]: Additional properties are not allowed")
    assert "org/project-36" not in hint
    assert len(hint) <= len("job.required-projects[37]: ") + zuul_utils.HINT_MAX_LENGTH


def test_hint_message_is_truncated():
    """A very long innermost message is cut to HINT_MAX_LENGTH characters."""
    long_value = "x" * 500
    (hint,) = _hints(f"- job: {{name: j, roles: [{{zuul: org/r, {long_value}: 1}}]}}")
    message = hint.split(": ", 1)[1]
    assert len(message) == zuul_utils.HINT_MAX_LENGTH
    assert message.endswith("...")


@pytest.fixture
def bad_config(tmp_path: pathlib.Path) -> pathlib.Path:
    """Write a config with one anyOf error and one plain error."""
    path = tmp_path / "zuul.yaml"
    path.write_text(
        "---\n"
        "- job:\n"
        "    name: j\n"
        "    required-projects:\n"
        "      - org/a\n"
        "      - name: org/b\n"
        "        override-checkuot: master\n"
        "- job:\n"
        "    name: k\n"
        "    timeout: soon\n",
        encoding="utf-8",
    )
    return path


def test_cli_prints_hint_after_generic_message(bad_config: pathlib.Path):
    """The text output keeps the generic message and adds a Hint line."""
    result = subprocess.run(
        ["python3", "-m", "zuulcilint", str(bad_config)],
        capture_output=True,
        check=False,
        text=True,
    )
    out = result.stdout
    assert result.returncode != 0
    assert "is not valid under any of the given schemas" in out
    assert (
        "Hint: job.required-projects[1]: Additional properties are not allowed "
        "('override-checkuot' was unexpected)"
    ) in out
    assert out.count("Hint:") == 1


def test_json_report_carries_optional_hint(bad_config: pathlib.Path, tmp_path: pathlib.Path):
    """JSON findings keep their fields; anyOf/oneOf errors add a "hint" field."""
    report_path = tmp_path / "report.json"
    subprocess.run(
        ["python3", "-m", "zuulcilint", str(bad_config), "--output-file", str(report_path)],
        capture_output=True,
        check=False,
    )
    findings = [
        f for f in json.loads(report_path.read_text(encoding="utf-8"))["findings"]
        if f["rule"] == "schema"
    ]
    with_hint, without_hint = findings
    assert with_hint["path"] == [0, "job", "required-projects"]
    assert with_hint["message"].endswith("is not valid under any of the given schemas")
    assert with_hint["hint"].startswith("job.required-projects[1]: ")
    assert set(with_hint) == {"file", "rule", "message", "path", "hint", "severity"}
    assert "hint" not in without_hint
    assert set(without_hint) == {"file", "rule", "message", "path", "severity"}
