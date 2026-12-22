"""Tests for scripts/check_zuul_release.py."""

import http.client
import json

import pytest

from scripts import check_zuul_release as czr

ERROR_STATUS = 2


def _schema(tmp_path, title):
    path = tmp_path / "schema.json"
    path.write_text(json.dumps({"title": title}))
    return path


def test_schema_version_is_read_from_title(tmp_path):
    """The Zuul version comes from the schema title."""
    path = _schema(tmp_path, "JSON/YAML schema for Zuul CI 15.1.0 configuration files")
    assert czr.schema_zuul_version(path) == "15.1.0"


def test_schema_without_version_raises(tmp_path):
    """A title without a version is an error."""
    with pytest.raises(ValueError, match="no 'Zuul CI"):
        czr.schema_zuul_version(_schema(tmp_path, "something else"))


def test_latest_stable_ignores_prereleases_and_sorts_numerically():
    """Pre-releases are ignored and versions sort numerically."""
    versions = ["9.0.0", "15.1.0", "15.10.0", "16.0.0.dev1", "16.0.0rc1"]
    assert czr.latest_stable(versions) == "15.10.0"
    assert czr.latest_stable(["1.0.0rc1"]) is None


def test_is_newer():
    """Version comparison is numeric."""
    assert czr.is_newer("15.2.0", "15.1.0")
    assert not czr.is_newer("15.1.0", "15.1.0")
    assert not czr.is_newer("9.0.0", "15.1.0")


def test_main_up_to_date(tmp_path, capsys):
    """No newer release gives exit 0."""
    path = _schema(tmp_path, "schema for Zuul CI 15.1.0 files")
    assert czr.main(["--schema", str(path), "--latest", "15.1.0"]) == 0
    assert "up to date" in capsys.readouterr().out


def test_main_reports_newer_release(tmp_path, capsys):
    """A newer release gives exit 1 and a compare link."""
    path = _schema(tmp_path, "schema for Zuul CI 15.1.0 files")
    assert czr.main(["--schema", str(path), "--latest", "16.0.0"]) == 1
    out = capsys.readouterr().out
    assert "Zuul 16.0.0 is available" in out
    assert "compare/15.1.0...16.0.0" in out


def test_main_error_on_bad_schema(tmp_path, capsys):
    """A bad schema gives exit 2."""
    path = _schema(tmp_path, "nothing")
    assert czr.main(["--schema", str(path), "--latest", "16.0.0"]) == ERROR_STATUS
    assert "error:" in capsys.readouterr().err


def test_non_object_schema_and_non_string_title_are_errors(tmp_path):
    """Unexpected schema shapes raise ValueError, not AttributeError or TypeError."""
    for content in ("[]", '{"title": null}'):
        path = tmp_path / "s.json"
        path.write_text(content)
        with pytest.raises(ValueError, match="string 'title'"):
            czr.schema_zuul_version(path)


def test_main_rejects_prerelease_override(tmp_path, capsys):
    """An invalid --latest gives the error status, not the newer-release status."""
    path = _schema(tmp_path, "schema for Zuul CI 15.1.0 files")
    assert czr.main(["--schema", str(path), "--latest", "16.0.0rc1"]) == ERROR_STATUS
    assert "--latest" in capsys.readouterr().err


def test_main_incomplete_pypi_response_is_an_error(tmp_path, monkeypatch, capsys):
    """A truncated HTTP response gives the error status."""
    path = _schema(tmp_path, "schema for Zuul CI 15.1.0 files")

    partial = b""

    def truncated():
        raise http.client.IncompleteRead(partial)

    monkeypatch.setattr(czr, "fetch_pypi_versions", truncated)
    assert czr.main(["--schema", str(path)]) == ERROR_STATUS
    assert "error:" in capsys.readouterr().err
