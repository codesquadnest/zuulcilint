"""Zuul Linter Tests.

This module contains tests for the Zuul checker module.
"""

import pathlib
import tempfile

import zuulcilint.checker as zuulcilint_checker
import zuulcilint.utils as zuulcilint_utils
from zuulcilint.utils import ZuulObject


def setup_zuul_job_yaml():
    """Create a temporary directory with a list of files.

    Returns
    -------
        A Path object representing the temporary directory.

    """
    tmp_path = pathlib.Path(tempfile.mkdtemp())
    with pathlib.Path.open(tmp_path / "job.yaml", "w", encoding="utf-8") as f:
        f.write(
            """
            - job:
                name: test-job
                pre-run: playbooks/pre-run.yaml
                run: playbooks/run.yaml
                post-run: playbooks/post-run.yaml
            """,
        )
    return tmp_path


def test_check_job_playbook_paths():
    """Test that check_job_playbook_paths() returns a list of invalid paths."""
    tmp_path = setup_zuul_job_yaml()
    jobs = zuulcilint_utils.get_zuul_object_from_yaml(ZuulObject.JOB, tmp_path / "job.yaml")

    assert zuulcilint_checker.check_job_playbook_paths(jobs[0].get(ZuulObject.JOB.value)) == [
        "playbooks/pre-run.yaml",
        "playbooks/run.yaml",
        "playbooks/post-run.yaml",
    ]


def test_check_duplicated_jobs():
    """Test that duplicated_jobs() returns a set of repeated jobs."""
    jobs = {
        pathlib.Path("job1.yaml"): [
            {"job": {"name": "job1"}},
            {"job": {"name": "job2"}},
            {"job": {"name": "job3"}},
        ],
        pathlib.Path("job2.yaml"): [
            {"job": {"name": "job1"}},
            {"job": {"name": "job2"}},
            {"job": {"name": "job3"}},
        ],
    }

    assert zuulcilint_checker.check_duplicated_jobs(jobs) == {"job1", "job2", "job3"}


def test_check_duplicated_jobs_no_duplicates():
    """Test that duplicated_jobs() returns an empty set when there are no repeated jobs."""
    jobs = {
        pathlib.Path("job1.yaml"): [
            {"job": {"name": "job1"}},
            {"job": {"name": "job2"}},
            {"job": {"name": "job3"}},
        ],
        pathlib.Path("job2.yaml"): [
            {"job": {"name": "job4"}},
            {"job": {"name": "job5"}},
            {"job": {"name": "job6"}},
        ],
    }

    assert not zuulcilint_checker.check_duplicated_jobs(jobs)


def test_check_duplicated_jobs_empty_jobs():
    """Test that duplicated_jobs() returns an empty set when there are no jobs."""
    jobs = {}

    result = zuulcilint_checker.check_duplicated_jobs(jobs)
    assert len(result) == 0
    assert type(result) is set


def test_check_duplicated_semaphores_no_duplicates():
    """Test that check_duplicate_semaphore() returns an empty list with no repeated semaphores."""
    jobs = [
        {"job": {"name": "job1", "semaphore": "semaphore1"}},
    ]

    assert len(zuulcilint_checker.check_duplicate_semaphore(jobs)) == 0


def test_check_duplicated_semaphores_different_job():
    """Test that check_duplicate_semaphore() returns an empty list with no repeated semaphores."""
    jobs = [
        {"job": {"name": "job1", "semaphore": "semaphore1"}},
        {"job": {"name": "job2", "semaphore": "semaphore1"}},
        {"job": {"name": "job3", "semaphore": "semaphore2"}},
        {"job": {"name": "job4", "semaphore": "semaphore2"}},
    ]

    assert len(zuulcilint_checker.check_duplicate_semaphore(jobs)) == 0


def test_check_duplicated_semaphores_repeated_semaphores():
    """Test that check_duplicate_semaphore() returns a set of repeated semaphores."""
    jobs = [
        {
            "job": {
                "name": "job1",
                "semaphores": "semaphore1",
                "run": [{"semaphores": "semaphore1"}],
            },
        },
        {
            "job": {
                "name": "job2",
                "semaphores": "semaphore3",
                "run": [{"semaphores": "semaphore2"}],
            },
        },
    ]

    assert zuulcilint_checker.check_duplicate_semaphore(jobs) == {"semaphore1"}


def test_check_duplicated_semaphores_repeated_list_semaphores():
    """Test that check_duplicate_semaphore() returns a set of repeated semaphores.

    Semaphores are defined as a list.
    """
    jobs = [
        {
            "job": {
                "name": "job1",
                "semaphores": ["semaphore1", "semaphore2"],
                "run": [{"semaphores": "semaphore1"}],
            },
        },
        {
            "job": {
                "name": "job2",
                "semaphores": ["semaphore3", "semaphore4"],
                "run": [{"semaphores": "semaphore2"}],
            },
        },
    ]

    assert zuulcilint_checker.check_duplicate_semaphore(jobs) == {"semaphore1"}


