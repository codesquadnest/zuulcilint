"""Set of utility functions for Zuul Lint."""

from __future__ import annotations

import json
import pathlib
import sys
from collections import defaultdict
from enum import Enum

import yaml


class MsgSeverity(Enum):

    """Enum for message severity."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"
    SUCCESS = "success"


class MsgTypeColor(Enum):

    """Enum for message type colors."""

    ERROR = "\33[1;49;31m"
    WARNING = "\33[1;49;33m"
    INFO = "\33[1;49;34m"
    SUCCESS = "\33[1;49;32m"
    DEFAULT = "\33[1;49;37m"
    RESET = "\33[0m"


class ZuulObject(Enum):

    """Enum representing Zuul objects."""

    JOB = "job"
    NODESET = "nodeset"
    PIPELINE = "pipeline"
    PRAGMA = "pragma"
    PROJECT = "project"
    QUEUE = "queue"
    SECRET = "secret"  # noqa: S105 -- Zuul object name, not a credential
    SEMAPHORE = "semaphore"
    TEMPLATE = "project-template"


class LintAbortError(SystemExit):

    """An error that stops the run before all files are checked.

    It is a SystemExit with status 1, so callers that do not handle it exit as
    before; the CLI catches it to still write a json/yaml report.
    """

    def __init__(self, findings: list[dict]) -> None:
        """Store the report findings ({"file", "rule", "message"}) describing the error."""
        super().__init__(1)
        self.findings = findings


def abort(rule: str, message: str, file: str | pathlib.Path | None = None) -> None:
    """Print message to stderr and stop the run with a LintAbortError.

    Raises
    ------
        LintAbortError: Always.

    """
    print(message, file=sys.stderr)
    raise LintAbortError(
        [{"file": None if file is None else str(file), "rule": rule, "message": message}],
    )


def get_zuul_schema(schema_file: str) -> dict:
    """Load the Zuul schema from a JSON file.

    Args:
    ----
        schema_file: The path to the JSON schema file.

    Returns:
    -------
        A dictionary representing the Zuul schema.

    """
    try:
        with pathlib.Path.open(schema_file, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        abort("schema-file", f"Schema file not found: {schema_file}", schema_file)
    except json.JSONDecodeError:
        abort("schema-file", f"Invalid JSON in schema file: {schema_file}", schema_file)


def get_zuul_yaml_files(path: pathlib.Path) -> dict[str, list[pathlib.Path]]:
    """Retrieve a dictionary of Zuul YAML/YML files from the specified path.

    Args:
    ----
        path (Path): The path to search for Zuul YAML files.

    Returns:
    -------
        dict[str, List[Path]]: A dictionary containing the keys 'good_yaml'(.yaml) and
        'bad_yaml'(.yml), where values are lists containing the Path objects for each
        of the file extensions found.

    """
    zuul_yaml_files = defaultdict(list)

    if path.is_file():
        if path.suffix == ".yaml":
            zuul_yaml_files["good_yaml"].append(path)
        elif path.suffix == ".yml":
            zuul_yaml_files["bad_yaml"].append(path)
    elif path.is_dir():
        for p in path.iterdir():
            for file_type, yaml_file_path in get_zuul_yaml_files(p).items():
                zuul_yaml_files[file_type].extend(yaml_file_path)

    else:
        print(f"Skipping {path}")

    return zuul_yaml_files


def get_zuul_object_from_yaml(
    obj_type: ZuulObject,
    zuul_yaml_file: str,
) -> list[dict[str, str] | None]:
    """Retrieve a list of Zuul objects from the specified YAML file.

    Args:
    ----
        obj_type: The type of object to search for.
        zuul_yaml_file: The path to the YAML file to search for Zuul objects.

    Returns:
    -------
        A list of dictionaries representing the Zuul objects found.

    """
    try:
        with pathlib.Path.open(zuul_yaml_file, encoding="utf-8") as f:
            data = yaml.safe_load(f)
            if data is None:
                return []
            # Non-mapping values (e.g. ``- job: foo``) are schema errors; skip them
            # here so the rule checks don't crash on them.
            key = obj_type.value
            return [obj for obj in data if obj.get(key) and isinstance(obj[key], dict)]
    except FileNotFoundError:
        abort("path", f"Zuul YAML file not found: {zuul_yaml_file}", zuul_yaml_file)
    except yaml.YAMLError:
        abort("yaml-syntax", f"Invalid YAML in Zuul YAML file: {zuul_yaml_file}", zuul_yaml_file)
    except AttributeError:
        abort("schema", f"Invalid Zuul YAML file detected: {obj_type}", zuul_yaml_file)


def get_playbook_paths_from_job(job: dict[str, str] | None) -> list[str | None]:
    """Retrieve a list of playbook paths from the specified job.

    Args:
    ----
        job: A dictionary representing a Zuul job.

    Returns:
    -------
        A list of playbook paths.

    """
    path_keys = ["pre-run", "run", "post-run"]

    return [job.get(key) for key in path_keys if job.get(key)]


def get_files_with_extension(path: str, extension: str) -> list[pathlib.Path]:
    """Get files with provided extension from provided path and it's subdirectories.

    Args:
    ----
        path: path to directory to search
        extension: file extension to search for

    Returns:
    -------
        A list of files with provided extension.

    """
    return list(pathlib.Path(path).rglob(f"*.{extension}"))


def encrypted_pkcs1_oaep_constructor(loader: yaml.SafeLoader, node: yaml.Node) -> str | list:
    """Handle the !encrypted/pkcs1-oaep custom YAML tag supported by Zuul.

    Args:
    ----
        loader: The YAML loader.
        node: The YAML node.

    Raises:
    ------
    yaml.constructor.ConstructorError: Unsupported node type.

    Returns:
    -------
        The value loaded from the YAML node.

    """
    if isinstance(node, yaml.ScalarNode):
        # Handle scalar node
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        # Handle sequence node
        return loader.construct_sequence(node)

    # Handle other node types if needed
    raise yaml.constructor.ConstructorError(
        None,
        None,
        f"invalid node type: '{type(node)}'",
        node.start_mark,
    )


def override_control_tags_constructor(
    loader: yaml.SafeLoader, node: yaml.Node,
) -> str | list | dict:
    """Handle the YAML !override and !inherit tags supported by Zuul.

    Args:
    ----
        loader (yaml.SafeLoader): The YAML loader.
        node (yaml.Node): A YAML node.

    Raises:
    ------
        yaml.constructor.ConstructorError: Unsupported node type.

    Returns:
    -------
        The value loaded from the YAML node.

    """
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node)

    raise yaml.constructor.ConstructorError(
        None,
        None,
        f"invalid node type: '{type(node)}'",
        node.start_mark,
    )


def print_bold(msg: str, msg_type: MsgSeverity) -> None:
    """Print a bold message.

    Args:
    ----
        msg: The message to print.
        msg_type: The type of message to print.

    Returns:
    -------
        None.

    """
    if msg_type == MsgSeverity.ERROR:
        print(f"\n{MsgTypeColor.ERROR.value}{msg}{MsgTypeColor.RESET.value}", file=sys.stderr)
    elif msg_type == MsgSeverity.WARNING:
        print(f"\n{MsgTypeColor.WARNING.value}{msg}{MsgTypeColor.RESET.value}")
    elif msg_type == MsgSeverity.INFO:
        print(f"\n{MsgTypeColor.INFO.value}{msg}{MsgTypeColor.RESET.value}")
    elif msg_type == MsgSeverity.SUCCESS:
        print(f"\n{MsgTypeColor.SUCCESS.value}{msg}{MsgTypeColor.RESET.value}")
    else:
        print(f"{MsgTypeColor.DEFAULT.value}{msg}{MsgTypeColor.RESET.value}")


HINT_MAX_LENGTH = 200


def format_schema_path(path: list) -> str:
    """Format a schema error path inside a Zuul item, e.g. ``job.required-projects[1]``.

    The leading list index (the position of the item in the file) is dropped; it is
    already reported in the ``Path`` line.
    """
    parts = list(path)
    if parts and isinstance(parts[0], int):
        parts = parts[1:]
    text = ""
    for part in parts:
        if isinstance(part, int):
            text += f"[{part}]"
        else:
            text += f".{part}" if text else str(part)
    return text


_GENERIC_VALIDATORS = frozenset(("type", "anyOf", "oneOf"))


def _leaves(error) -> list:
    if not error.context:
        return [error]
    return [leaf for sub in error.context for leaf in _leaves(sub)]


def _max_depth(error) -> int:
    depth = len(error.absolute_path)
    return max([depth, *(_max_depth(c) for c in error.context or [])])


def _branch_score(errors: list) -> tuple:
    leaves = [leaf for e in errors for leaf in _leaves(e)]
    # A leaf type/oneOf/anyOf error means the value does not have the alternative's shape.
    only_shape_mismatches = all(leaf.validator in _GENERIC_VALIDATORS for leaf in leaves)
    return (only_shape_mismatches, len(leaves), -max(_max_depth(e) for e in errors))


def _most_specific(error):
    """Descend into ``anyOf``/``oneOf`` sub-errors towards the most specific one.

    At each level the alternative (sub-schema) that fits best wins: alternatives that
    fail only on the value's shape (a list where a mapping is expected, ...) come last,
    then fewer failures and a deeper position in the document win.  Within the chosen
    alternative the deepest error that is not a plain type/alternative mismatch is
    followed.
    """
    while error.context:
        branches: dict[object, list] = defaultdict(list)
        for sub in error.context:
            key = sub.relative_schema_path[0] if sub.relative_schema_path else None
            branches[key].append(sub)
        branch = min(branches.values(), key=_branch_score)
        error = max(
            branch,
            key=lambda c: (_max_depth(c), c.validator not in _GENERIC_VALIDATORS),
        )
    return error


def schema_error_hint(error) -> str | None:
    """Return a hint pointing at the most specific cause of an ``anyOf``/``oneOf`` error.

    Errors such as "... is not valid under any of the given schemas" do not say which
    part of the value is wrong.  The hint is formatted as ``<path>: <message>`` with the
    message truncated to ``HINT_MAX_LENGTH`` characters.  It is a heuristic: for
    connection-keyed pipeline entries (where the driver is unknown) it can point at the
    schema of another driver.
    """
    if not error.context:
        return None
    best = _most_specific(error)
    message = best.message
    if len(message) > HINT_MAX_LENGTH:
        message = message[: HINT_MAX_LENGTH - 3] + "..."
    location = format_schema_path(best.absolute_path)
    return f"{location}: {message}" if location else message
