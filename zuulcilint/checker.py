"""Set of checker functions for Zuul Lint."""

from __future__ import annotations

import pathlib
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping


def _printable(text: str) -> str:
    """Escape control characters (e.g. newlines) so a name stays on one output line."""
    return "".join(ch if ch.isprintable() else ch.encode("unicode_escape").decode() for ch in text)


@dataclass(frozen=True)
class Reference:

    """Where a finding comes from: the job and/or file involved (None when unknown)."""

    job: str | None = None
    file: str | None = None

    def __str__(self) -> str:
        """Render as "job 'x' in path", omitting the unknown parts."""
        parts = []
        if self.job is not None:
            parts.append(f"job '{_printable(self.job)}'")
        if self.file is not None:
            parts.append(f"in {_printable(self.file)}")
        return " ".join(parts)

    def sort_key(self) -> tuple[str, str]:
        """Return a key ordering references by file, then job (None first)."""
        return (self.file or "", self.job or "")


@dataclass(frozen=True)
class Finding:

    """A cross-file finding: the offending name plus where it is referenced.

    ``str()`` gives ``name (job 'x' in path; ...)``, or just the name when no
    reference is known.
    """

    name: str
    references: tuple[Reference, ...] = ()

    def __post_init__(self) -> None:
        """Deduplicate and sort the references so output is deterministic."""
        refs = sorted(set(self.references), key=Reference.sort_key)
        object.__setattr__(self, "references", tuple(refs))

    def __str__(self) -> str:
        """Render the name followed by its references, if any."""
        refs = [str(ref) for ref in self.references if str(ref)]
        name = _printable(self.name)
        return f"{name} ({'; '.join(refs)})" if refs else name

    @property
    def file(self) -> str | None:
        """Return the first referencing file, or None."""
        return self.references[0].file if self.references else None

    @property
    def job(self) -> str | None:
        """Return the first referencing job, or None."""
        return self.references[0].job if self.references else None

    def sort_key(self) -> tuple:
        """Return a key ordering findings by name, then by references."""
        return (self.name, tuple(ref.sort_key() for ref in self.references))


class DuplicateJobFinding(Finding):

    """A job defined in several files; renders as ``name (defined in a, b)``."""

    def __str__(self) -> str:
        """Render the job name followed by the files defining it."""
        files = [_printable(ref.file) for ref in self.references if ref.file is not None]
        name = _printable(self.name)
        return f"{name} (defined in {', '.join(files)})" if files else name


def sort_findings(findings: Iterable[Finding]) -> list[Finding]:
    """Return findings in a deterministic order (by name, then references)."""
    return sorted(findings, key=Finding.sort_key)


def _file_str(file: pathlib.Path | str | None) -> str | None:
    return None if file is None else str(file)


def _iter_jobs(
    jobs_by_file: Mapping[pathlib.Path | str | None, list[dict | None]],
) -> Iterator[tuple[str | None, str | None, dict]]:
    """Yield (file, job name, job definition) for each well-formed job."""
    for file, jobs in jobs_by_file.items():
        for job in jobs or []:
            if not isinstance(job, dict) or not isinstance(job.get("job"), dict):
                continue
            name = job["job"].get("name")
            yield _file_str(file), name if isinstance(name, str) else None, job["job"]


def check_job_playbook_paths(job: dict[str, dict | list[str | dict]]) -> list[str]:
    """Check that all playbooks in a job have a valid path.

    Args:
    ----
        job: A dictionary containing a Zuul job.

    Returns:
    -------
        A list of invalid playbook paths.

    """
    invalid_paths = []

    for key in ["pre-run", "run", "post-run", "cleanup-run"]:
        paths = job.get(key)
        if paths is None:
            continue

        # Convert to list if it's a single object
        if not isinstance(paths, list):
            paths = [paths]

        for path in paths:
            if isinstance(path, str) and not pathlib.Path(path).exists():
                invalid_paths.append(path)
            if (
                isinstance(path, dict)
                and "name" in path
                and not pathlib.Path(path["name"]).exists()
            ):
                invalid_paths.append(path["name"])

    return invalid_paths


