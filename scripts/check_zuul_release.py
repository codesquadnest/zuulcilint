"""Report whether PyPI has a Zuul release newer than the one the bundled schema targets.

This is a developer tool (it is not shipped in the wheel).  It reads the Zuul version from
the ``title`` of ``zuulcilint/zuul-schema.json`` and compares it with the latest stable
``zuul`` release on PyPI.  Pre-releases are ignored.

Examples:
    python -m scripts.check_zuul_release
    python -m scripts.check_zuul_release --latest 16.0.0

Exit status: 0 if the schema is current, 1 if a newer Zuul exists (the newer version and a
compare link are printed), 2 on errors.

"""

from __future__ import annotations

import argparse
import http.client
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_SCHEMA = Path(__file__).resolve().parent.parent / "zuulcilint" / "zuul-schema.json"
PYPI_URL = "https://pypi.org/pypi/zuul/json"
COMPARE_URL = "https://opendev.org/zuul/zuul/compare/{old}...{new}"
TITLE_VERSION = re.compile(r"Zuul CI (\d+(?:\.\d+)*)")
STABLE_VERSION = re.compile(r"^\d+(?:\.\d+)*$")
TIMEOUT = 30


def schema_zuul_version(schema: Path) -> str:
    """Return the Zuul version named in the schema title."""
    data = json.loads(schema.read_text(encoding="utf-8"))
    title = data.get("title") if isinstance(data, dict) else None
    if not isinstance(title, str):
        msg = f"{schema}: the schema must be an object with a string 'title'"
        raise ValueError(msg)  # noqa: TRY004
    match = TITLE_VERSION.search(title)
    if not match:
        msg = f"no 'Zuul CI <version>' found in the schema title: {title!r}"
        raise ValueError(msg)
    return match.group(1)


def version_key(version: str) -> tuple[int, ...]:
    """Return a sortable key for a dotted numeric version."""
    return tuple(int(part) for part in version.split("."))


def latest_stable(versions: list[str]) -> str | None:
    """Return the highest stable (purely numeric) version, or None."""
    stable = [v for v in versions if STABLE_VERSION.match(v)]
    return max(stable, key=version_key) if stable else None


def fetch_pypi_versions() -> list[str]:
    """Return every version of ``zuul`` known to PyPI."""
    with urllib.request.urlopen(PYPI_URL, timeout=TIMEOUT) as response:
        return list(json.load(response)["releases"])


def is_newer(latest: str, current: str) -> bool:
    """Return True if ``latest`` is a higher version than ``current``."""
    return version_key(latest) > version_key(current)


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA, help="schema file")
    parser.add_argument("--latest", help="use this version instead of asking PyPI (testing)")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point."""
    args = build_parser().parse_args(argv)
    try:
        current = schema_zuul_version(args.schema)
        if args.latest is not None and not STABLE_VERSION.match(args.latest):
            msg = f"--latest must be a stable dotted version, got {args.latest!r}"
            raise ValueError(msg)  # noqa: TRY301
        latest = args.latest or latest_stable(fetch_pypi_versions())
    except (OSError, ValueError, KeyError, http.client.HTTPException) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if latest is None or not is_newer(latest, current):
        print(f"schema targets Zuul {current}; latest stable is {latest}: up to date")
        return 0
    print(f"schema targets Zuul {current}; Zuul {latest} is available")
    print(COMPARE_URL.format(old=current, new=latest))
    return 1


if __name__ == "__main__":
    sys.exit(main())