def test_check_duplicated_semaphores_run_str():
    """Test that check_duplicate_semaphore() returns a set of repeated semaphores.

    Semaphores are defined as a list and string.
    """
    jobs = [
        {
            "job": {
                "name": "job1",
                "semaphores": ["semaphore1", "semaphore2"],
                "run": "playbooks/dummy.yaml",
            },
        },
        {
            "job": {
                "name": "job2",
                "semaphores": ["semaphore2", "semaphore4"],
                "run": [
                    {"name": "playbooks/dummy.yaml", "semaphores": "semaphore4"},
                    {"name": "playbooks/dummy2.yaml", "semaphores": "semaphore2"},
                ],
            },
        },
    ]
    assert zuulcilint_checker.check_duplicate_semaphore(jobs) == {"semaphore2", "semaphore4"}


def test_check_duplicated_semaphores_multi_job():
    """Test that check_duplicate_semaphore() returns a set of repeated semaphores.

    Semaphores are defined as a string and list.
    """
    jobs = [
        {"job": {"name": "job1", "semaphores": ["semaphore1", "semaphore2"]}},
        {
            "job": {
                "name": "job1",
                "run": [
                    {"name": "playbooks/dummy.yaml", "semaphores": "semaphore1"},
                    {"name": "playbooks/dummy2.yaml", "semaphores": "semaphore2"},
                ],
            },
        },
    ]
    assert zuulcilint_checker.check_duplicate_semaphore(jobs) == {"semaphore1", "semaphore2"}


def test_check_duplicated_semaphores_dict_and_other_run_types():
    """Test that dict-style semaphores and pre/post/cleanup-run playbooks are checked."""
    jobs = [
        {
            "job": {
                "name": "job1",
                "semaphores": [{"name": "semaphore1", "resources-first": True}, "semaphore2"],
                "pre-run": [{"name": "playbooks/pre.yaml", "semaphores": "semaphore1"}],
                "post-run": {"name": "playbooks/post.yaml", "semaphores": ["semaphore2"]},
            },
        },
        {
            "job": {
                "name": "job2",
                "semaphores": {"name": "semaphore3"},
                "cleanup-run": [{"name": "playbooks/cleanup.yaml", "semaphores": "semaphore3"}],
            },
        },
    ]
    assert zuulcilint_checker.check_duplicate_semaphore(jobs) == {
        "semaphore1",
        "semaphore2",
        "semaphore3",
    }


def test_check_duplicated_semaphores_deprecated_singular_alias():
    """The deprecated singular ``semaphore`` job attribute is checked too."""
    jobs = [
        {
            "job": {
                "name": "job1",
                "semaphore": "semaphore1",
                "run": {"name": "playbooks/run.yaml", "semaphores": "semaphore1"},
            },
        },
    ]
    assert zuulcilint_checker.check_duplicate_semaphore(jobs) == {"semaphore1"}


def test_check_duplicated_semaphores_ignores_malformed_jobs():
    """Malformed jobs (schema errors) are skipped instead of crashing the check."""
    jobs = [
        None,
        {"job": None},
        {"job": "foo"},
        {"job": {"name": ["a", "b"], "semaphores": "s1", "run": {"semaphores": "s1"}}},
        {"job": {"semaphores": "s1", "run": {"semaphores": "s1"}}},
    ]
    assert zuulcilint_checker.check_duplicate_semaphore(jobs) == set()


def test_check_duplicated_jobs_ignores_non_string_names():
    """A job whose name is not a string does not crash the duplicate-jobs check."""
    jobs = {
        pathlib.Path("a.yaml"): [{"job": {"name": ["a", "b"]}}, {"job": {"name": "j"}}],
        pathlib.Path("b.yaml"): [{"job": {"name": "j"}}],
    }
    assert zuulcilint_checker.check_duplicated_jobs(jobs) == {"j"}


def test_check_inexistent_nodesets_nodeset_without_name():
    """A nodeset without a name does not crash the inexistent-nodesets check."""
    nodesets = [{"nodeset": {"nodes": [{"name": "n1", "label": "l"}]}}]
    jobs = [{"job": {"name": "j", "nodeset": "missing"}}]
    assert zuulcilint_checker.check_inexistent_nodesets(nodesets, jobs) == {"missing"}


def test_check_inexistent_secrets_fixture():
    """Only secrets referenced by jobs but not defined are reported."""
    path = pathlib.Path("tests/zuul_data_secrets/zuul.yaml")
    secrets = zuulcilint_utils.get_zuul_object_from_yaml(ZuulObject.SECRET, path)
    jobs = zuulcilint_utils.get_zuul_object_from_yaml(ZuulObject.JOB, path)
    assert zuulcilint_checker.check_inexistent_secrets(secrets, jobs) == {
        "missing_string_secret",
        "missing-dict-secret",
    }