def find_invalid_playbook_paths(
    jobs_by_file: Mapping[pathlib.Path | str | None, list[dict | None]],
) -> list[Finding]:
    """Find playbook paths that do not exist, with the job and file using them.

    Each distinct (path, job, file) triple is reported once, so a path listed
    twice by the same job (e.g. in ``pre-run`` and ``run``) is not repeated.

    Args:
    ----
        jobs_by_file: Zuul jobs grouped by the file defining them.

    Returns:
    -------
        A sorted list of findings, one per distinct (path, job, file).

    """
    findings = set()
    for file, job, job_def in _iter_jobs(jobs_by_file):
        for path in check_job_playbook_paths(job_def):
            findings.add(Finding(path, (Reference(job, file),)))
    return sort_findings(findings)


def find_duplicated_jobs(
    jobs: Mapping[pathlib.Path | str, list[dict | None]],
) -> list[Finding]:
    """Find jobs defined in more than one Zuul YAML file.

    Args:
    ----
        jobs: Zuul jobs grouped by the file defining them.

    Returns:
    -------
        A sorted list of findings, one per duplicated job name, whose
        references are the files defining it (the job is the finding's name).

    """
    files_by_job: dict[str, list[str | None]] = {}

    for file, joblist in jobs.items():
        try:
            sublist_set = {
                job["job"]["name"] for job in joblist if isinstance(job["job"].get("name"), str)
            }
        except (KeyError, TypeError, AttributeError):
            continue
        for job in sublist_set:
            files_by_job.setdefault(job, []).append(_file_str(file))

    return sort_findings(
        DuplicateJobFinding(job, tuple(Reference(job, file) for file in files))
        for job, files in files_by_job.items()
        if len(files) > 1
    )


def check_duplicated_jobs(
    jobs: dict[pathlib.Path, list[dict | None]],
) -> set[str]:
    """Check that all jobs are unique in different Zuul YAML files.

    Args:
    ----
        jobs: A dictionary containing a list of Zuul jobs.

    Returns:
    -------
        A set of duplicated job names (see find_duplicated_jobs() for context).

    """
    return {finding.name for finding in find_duplicated_jobs(jobs)}


def _collect_known_nodeset_names(nodesets: list[dict]) -> set[str]:
    """Collect the names of all defined nodesets and their nodes."""
    nodeset_list = set()
    for nodeset in nodesets:
        name = nodeset["nodeset"].get("name")
        if isinstance(name, str):
            nodeset_list.add(name)
        try:
            node_list = nodeset["nodeset"]["nodes"]
        except KeyError:
            continue
        for node in node_list:
            if isinstance(node["name"], str):
                nodeset_list.add(node["name"])
            if isinstance(node["name"], list):
                for node_name in node["name"]:
                    nodeset_list.add(node_name)
    return nodeset_list


def _nodeset_refs(value: object) -> set[str]:
    """Return the named nodesets referenced by a job's ``nodeset`` value.

    The value is either the name of a nodeset (a string) or an inline nodeset
    (a mapping). An inline nodeset with ``nodes`` defines its nodes itself and
    references nothing (#311); one with ``alternatives`` references each
    alternative given by name (inline alternatives are followed recursively).
    """
    if isinstance(value, str):
        return {value}
    if not isinstance(value, dict):
        return set()
    alternatives = value.get("alternatives")
    if not isinstance(alternatives, list):
        return set()
    refs: set[str] = set()
    for alternative in alternatives:
        refs |= _nodeset_refs(alternative)
    return refs


def _job_nodeset_refs(job: dict) -> set[str]:
    """Return the names of the named nodesets a job references."""
    job_def = job.get("job")
    return _nodeset_refs(job_def.get("nodeset")) if isinstance(job_def, dict) else set()


