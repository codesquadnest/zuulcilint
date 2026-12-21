"""Tests for machine-readable (JSON/YAML) reports (--output-format/--output-file)."""

from __future__ import annotations

import json

import pytest
import yaml

from zuulcilint.__main__ import main
from zuulcilint.checker import Finding, Reference
from zuulcilint.report import build_report, render_report

VALID = "tests/zuul_data"
USAGE_ERROR = 2
INVALID = "tests/zuul_data_invalid/zuul-config-invalid.yaml"


def _run(argv: list[str]) -> int:
    with pytest.raises(SystemExit) as exc_info:
        main(argv)
    return exc_info.value.code


def test_json_to_stdout_is_clean_and_exit_code_unchanged(capsys):
    """JSON on stdout is parseable; human output moves to stderr; exit code stays 0."""
    assert _run(["--output-format", "json", VALID]) == 0
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert report["passed"] is True
    assert report["summary"]["errors"] == 0
    assert report["summary"]["warnings"] == len(report["findings"]) > 0
    assert {f["severity"] for f in report["findings"]} == {"warning"}
    assert "Checking for duplicate jobs" in captured.err


def test_json_reports_per_file_schema_errors(capsys):
    """Schema validation errors carry the file, rule, message and path."""
    assert _run(["--output-format", "json", INVALID]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["passed"] is False
    schema_errors = [f for f in report["findings"] if f["rule"] == "schema"]
    assert schema_errors
    assert report["summary"]["errors"] >= len(schema_errors)
    for finding in schema_errors:
        assert finding["file"] == INVALID
        assert finding["severity"] == "error"
        assert finding["message"]
        assert isinstance(finding["path"], list)


def test_output_file_yaml_inferred_from_extension(tmp_path, capsys):
    """--output-file infers yaml from the extension and keeps text output on stdout."""
    out = tmp_path / "report.yaml"
    assert _run(["--output-file", str(out), INVALID]) == 1
    assert "Validation error:" in capsys.readouterr().err
    report = yaml.safe_load(out.read_text(encoding="utf-8"))
    assert report["passed"] is False
    assert report["summary"]["errors"] > 0


def test_output_file_json_explicit_format(tmp_path, capsys):
    """An explicit --output-format wins over the file extension."""
    out = tmp_path / "report.txt"
    assert _run(["--output-format", "json", "--output-file", str(out), VALID]) == 0
    assert "Passed" in capsys.readouterr().out
    assert json.loads(out.read_text(encoding="utf-8"))["passed"] is True


@pytest.mark.parametrize(
    "argv",
    [
        ["--output-file", "report.txt", VALID],
        ["--output-format", "text", "--output-file", "report.json", VALID],
    ],
)
def test_output_file_requires_machine_format(argv, capsys):
    """--output-file without a json/yaml format is a usage error."""
    assert _run(argv) == USAGE_ERROR
    assert "--output-format" in capsys.readouterr().err


def test_warnings_as_errors_and_ignore_warnings(capsys):
    """Report severities follow --warnings-as-errors / --ignore-warnings."""
    assert _run(["--output-format", "json", "--warnings-as-errors", VALID]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["summary"]["warnings"] == 0
    assert report["summary"]["errors"] > 0
    assert report["passed"] is False

    assert _run(["--output-format", "json", "--ignore-warnings", VALID]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["findings"] == []
    assert report["summary"] == {"errors": 0, "warnings": 0}


def _results(**overrides) -> dict:
    results = {
        "yaml_schema_errors": 0,
        "bad_yaml_files": [],
        "duplicated_jobs": [],
        "inexistent_nodesets": [],
        "duplicate_semaphores": [],
        "playbook_paths": [],
    }
    results.update(overrides)
    return results


def test_build_report_rule_severities():
    """Rule findings take their configured severity; disabled rules are omitted."""
    report = build_report(
        _results(
            duplicated_jobs={"b-job", "a-job"},
            duplicate_semaphores={"sem"},
            inexistent_nodesets={"ns"},
        ),
        [],
        {"check-duplicated-jobs": "error", "check-inexistent-nodesets": "disable"},
        warnings_as_errors=False,
        ignore_warnings=False,
    )
    messages = [(f["rule"], f["message"], f["severity"]) for f in report["findings"]]
    assert messages == [
        ("check-duplicated-jobs", "duplicate job: a-job", "error"),
        ("check-duplicated-jobs", "duplicate job: b-job", "error"),
        ("check-duplicate-semaphore", "duplicate semaphore: sem", "error"),
    ]
    assert report["summary"] == {"errors": 3, "warnings": 0}


def test_render_report_yaml_is_safe_and_roundtrips():
    """YAML rendering uses the safe dumper and round-trips."""
    report = build_report(
        _results(bad_yaml_files=["x.yml"]),
        [{"file": "a.yaml", "rule": "schema", "message": "bad", "path": [0, "job"]}],
        {},
        warnings_as_errors=False,
        ignore_warnings=False,
    )
    rendered = render_report(report, "yaml")
    assert "!!python" not in rendered
    assert yaml.safe_load(rendered) == report
    with pytest.raises(ValueError, match="unsupported"):
        render_report(report, "text")


def test_yaml_keeps_non_ascii_characters():
    """YAML output is readable, not escaped (e.g. nodeset names with umlauts)."""
    out = render_report({"findings": [{"message": "nödeset-ü"}]}, "yaml")
    assert "nödeset-ü" in out


EXPECTED_MISSING_SECRETS = 2


def test_report_includes_inexistent_secrets(capsys):
    """The secrets rule shows up in machine-readable reports."""
    with pytest.raises(SystemExit):
        main(["tests/zuul_data_secrets", "--output-format", "json"])
    report = json.loads(capsys.readouterr().out)
    rules = [f["rule"] for f in report["findings"]]
    assert rules.count("check-inexistent-secrets") == EXPECTED_MISSING_SECRETS
    assert report["summary"]["warnings"] == EXPECTED_MISSING_SECRETS


def test_build_report_rule_findings_have_file_and_job():
    """Structured findings fill file, job and references; strings keep file null."""
    finding = Finding(
        "ns",
        (Reference("j2", "b.yaml"), Reference("j1", "a.yaml")),
    )
    report = build_report(
        _results(inexistent_nodesets=[finding], duplicated_jobs=["legacy"]),
        [],
        {},
        warnings_as_errors=False,
        ignore_warnings=False,
    )
    by_rule = {f["rule"]: f for f in report["findings"]}
    assert by_rule["check-inexistent-nodesets"] == {
        "file": "a.yaml",
        "rule": "check-inexistent-nodesets",
        "message": "inexistent nodeset: ns",
        "job": "j1",
        "references": [{"file": "a.yaml", "job": "j1"}, {"file": "b.yaml", "job": "j2"}],
        "severity": "warning",
    }
    assert by_rule["check-duplicated-jobs"]["file"] is None
    assert "job" not in by_rule["check-duplicated-jobs"]


def test_json_report_cross_file_findings_name_file_and_job(capsys):
    """Cross-file findings in the CLI report point at the referencing file and job."""
    assert _run(["--output-format", "json", VALID]) == 0
    report = json.loads(capsys.readouterr().out)
    cross_file = [f for f in report["findings"] if f["rule"].startswith("check-")]
    assert cross_file
    assert all(f["file"] for f in cross_file)
    dup = next(f for f in cross_file if f["rule"] == "check-duplicated-jobs")
    assert dup["job"] == "base"
    assert [r["file"] for r in dup["references"]] == [
        "tests/zuul_data/jobs.yaml",
        "tests/zuul_data/jobs2.yaml",
    ]
