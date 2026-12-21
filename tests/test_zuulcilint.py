"""Zuul Linter Tests.

This module contains tests for the Zuul Linter main module.
"""

import subprocess

import pytest


def test_invalid():
    """Test that the linter correctly detects errors in an invalid Zuul YAML file."""
    with pytest.raises(subprocess.CalledProcessError) as exc_info:
        subprocess.run(
            [
                "python3",
                "-m",
                "zuulcilint",
                "tests/zuul_data_invalid/zuul-config-invalid.yaml",
            ],
            check=True,
            capture_output=True,
        )
    assert "Validation error:" in exc_info.value.stderr.decode("utf-8")


def test_warnings():
    """Test that the linter detects warnings in a valid Zuul YAML file."""
    result = subprocess.run(
        ["python3", "-m", "zuulcilint", "tests/zuul_data"],
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    assert "Found 1 inexistent nodesets" in result.stdout.decode("utf-8")
    assert "Found 2 inexistent secrets" in result.stdout.decode("utf-8")
    assert "Found 1 duplicate jobs" in result.stdout.decode("utf-8")
    assert "Found 1 files with 'yml' extension" in result.stdout.decode("utf-8")


def test_playbook_errors():
    """Test that the linter detects errors in a playbook.

    Raises
    ------
    pytest.fail: If the linter does not detect errors as expected.

    """
    try:
        result = subprocess.run(
            [
                "python3",
                "-m",
                "zuulcilint",
                "--check-playbook-paths",
                "tests/zuul_data",
            ],
            capture_output=True,
            check=False,
        )
        assert result.returncode != 0
        assert "Playbook path errors: 9" in result.stderr.decode("utf-8")
    except subprocess.CalledProcessError as e:
        pytest.fail(f"Subprocess call failed with error: {e}")


def test_secret_requires_exactly_one_of_data_or_oidc():
    """A secret defining both (or neither of) data and oidc is rejected."""
    with pytest.raises(subprocess.CalledProcessError) as exc_info:
        subprocess.run(
            [
                "python3",
                "-m",
                "zuulcilint",
                "tests/zuul_data_invalid/zuul-secret-oidc-and-data.yaml",
            ],
            check=True,
            capture_output=True,
        )
    assert "Validation error:" in exc_info.value.stderr.decode("utf-8")


def test_missing_path_fails():
    """A path that does not exist is an error, not a silent skip (typos in CI)."""
    result = subprocess.run(
        ["python3", "-m", "zuulcilint", "tests/zuul_data", "tests/does-not-exist"],
        capture_output=True,
        check=False,
    )
    assert result.returncode == 1
    assert "path does not exist: tests/does-not-exist" in result.stderr.decode("utf-8")


def test_text_output_shows_finding_context():
    """Cross-file findings name the referencing job and file, in a stable order."""
    outputs = [
        subprocess.run(
            ["python3", "-m", "zuulcilint", "tests/zuul_data"],
            capture_output=True,
            check=False,
        ).stdout.decode("utf-8")
        for _ in range(2)
    ]
    assert outputs[0] == outputs[1]
    out = outputs[0]
    assert "base (defined in tests/zuul_data/jobs.yaml, tests/zuul_data/jobs2.yaml)" in out
    assert "ubuntu-jammy2 (job 'bar' in tests/zuul_data/jobs.yaml)" in out
    assert "crazy-node" not in out
    assert "bar (job 'test-secret' in tests/zuul_data/jobs.yaml)" in out
