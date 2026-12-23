"""Tests for command-line paths that do not exist (issue #322)."""

from __future__ import annotations

import json
import pathlib

import pytest

from zuulcilint.__main__ import main

INVALID = "tests/zuul_data_invalid/zuul-config-invalid.yaml"


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path, monkeypatch):
    """Keep a user-level ~/.zuulcilint.yaml from affecting the runs."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))


@pytest.fixture
def valid(tmp_path):
    """Return a directory with a valid config that gives no other finding."""
    zuul_d = tmp_path / "zuul.d"
    zuul_d.mkdir()
    (zuul_d / "jobs.yaml").write_text("---\n- job:\n    name: j\n", encoding="utf-8")
    return str(zuul_d)


@pytest.fixture
def missing(tmp_path):
    """Return a path that does not exist."""
    return str(tmp_path / "zuul-extra.d")


def _run(argv: list[str]) -> int:
    with pytest.raises(SystemExit) as exc_info:
        main(argv)
    return exc_info.value.code


def test_some_paths_missing_warns_and_passes(valid, missing, capsys):
    """The command from the issue passes, warns, and still lints the other path."""
    assert _run(["--check-playbook-paths", valid, missing]) == 0
    out = capsys.readouterr().out
    assert "Total warnings: 1" in out
    assert "Missing path warnings:" in out
    assert missing in out
    assert "jobs.yaml" in out
    assert "Passed" in out


def test_missing_path_does_not_hide_errors(missing):
    """Errors in the existing paths still fail the run."""
    assert _run([missing, INVALID]) == 1


def test_warnings_as_errors_fails(valid, missing, capsys):
    """--warnings-as-errors turns the missing path into a failure."""
    assert _run(["--warnings-as-errors", valid, missing]) == 1
    captured = capsys.readouterr()
    assert "Missing path errors: 1" in captured.out + captured.err


def test_ignore_warnings_hides_the_warning(valid, missing, capsys):
    """--ignore-warnings drops the warning summary."""
    assert _run(["--ignore-warnings", valid, missing]) == 0
    assert "Missing path" not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("flags", "severities"),
    [([], ["warning"]), (["--warnings-as-errors"], ["error"]), (["-i"], [])],
)
def test_json_report(flags, severities, valid, missing, capsys):
    """The report lists the missing path once, with the severity of the exit code."""
    code = int("error" in severities)
    assert _run([*flags, "--output-format", "json", valid, missing, missing]) == code
    report = json.loads(capsys.readouterr().out)
    assert report["passed"] is (code == 0)
    assert report["findings"] == [
        {
            "file": missing,
            "rule": "path",
            "message": f"path does not exist: {missing}",
            "severity": severity,
        }
        for severity in severities
    ]


def test_same_missing_path_twice_fails(missing):
    """Repeating a missing path does not count as having something to lint."""
    assert _run([missing, missing]) == 1


def test_inaccessible_path_is_fatal(valid, missing, monkeypatch, capsys):
    """A path that cannot be accessed is an error, not a missing path."""
    real_stat = pathlib.Path.stat

    def stat(self, **kwargs):
        if str(self) == missing:
            raise PermissionError(13, "Permission denied", missing)
        return real_stat(self, **kwargs)

    monkeypatch.setattr(pathlib.Path, "stat", stat)
    assert _run([valid, missing]) == 1
    assert f"cannot access path: {missing} (Permission denied)" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("flags", "severities"),
    [([], ["warning"]), (["--warnings-as-errors"], ["error"]), (["-i"], [])],
)
def test_abort_report_keeps_missing_path(flags, severities, tmp_path, missing, capsys):
    """A run stopped later by unparsable YAML still reports the missing path."""
    bad = tmp_path / "bad.yaml"
    bad.write_text("- job: [\n", encoding="utf-8")
    assert _run([*flags, "--output-format", "json", str(bad), missing]) == 1
    report = json.loads(capsys.readouterr().out)
    found = [f["severity"] for f in report["findings"] if f["rule"] == "path"]
    assert found == severities
    assert report["summary"]["warnings"] == severities.count("warning")