def _missing_nodesets(job: dict, nodeset_list: set[str]) -> set[str]:
    """Return the nodeset names a job references that aren't known nodesets."""
    return _job_nodeset_refs(job) - nodeset_list


def _group_references(refs: Iterable[tuple[str, Reference]]) -> list[Finding]:
    """Build one finding per name from (name, reference) pairs."""
    grouped: dict[str, set[Reference]] = {}
    for name, ref in refs:
        grouped.setdefault(name, set()).add(ref)
    return sort_findings(Finding(name, tuple(r)) for name, r in grouped.items())


def find_inexistent_nodesets(
    nodesets: list[dict],
    jobs_by_file: Mapping[pathlib.Path | str | None, list[dict | None]],
) -> list[Finding]:
    """Find nodesets used by jobs that are not defined.

    Args:
    ----
        nodesets: A list of nodesets.
        jobs_by_file: Zuul jobs grouped by the file defining them.

    Returns:
    -------
        A sorted list of findings, one per missing nodeset name, referencing
        every job (and file) using it.

    """
    nodeset_list = _collect_known_nodeset_names(nodesets)
    refs = []
    for file, jobs in jobs_by_file.items():
        for job in jobs or []:
            if not isinstance(job, dict):
                continue
            name = job.get("job", {}).get("name") if isinstance(job.get("job"), dict) else None
            ref = Reference(name if isinstance(name, str) else None, _file_str(file))
            refs.extend((missing, ref) for missing in _missing_nodesets(job, nodeset_list))
    return _group_references(refs)


def check_inexistent_nodesets(
    nodesets: list[dict],
    jobs: list[dict | None],
) -> set[str]:
    """Check that all used nodesets exist.

    Args:
    ----
        nodesets: A list of nodesets.
        jobs: A list of Zuul jobs.

    Returns:
    -------
        A set of inexistent nodeset names (see find_inexistent_nodesets()).

    """
    return {finding.name for finding in find_inexistent_nodesets(nodesets, {None: jobs})}


def _job_secret_refs(job_secrets: str | dict | list | None) -> set[str]:
    """Return the secret names referenced by a job's ``secrets`` value.

    Items may be a string (the secret name) or a dict whose ``secret`` key is
    the referenced secret name (``name`` is only the Ansible variable name).
    """
    if job_secrets is None:
        return set()
    if not isinstance(job_secrets, list):
        job_secrets = [job_secrets]
    refs = set()
    for item in job_secrets:
        if isinstance(item, str):
            refs.add(item)
        elif isinstance(item, dict) and isinstance(item.get("secret"), str):
            refs.add(item["secret"])
    return refs


def find_inexistent_secrets(
    secrets: list[dict],
    jobs_by_file: Mapping[pathlib.Path | str | None, list[dict | None]],
) -> list[Finding]:
    """Find secrets referenced by jobs that are not defined.

    Args:
    ----
        secrets: A list of Zuul secrets.
        jobs_by_file: Zuul jobs grouped by the file defining them.

    Returns:
    -------
        A sorted list of findings, one per missing secret name, referencing
        every job (and file) using it.

    """
    known = {
        secret["secret"]["name"]
        for secret in secrets
        if isinstance(secret.get("secret"), dict) and "name" in secret["secret"]
    }
    return _group_references(
        (name, Reference(job, file))
        for file, job, job_def in _iter_jobs(jobs_by_file)
        for name in _job_secret_refs(job_def.get("secrets")) - known
    )


def check_inexistent_secrets(
    secrets: list[dict],
    jobs: list[dict | None],
) -> set[str]:
    """Check that all secrets referenced by jobs are defined.

    Args:
    ----
        secrets: A list of Zuul secrets.
        jobs: A list of Zuul jobs.

    Returns:
    -------
        A set of referenced secret names that are not defined
        (see find_inexistent_secrets()).

    """
    return {finding.name for finding in find_inexistent_secrets(secrets, {None: jobs})}


