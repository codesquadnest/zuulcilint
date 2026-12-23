"""Machine-readable (JSON/YAML) reports of zuulcilint findings."""

from __future__ import annotations

import json
import pathlib
import sys

import yaml

from zuulcilint.checker import Finding
from zuulcilint.config import DEFAULT_RULES

OUTPUT_FORMATS = ("text", "json", "yaml")

# results key -> (rule name, message prefix)
_RULE_FINDINGS = {
    "duplicated_jobs": ("check-duplicated-jobs", "duplicate job"),
    "inexistent_nodesets": ("check-inexistent-nodesets", "inexistent nodeset"),
    "inexistent_secrets": ("check-inexistent-secrets", "inexistent secret"),
    "duplicate_semaphores": ("check-duplicate-semaphore", "duplicate semaphore"),
    "playbook_paths": ("check-playbook-paths", "invalid playbook path"),
    "secret_naming": ("check-secret-naming", "secret name does not match naming pattern"),
}


def _sort_key(item: Finding | str) -> tuple:
    return item.sort_key() if isinstance(item, Finding) else (str(item), ())


def _rule_entry(rule: str, prefix: str, item: Finding | str) -> dict:
    """Build a report entry for a rule finding.

    ``file`` and ``job`` are those of the first reference (references are
    sorted by file, then job); ``references`` lists every job/file involved.
    For duplicated jobs, the references are the files defining the job.
    """
    if not isinstance(item, Finding):
        return {"file": None, "rule": rule, "message": f"{prefix}: {item}"}
    entry: dict = {"file": item.file, "rule": rule, "message": f"{prefix}: {item.name}"}
    if item.job is not None:
        entry["job"] = item.job
    if item.references:
        entry["references"] = [
            {"file": ref.file, "job": ref.job} for ref in item.references
        ]
    return entry


def missing_path_findings(paths: list[str]) -> list[dict]:
    """Build a report entry, without severity, for each missing command-line path."""
    return [
        {"file": path, "rule": "path", "message": f"path does not exist: {path}"}
        for path in paths
    ]


def build_report(
    results: dict,
    schema_findings: list[dict],
    rule_severities: dict,
    *,
    warnings_as_errors: bool,
    ignore_warnings: bool,
) -> dict:
    """Build a serializable report mirroring the severities used by the text output.

    Args:
    ----
        results: The flat per-rule results dictionary built by main().
        schema_findings: Per-file schema/YAML errors collected by lint().
        rule_severities: Effective per-rule severity mapping.
        warnings_as_errors: Promote warnings to errors.
        ignore_warnings: Drop warnings from the report (ignored with warnings_as_errors).

    Returns:
    -------
        A dict with "passed", "summary" and "findings" keys.

    """
    findings: list[dict] = [{**f, "severity": "error"} for f in schema_findings]

    warnings: list[dict] = [
        {
            "file": str(path),
            "rule": "file-extension",
            "message": "file uses the 'yml' extension and was skipped",
        }
        for path in results["bad_yaml_files"]
    ]
    warnings.extend(missing_path_findings(results.get("missing_paths", [])))
    for key, (rule, prefix) in _RULE_FINDINGS.items():
        severity = rule_severities.get(rule, DEFAULT_RULES[rule])
        if severity == "disable":
            continue
        for item in sorted(results.get(key, []), key=_sort_key):
            entry = _rule_entry(rule, prefix, item)
            if severity == "error":
                findings.append({**entry, "severity": "error"})
            else:
                warnings.append(entry)

    if warnings_as_errors:
        findings.extend({**w, "severity": "error"} for w in warnings)
    elif not ignore_warnings:
        findings.extend({**w, "severity": "warning"} for w in warnings)

    n_errors = sum(1 for f in findings if f["severity"] == "error")
    n_warnings = len(findings) - n_errors
    return {
        "passed": n_errors == 0,
        "summary": {"errors": n_errors, "warnings": n_warnings},
        "findings": findings,
    }


def build_abort_report(
    findings: list[dict],
    abort_findings: list[dict],
    path_findings: list[dict] | None = None,
) -> dict:
    """Build a failed report for a run that stopped early.

    Args:
    ----
        findings: Schema/YAML errors collected before the run stopped.
        abort_findings: The error(s) that stopped the run; one already present in
            findings for the same file and rule is not repeated.
        path_findings: Missing paths skipped before the run stopped, with their severity.

    Returns:
    -------
        A dict with "passed" (always False), "summary" and "findings" keys.

    """
    seen = {(f["file"], f["rule"]) for f in findings}
    errors = [
        {**f, "severity": "error"}
        for f in [*findings, *(a for a in abort_findings if (a["file"], a["rule"]) not in seen)]
    ]
    all_findings = [*errors, *(path_findings or [])]
    n_errors = sum(1 for f in all_findings if f["severity"] == "error")
    return {
        "passed": False,
        "summary": {"errors": n_errors, "warnings": len(all_findings) - n_errors},
        "findings": all_findings,
    }


def render_report(report: dict, output_format: str) -> str:
    """Serialize a report as JSON or YAML (safe dumper)."""
    if output_format == "json":
        return json.dumps(report, indent=2) + "\n"
    if output_format == "yaml":
        return yaml.safe_dump(
            report, sort_keys=False, default_flow_style=False, allow_unicode=True,
        )
    msg = f"unsupported output format: {output_format}"
    raise ValueError(msg)


def write_report(report: dict, output_format: str, output_file: str | None, stream=None) -> None:
    """Write a rendered report to output_file, or to stream (default stdout)."""
    content = render_report(report, output_format)
    if output_file:
        pathlib.Path(output_file).write_text(content, encoding="utf-8")
    else:
        (stream or sys.stdout).write(content)
