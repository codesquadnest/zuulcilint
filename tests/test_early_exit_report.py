"""Tests for json/yaml reports written when a run stops early (issue #305)."""

from __future__ import annotations

import json
import pathlib

import pytest
import yaml

from zuulcilint import utils as zuul_utils
from zuulcilint.__main__ import lint, main
from zuulcilint.report import build_abort_report

VALID = "tests/zuul_data"
BAD_YAML = "- job:\n    name: a\n  - bad: [\n"


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path, monkeypatch):
    """Keep a user-level ~/.zuulcilint.yaml from affecting the runs."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))


def _bad_yaml(tmp_path: pathlib.Path) -> list[str]:
    bad = tmp_path / "bad.yaml"
    bad.write_text(BAD_YAML, encoding="utf-8")
    return [str(bad)]


def _bad_config(tmp_path: pathlib.Path) -> list[str]:
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text("version: 2\n", encoding="utf-8")
    return ["--config", str(cfg), VALID]


def _missing_config(tmp_path: pathlib.Path) -> list[str]:
    return ["--config", str(tmp_path / "missing-cfg.yaml"), VALID]


def _missing_path(tmp_path: pathlib.Path) -> list[str]:
    return [str(tmp_path / "does-not-exist")]


def _missing_schema(tmp_path: pathlib.Path) -> list[str]:
    return ["--schema", str(tmp_path / "missing-schema.json"), VALID]


def _invalid_schema(tmp_path: pathlib.Path) -> list[str]:
    schema = tmp_path / "schema.json"
    schema.write_text("{not json", encoding="utf-8")
    return ["--schema", str(schema), VALID]


# (argv builder, expected rule, text expected on stderr)
ABORTS = {
    "yaml-syntax": (_bad_yaml, "yaml-syntax", "Invalid YAML in Zuul YAML file"),
    "bad-config": (_bad_config, "config", "Config error"),
    "missing-config": (_missing_config, "config", "Config error"),
    "missing-path": (_missing_path, "path", "path does not exist"),
    "missing-schema": (_missing_schema, "schema-file", "Schema file not found"),
    "invalid-schema": (_invalid_schema, "schema-file", "Invalid JSON in schema file"),
}

LOADERS = {"json": json.loads, "yaml": yaml.safe_load}


def _run(argv: list[str]) -> int:
    with pytest.raises(SystemExit) as exc_info:
        main(argv)
    return exc_info.value.code


def _assert_abort_report(report: dict, rule: str) -> None:
    assert report["passed"] is False
    assert report["summary"] == {"errors": len(report["findings"]), "warnings": 0}
    assert {f["severity"] for f in report["findings"]} == {"error"}
    assert rule in {f["rule"] for f in report["findings"]}
    for finding in report["findings"]:
        assert set(finding) >= {"file", "rule", "message", "severity"}


@pytest.mark.parametrize("fmt", ["json", "yaml"])
@pytest.mark.parametrize("case", ABORTS)
def test_abort_report_on_stdout(case, fmt, tmp_path, capsys):
    """Stdout holds only a parseable failed report; the message stays on stderr."""
    build, rule, message = ABORTS[case]
    assert _run(["--output-format", fmt, *build(tmp_path)]) == 1
    captured = capsys.readouterr()
    _assert_abort_report(LOADERS[fmt](captured.out), rule)
    assert message in captured.err


@pytest.mark.parametrize("fmt", ["json", "yaml"])
@pytest.mark.parametrize("case", ABORTS)
def test_abort_report_overwrites_stale_output_file(case, fmt, tmp_path, capsys):
    """A stale --output-file is replaced by the failed report; stdout has no report."""
    build, rule, message = ABORTS[case]
    out = tmp_path / f"report.{fmt}"
    out.write_text("stale report from an earlier run\n", encoding="utf-8")
    assert _run(["--output-file", str(out), *build(tmp_path)]) == 1
    content = out.read_text(encoding="utf-8")
    assert "stale" not in content
    _assert_abort_report(LOADERS[fmt](content), rule)
    captured = capsys.readouterr()
    assert '"passed"' not in captured.out
    assert "passed:" not in captured.out
    assert message in captured.err


@pytest.mark.parametrize("case", ABORTS)
def test_text_mode_unchanged(case, tmp_path, capsys):
    """Text mode prints no report and keeps the stderr message and exit status 1."""
    build, _rule, message = ABORTS[case]
    assert _run(build(tmp_path)) == 1
    captured = capsys.readouterr()
    assert message in captured.err
    assert '"passed"' not in captured.out
    assert "findings" not in captured.out


def test_missing_paths_each_reported(tmp_path, capsys):
    """Every missing path gets its own finding."""
    missing = [str(tmp_path / "a"), str(tmp_path / "b")]
    assert _run(["--output-format", "json", *missing]) == 1
    report = json.loads(capsys.readouterr().out)
    assert [(f["file"], f["rule"]) for f in report["findings"]] == [
        (missing[0], "path"),
        (missing[1], "path"),
    ]


def test_unparsable_yaml_keeps_other_findings_without_duplicates(tmp_path, capsys):
    """Errors found before the abort are kept; the parse error is listed once."""
    bad = _bad_yaml(tmp_path)[0]
    invalid = "tests/zuul_data_invalid/zuul-config-invalid.yaml"
    assert _run(["--output-format", "json", invalid, bad]) == 1
    report = json.loads(capsys.readouterr().out)
    rules = [(f["file"], f["rule"]) for f in report["findings"]]
    assert rules.count((bad, "yaml-syntax")) == 1
    assert (invalid, "schema") in rules
    assert report["summary"]["errors"] == len(report["findings"])


def test_config_finding_names_config_file(tmp_path, capsys):
    """The config finding points at the --config path."""
    argv = _bad_config(tmp_path)
    assert _run(["--output-format", "json", *argv]) == 1
    (finding,) = json.loads(capsys.readouterr().out)["findings"]
    assert finding["file"] == argv[1]
    assert finding["message"].startswith("Config error:")


def test_unwritable_output_file_on_abort(tmp_path, capsys):
    """If the report cannot be written on abort, the run still exits 1."""
    out = tmp_path / "no-such-dir" / "report.json"
    assert _run(["--output-file", str(out), *_missing_path(tmp_path)]) == 1
    assert "Cannot write report" in capsys.readouterr().err


def test_lint_abort_error_is_system_exit():
    """Callers outside the CLI still see SystemExit(1), as before."""
    with pytest.raises(SystemExit) as exc_info:
        zuul_utils.abort("path", "gone", pathlib.Path("x.yaml"))
    assert exc_info.value.code == 1
    assert exc_info.value.findings == [{"file": "x.yaml", "rule": "path", "message": "gone"}]


def test_build_abort_report_dedupes_by_file_and_rule():
    """An abort finding already recorded for the same file/rule is not repeated."""
    earlier = [{"file": "a.yaml", "rule": "yaml-syntax", "message": "parse error"}]
    aborts = [
        {"file": "a.yaml", "rule": "yaml-syntax", "message": "Invalid YAML"},
        {"file": "b.yaml", "rule": "path", "message": "missing"},
    ]
    report = build_abort_report(earlier, aborts)
    assert report == {
        "passed": False,
        "summary": {"errors": 2, "warnings": 0},
        "findings": [
            {**earlier[0], "severity": "error"},
            {**aborts[1], "severity": "error"},
        ],
    }


def test_lint_missing_file_raises_abort(tmp_path, capsys):
    """lint() on a vanished file stops the run with a path finding."""
    missing = tmp_path / "gone.yaml"
    with pytest.raises(zuul_utils.LintAbortError) as exc_info:
        lint(str(missing), {})
    assert exc_info.value.code == 1
    assert exc_info.value.findings[0]["rule"] == "path"
    assert exc_info.value.findings[0]["file"] == str(missing)
    assert "not found!" in capsys.readouterr().out


def test_auto_discovered_bad_config_is_named_in_report(tmp_path, monkeypatch, capsys):
    """An invalid auto-discovered .zuulcilint.yaml is reported with its path."""
    (tmp_path / ".zuulcilint.yaml").write_text("version: 99\n", encoding="utf-8")
    (tmp_path / "zuul.yaml").write_text("---\n- job:\n    name: j\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as exc_info:
        main(["zuul.yaml", "--output-format", "json"])
    assert exc_info.value.code == 1
    report = json.loads(capsys.readouterr().out)
    config_findings = [f for f in report["findings"] if f["rule"] == "config"]
    assert config_findings
    assert config_findings[0]["file"].endswith(".zuulcilint.yaml")