def test_check_inexistent_secrets_uses_secret_key_not_variable_name():
    """For dict entries the 'secret' key is the reference; 'name' is just the variable."""
    secrets = [{"secret": {"name": "real-secret", "data": {}}}]
    jobs = [
        {"job": {"name": "j", "secrets": [{"name": "unrelated_var", "secret": "real-secret"}]}},
    ]
    assert zuulcilint_checker.check_inexistent_secrets(secrets, jobs) == set()


def test_check_inexistent_secrets_no_secrets_defined():
    """Every referenced secret is reported when none are defined; malformed entries are skipped."""
    jobs = [
        {"job": {"name": "j1", "secrets": "foo"}},
        {"job": {"name": "j2", "secrets": [{"name": "no_secret_key"}, 42]}},
        {"job": {"name": "j3"}},
        None,
    ]
    assert zuulcilint_checker.check_inexistent_secrets([], jobs) == {"foo"}


def test_find_duplicated_jobs_lists_defining_files():
    """Duplicated jobs carry every file defining them, sorted."""
    jobs = {
        pathlib.Path("b.yaml"): [{"job": {"name": "dup"}}, {"job": {"name": "only-b"}}],
        pathlib.Path("a.yaml"): [{"job": {"name": "dup"}}],
    }
    [finding] = zuulcilint_checker.find_duplicated_jobs(jobs)
    assert finding.name == "dup"
    assert finding.file == "a.yaml"
    assert finding.job == "dup"
    assert [ref.file for ref in finding.references] == ["a.yaml", "b.yaml"]
    assert str(finding) == "dup (defined in a.yaml, b.yaml)"


def test_find_inexistent_nodesets_references_jobs_and_files():
    """A missing nodeset is reported once, with each job and file using it."""
    jobs = {
        "z.yaml": [{"job": {"name": "j2", "nodeset": "missing"}}],
        "a.yaml": [
            {"job": {"name": "j1", "nodeset": "missing"}},
            {"job": {"name": "j3", "nodeset": "known"}},
        ],
    }
    nodesets = [{"nodeset": {"name": "known"}}]
    findings = zuulcilint_checker.find_inexistent_nodesets(nodesets, jobs)
    assert [str(f) for f in findings] == [
        "missing (job 'j1' in a.yaml; job 'j2' in z.yaml)",
    ]
    assert (findings[0].file, findings[0].job) == ("a.yaml", "j1")


def test_find_inexistent_secrets_references_jobs_and_files():
    """Missing secrets are sorted by name and name the referencing job and file."""
    secrets = ["zeta", {"name": "v", "secret": "alpha"}]
    jobs = {"jobs.yaml": [{"job": {"name": "j", "secrets": secrets}}]}
    findings = zuulcilint_checker.find_inexistent_secrets([], jobs)
    assert [str(f) for f in findings] == [
        "alpha (job 'j' in jobs.yaml)",
        "zeta (job 'j' in jobs.yaml)",
    ]


def test_find_duplicate_semaphores_references_job_and_file():
    """A duplicate semaphore names the job and the file defining it."""
    jobs = {
        "jobs.yaml": [
            {
                "job": {
                    "name": "j",
                    "semaphores": "s1",
                    "run": {"name": "r.yaml", "semaphores": "s1"},
                },
            },
        ],
    }
    findings = zuulcilint_checker.find_duplicate_semaphores(jobs)
    assert [str(f) for f in findings] == ["s1 (job 'j' in jobs.yaml)"]


def test_find_invalid_playbook_paths_deduplicated_with_context():
    """The same missing path used twice by one job is reported once; other jobs separately."""
    jobs = {
        "jobs.yaml": [
            {"job": {"name": "j1", "pre-run": "missing.yaml", "run": ["missing.yaml"]}},
            {"job": {"name": "j2", "run": {"name": "missing.yaml"}}},
        ],
    }
    findings = zuulcilint_checker.find_invalid_playbook_paths(jobs)
    assert [str(f) for f in findings] == [
        "missing.yaml (job 'j1' in jobs.yaml)",
        "missing.yaml (job 'j2' in jobs.yaml)",
    ]


def test_finding_without_references_is_just_the_name():
    """Legacy name-only accessors still work and render as bare names."""
    finding = zuulcilint_checker.Finding("name")
    assert str(finding) == "name"
    assert finding.file is None
    assert finding.job is None
    assert str(zuulcilint_checker.Reference(job="j")) == "job 'j'"
    assert str(zuulcilint_checker.DuplicateJobFinding("dup")) == "dup"


def test_finding_text_escapes_control_characters():
    """A name with a newline stays on one line in text output; the raw value is kept."""
    finding = zuulcilint_checker.Finding(
        "bad\nname",
        (zuulcilint_checker.Reference("job\tx", "dir/a\nb.yaml"),),
    )
    text = str(finding)
    assert "\n" not in text
    assert text == "bad\\nname (job 'job\\tx' in dir/a\\nb.yaml)"
    assert finding.name == "bad\nname"


def test_finding_text_keeps_non_ascii():
    """Printable non-ASCII characters are not escaped."""
    assert str(zuulcilint_checker.Finding("nödeset-ü")) == "nödeset-ü"
