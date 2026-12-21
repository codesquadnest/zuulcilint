"""Set of checker functions for Zuul Lint."""

from __future__ import annotations

import pathlib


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


def check_duplicated_jobs(
    jobs: dict[pathlib.Path, list[dict | None]],
) -> set[dict[str, str] | None]:
    """Check that all jobs are unique in different Zuul YAML files.

    Args:
    ----
        jobs: A dictionary containing a list of Zuul jobs.

    Returns:
    -------
        A set of duplicated jobs.

    """
    seen_items = set()
    duplicated_items = set()
    unique_items = set()

    for joblist in jobs.values():
        try:
            sublist_set = {
                job["job"]["name"] for job in joblist if isinstance(job["job"].get("name"), str)
            }
        except (KeyError, TypeError, AttributeError):
            continue
        for job in sublist_set:
            if job in seen_items:
                duplicated_items.add(job)
            seen_items.add(job)
        unique_items.update(sublist_set)

    return duplicated_items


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


def _job_nodesets(job: dict) -> list[dict] | None:
    """Return the nodeset entries referenced by a job, or None if it has none."""
    try:
        if isinstance(job["job"]["nodeset"], str):
            return [{"name": job["job"]["nodeset"]}]
        return job["job"]["nodeset"]["nodes"]
    except KeyError:
        return None


def _record_inexistent_nodeset(
    nodeset: dict | str,
    job_nodesets: list[dict] | dict,
    nodeset_list: set[str],
    inexistent_nodesets: set[str],
) -> None:
    """Add nodeset's name to inexistent_nodesets if it isn't a known nodeset."""
    try:
        if nodeset["name"] not in nodeset_list:
            inexistent_nodesets.add(nodeset["name"])
    except TypeError:
        name = job_nodesets.get("name", None)
        if name and name not in nodeset_list:
            inexistent_nodesets.add(job_nodesets["name"])


def check_inexistent_nodesets(
    nodesets: list[dict],
    jobs: list[dict | None],
) -> list[dict[str, str]]:
    """Check that all used nodesets exist.

    Args:
    ----
        nodesets: A list of nodesets.
        jobs: A list of Zuul jobs.

    Returns:
    -------
        A list of inexistent nodesets.

    """
    nodeset_list = _collect_known_nodeset_names(nodesets)
    inexistent_nodesets = set()

    for job in jobs:
        job_nodesets = _job_nodesets(job)
        if job_nodesets is None:
            continue
        for nodeset in job_nodesets:
            _record_inexistent_nodeset(nodeset, job_nodesets, nodeset_list, inexistent_nodesets)

    return inexistent_nodesets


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
        A set of referenced secret names that are not defined.

    """
    known = {
        secret["secret"]["name"]
        for secret in secrets
        if isinstance(secret.get("secret"), dict) and "name" in secret["secret"]
    }
    inexistent_secrets = set()
    for job in jobs:
        if not isinstance(job, dict) or not isinstance(job.get("job"), dict):
            continue
        inexistent_secrets.update(_job_secret_refs(job["job"].get("secrets")) - known)
    return inexistent_secrets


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


def check_duplicate_semaphore(jobs: list[dict | None]) -> set[str]:
    """Check for jobs and their playbooks sharing a semaphore with the same name.

    Playbooks are the entries of ``pre-run``, ``run``, ``post-run`` and
    ``cleanup-run``.

    Args:
    ----
        jobs: A list of Zuul jobs.

    Returns:
    -------
        A set of duplicated semaphores.

    """
    job_semaphores: dict[str, set[str]] = {}
    playbook_semaphores: dict[str, set[str]] = {}

    for job in jobs:
        if not isinstance(job, dict) or not isinstance(job.get("job"), dict):
            continue

        job_def = job["job"]
        job_name = job_def.get("name")
        if not isinstance(job_name, str):
            continue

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

    duplicate_semaphores = set()
    for job_name, names in job_semaphores.items():
        duplicate_semaphores |= names & playbook_semaphores[job_name]
    return duplicate_semaphores