DEFAULT_SECRET_NAME_PATTERN = "[a-z][a-z0-9_]*"  # noqa: S105 -- a regex, not a credential


def find_secret_naming_violations(
    secrets_by_file: Mapping[pathlib.Path | str | None, list[dict | None]],
    pattern: str = DEFAULT_SECRET_NAME_PATTERN,
) -> list[Finding]:
    """Find defined secrets whose name does not match a naming pattern.

    The whole name must match (``re.fullmatch``), so the pattern needs no
    ``^``/``$`` anchors.

    Args:
    ----
        secrets_by_file: Zuul secrets grouped by the file defining them.
        pattern: Regular expression secret names must match in full.

    Returns:
    -------
        A sorted list of findings, one per offending secret name, referencing
        every file defining it.

    """
    regex = re.compile(pattern)
    refs = []
    for file, secrets in secrets_by_file.items():
        for secret in secrets or []:
            if not isinstance(secret, dict) or not isinstance(secret.get("secret"), dict):
                continue
            name = secret["secret"].get("name")
            if isinstance(name, str) and regex.fullmatch(name) is None:
                refs.append((name, Reference(None, _file_str(file))))
    return _group_references(refs)


_RUN_TYPES = ("pre-run", "run", "post-run", "cleanup-run")


def _semaphore_names(semaphores: str | dict | list | None) -> set[str]:
    """Normalize a semaphores value (string, dict or list of either) into names."""
    if semaphores is None:
        return set()
    if not isinstance(semaphores, list):
        semaphores = [semaphores]
    names = set()
    for semaphore in semaphores:
        if isinstance(semaphore, dict):
            semaphore = semaphore.get("name")  # noqa: PLW2901
        if isinstance(semaphore, str):
            names.add(semaphore)
    return names


def find_duplicate_semaphores(
    jobs_by_file: Mapping[pathlib.Path | str | None, list[dict | None]],
) -> list[Finding]:
    """Find semaphores used both by a job and by one of its playbooks.

    Playbooks are the entries of ``pre-run``, ``run``, ``post-run`` and
    ``cleanup-run``. Variants of a job (same name) are combined, as before.

    Args:
    ----
        jobs_by_file: Zuul jobs grouped by the file defining them.

    Returns:
    -------
        A sorted list of findings, one per duplicated semaphore name,
        referencing each job (and every file defining it) involved.

    """
    job_semaphores: dict[str, set[str]] = {}
    playbook_semaphores: dict[str, set[str]] = {}
    job_files: dict[str, set[str | None]] = {}

    for file, job_name, job_def in _iter_jobs(jobs_by_file):
        if job_name is None:
            continue

        job_files.setdefault(job_name, set()).add(file)
        # ``semaphore`` is the deprecated singular alias of ``semaphores``.
        names = job_semaphores.setdefault(job_name, set())
        names.update(_semaphore_names(job_def.get("semaphores")))
        names.update(_semaphore_names(job_def.get("semaphore")))
        playbooks = playbook_semaphores.setdefault(job_name, set())
        for run_type in _RUN_TYPES:
            run_entries = job_def.get(run_type) or []
            if not isinstance(run_entries, list):
                run_entries = [run_entries]
            for run in run_entries:
                if isinstance(run, dict):
                    playbooks.update(_semaphore_names(run.get("semaphores")))

    return _group_references(
        (semaphore, Reference(job_name, file))
        for job_name, names in job_semaphores.items()
        for semaphore in names & playbook_semaphores[job_name]
        for file in job_files[job_name]
    )


def check_duplicate_semaphore(jobs: list[dict | None]) -> set[str]:
    """Check for jobs and their playbooks sharing a semaphore with the same name.

    Args:
    ----
        jobs: A list of Zuul jobs.

    Returns:
    -------
        A set of duplicated semaphores (see find_duplicate_semaphores()).

    """
    return {finding.name for finding in find_duplicate_semaphores({None: jobs})}
