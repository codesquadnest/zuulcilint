"""Tests for the opt-in check-secret-naming rule (#307) and inline job nodesets (#311)."""

from __future__ import annotations

import json
import textwrap

import pytest

import zuulcilint.checker as zuul_checker
from zuulcilint.__main__ import main
from zuulcilint.checker import Finding, Reference
from zuulcilint.config import DEFAULT_RULE_OPTIONS, DEFAULT_RULES, load_config
from zuulcilint.report import build_report

ZUUL = textwrap.dedent("""\
    ---
    - secret:
        name: good_secret
        data:
          token: a

    - secret:
        name: Bad-Secret
        data:
          token: b

    - job:
        name: j1
        secrets:
          - good_secret
          - Bad-Secret
""")


def _run(argv: list[str]) -> int:
    with pytest.raises(SystemExit) as exc_info:
        main(argv)
    return exc_info.value.code


@pytest.fixture
def zuul_dir(tmp_path, monkeypatch):
    """Return a directory holding one Zuul file with a good and a bad secret name."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    data = tmp_path / "zuul.d"
    data.mkdir()
    (data / "zuul.yaml").write_text(ZUUL, encoding="utf-8")
    return data


def _config(tmp_path, rule: str) -> str:
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(f"version: 1\nrules:\n  check-secret-naming: {rule}\n", encoding="utf-8")
    return str(cfg)


# ---------------------------------------------------------------------------
# checker
# ---------------------------------------------------------------------------


def test_default_pattern():
    """The default pattern accepts lowercase/digits/underscores starting with a letter."""
    secrets = {
        "a.yaml": [
            {"secret": {"name": name}}
            for name in ["ok", "ok_2", "a1", "Upper", "dash-ed", "_lead", "9lives", "sp ace"]
        ],
    }
    names = [f.name for f in zuul_checker.find_secret_naming_violations(secrets)]
    assert names == sorted(["Upper", "dash-ed", "_lead", "9lives", "sp ace"])


def test_custom_pattern_is_matched_in_full():
    """A custom pattern must match the whole name (no anchors needed)."""
    secrets = {"a.yaml": [{"secret": {"name": "my-secret"}}, {"secret": {"name": "my-secret-x"}}]}
    findings = zuul_checker.find_secret_naming_violations(secrets, "[a-z]+-[a-z]+")
    assert [f.name for f in findings] == ["my-secret-x"]


def test_findings_reference_defining_files():
    """A bad name defined in several files is one finding listing each file."""
    secrets = {
        "b.yaml": [{"secret": {"name": "Bad"}}],
        "a.yaml": [{"secret": {"name": "Bad"}}, None, {"secret": "x"}, {"secret": {}}],
    }
    findings = zuul_checker.find_secret_naming_violations(secrets)
    assert findings == [Finding("Bad", (Reference(None, "a.yaml"), Reference(None, "b.yaml")))]
    assert str(findings[0]) == "Bad (in a.yaml; in b.yaml)"
    assert findings[0].file == "a.yaml"


# ---------------------------------------------------------------------------
# config
# ---------------------------------------------------------------------------


def test_rule_is_disabled_by_default():
    """The rule is opt-in."""
    assert DEFAULT_RULES["check-secret-naming"] == "disable"
    assert DEFAULT_RULE_OPTIONS["check-secret-naming"]["pattern"] == "[a-z][a-z0-9_]*"


@pytest.mark.parametrize("form", ["warning", "{level: warning}"])
def test_config_string_and_dict_forms_keep_default_pattern(tmp_path, form):
    """Both severity forms enable the rule with the default pattern."""
    config = load_config(_config(tmp_path, form))
    assert config["rules"]["check-secret-naming"] == "warning"
    assert config["rule-options"]["check-secret-naming"]["pattern"] == "[a-z][a-z0-9_]*"


def test_config_custom_pattern(tmp_path):
    """A pattern next to level is stored as a rule option."""
    config = load_config(_config(tmp_path, "{level: error, pattern: '[a-z-]+'}"))
    assert config["rules"]["check-secret-naming"] == "error"
    assert config["rule-options"]["check-secret-naming"]["pattern"] == "[a-z-]+"


def test_config_invalid_pattern_is_a_config_error(tmp_path):
    """An uncompilable pattern is rejected with a clear message."""
    with pytest.raises(ValueError, match=r"pattern '\[a-z' is not a valid regular expression"):
        load_config(_config(tmp_path, "{level: warning, pattern: '[a-z'}"))


@pytest.mark.parametrize(
    "rule",
    [
        "{level: warning, pattern: ''}",
        "{level: warning, pattern: 3}",
        "{pattern: 'x'}",
        "{level: warning, unknown: 1}",
    ],
)
def test_config_bad_rule_shape_is_rejected(tmp_path, rule):
    """Empty/non-string patterns, a missing level and unknown keys are schema errors."""
    with pytest.raises(ValueError, match="invalid config"):
        load_config(_config(tmp_path, rule))


def test_pattern_is_not_accepted_on_other_rules(tmp_path):
    """Only check-secret-naming takes a pattern."""
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(
        "version: 1\nrules:\n  check-inexistent-secrets: {level: warning, pattern: x}\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match=r"invalid config.*'check-inexistent-secrets'.*'pattern'"):
        load_config(str(cfg))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def test_cli_default_disabled_no_output(zuul_dir, capsys):
    """Without config the rule does not run and does not affect the outcome."""
    assert _run([str(zuul_dir)]) == 0
    out = capsys.readouterr().out
    assert "secret name" not in out.lower()
    assert "Bad-Secret" not in out


def test_cli_enabled_warning(tmp_path, zuul_dir, capsys):
    """At warning severity the bad name and its file are listed, exit stays 0."""
    assert _run(["--config", _config(tmp_path, "warning"), str(zuul_dir)]) == 0
    out = capsys.readouterr().out
    assert "Checking secret names" in out
    assert "Secret naming warnings:" in out
    assert "Found 1 secret names not matching the naming pattern" in out
    assert f"Bad-Secret (in {zuul_dir / 'zuul.yaml'})" in out
    assert "good_secret (" not in out


def test_cli_enabled_warning_as_errors(tmp_path, zuul_dir, capsys):
    """--warnings-as-errors fails and names the rule in the summary."""
    assert _run(
        ["--config", _config(tmp_path, "warning"), "--warnings-as-errors", str(zuul_dir)],
    ) == 1
    assert "Secret naming errors: 1" in capsys.readouterr().err


def test_cli_enabled_error(tmp_path, zuul_dir, capsys):
    """At error severity a bad name fails the run."""
    assert _run(["--config", _config(tmp_path, "error"), str(zuul_dir)]) == 1
    err = capsys.readouterr().err
    assert "Total errors: 1\n" in err
    assert "Secret naming errors: 1" in err


def test_cli_custom_pattern_passes(tmp_path, zuul_dir, capsys):
    """A permissive custom pattern accepts both names."""
    cfg = _config(tmp_path, "{level: error, pattern: '[A-Za-z_-]+'}")
    assert _run(["--config", cfg, str(zuul_dir)]) == 0
    assert "All secret names match '[A-Za-z_-]+'" in capsys.readouterr().out


def test_cli_invalid_pattern_is_config_error(tmp_path, zuul_dir, capsys):
    """An invalid pattern stops the run through the config-error path."""
    cfg = _config(tmp_path, "{level: warning, pattern: '('}")
    assert _run(["--config", cfg, "--output-format", "json", str(zuul_dir)]) == 1
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert report["passed"] is False
    assert report["findings"][0]["rule"] == "config"
    assert "not a valid regular expression" in report["findings"][0]["message"]


def test_cli_json_report(tmp_path, zuul_dir, capsys):
    """The json report lists the finding with the defining file."""
    assert _run(
        ["--config", _config(tmp_path, "warning"), "--output-format", "json", str(zuul_dir)],
    ) == 0
    report = json.loads(capsys.readouterr().out)
    entries = [f for f in report["findings"] if f["rule"] == "check-secret-naming"]
    path = str(zuul_dir / "zuul.yaml")
    assert entries == [
        {
            "file": path,
            "rule": "check-secret-naming",
            "message": "secret name does not match naming pattern: Bad-Secret",
            "references": [{"file": path, "job": None}],
            "severity": "warning",
        },
    ]


def test_cli_json_report_default_has_no_secret_naming(zuul_dir, capsys):
    """By default the json report has no check-secret-naming finding."""
    assert _run(["--output-format", "json", str(zuul_dir)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert all(f["rule"] != "check-secret-naming" for f in report["findings"])


def test_build_report_secret_naming_disabled_by_default():
    """build_report skips the rule when no severity is configured."""
    results = {
        "bad_yaml_files": [],
        "secret_naming": [Finding("Bad", (Reference(None, "a.yaml"),))],
    }
    report = build_report(results, [], {}, warnings_as_errors=False, ignore_warnings=False)
    assert report["findings"] == []


# ---------------------------------------------------------------------------
# #311: inline job nodesets
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "nodeset",
    [
        {"nodes": [{"name": "n", "label": "l"}]},
        {"nodes": {"name": "n", "label": "l"}},
        {"name": "inline", "nodes": [{"name": "n", "label": "l"}]},
        {"nodes": []},
    ],
)
def test_inline_nodeset_is_not_a_reference(nodeset):
    """An inline nodeset (mapping with nodes) is not a reference to a named nodeset."""
    jobs = [{"job": {"name": "j", "nodeset": nodeset}}]
    assert zuul_checker.check_inexistent_nodesets([], jobs) == set()


def test_string_nodeset_is_still_a_reference():
    """A string nodeset is still checked."""
    jobs = [{"job": {"name": "j", "nodeset": "missing"}}, {"job": {"name": "k", "nodeset": "ok"}}]
    nodesets = [{"nodeset": {"name": "ok", "nodes": []}}]
    findings = zuul_checker.find_inexistent_nodesets(nodesets, {"a.yaml": jobs})
    assert findings == [Finding("missing", (Reference("j", "a.yaml"),))]


def test_inline_nodeset_alternatives_are_references():
    """Named alternatives of an inline nodeset are references; inline ones are not."""
    nodeset = {"alternatives": ["missing", "ok", {"nodes": [{"name": "n", "label": "l"}]}]}
    jobs = [{"job": {"name": "j", "nodeset": nodeset}}]
    nodesets = [{"nodeset": {"name": "ok", "nodes": []}}]
    assert zuul_checker.check_inexistent_nodesets(nodesets, jobs) == {"missing"}


def test_cli_inline_nodeset_not_reported(tmp_path, monkeypatch, capsys):
    """End to end: an inline nodeset produces no inexistent-nodeset finding."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "zuul.yaml").write_text(
        textwrap.dedent("""\
            ---
            - job:
                name: j
                nodeset:
                  nodes:
                    - name: n
                      label: l
        """),
        encoding="utf-8",
    )
    assert _run([str(tmp_path / "zuul.yaml")]) == 0
    assert "No inexistent nodesets found" in capsys.readouterr().out
