"""The crew command refuses bad input files before any model call (exit code 2, offending field named)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import FIX, JOB_URL
from sidequest.job_crew import InputError, load_inputs

ROOT = Path(__file__).resolve().parent.parent


def write(tmp_path, data) -> Path:
    p = tmp_path / "inputs.json"
    p.write_text(json.dumps(data) if not isinstance(data, str) else data)
    return p


def test_minimal_inputs_are_accepted(tmp_path):
    assert load_inputs(write(tmp_path, {"job_posting_url": JOB_URL})).job_posting_url == JOB_URL


@pytest.mark.parametrize("data, field", [
    ({}, "job_posting_url"),
    ({"job_posting_url": JOB_URL, "budget": 5}, "budget"),
    ({"job_posting_url": "jobs.example.test/x"}, "job_posting_url"),
    ({"job_posting_url": JOB_URL, "personal_writeup": "  "}, "personal_writeup"),
    ({"job_posting_url": JOB_URL, "linkedin_pdf": "/no/such/linkedin.pdf"}, "linkedin_pdf"),
    ("{not json", "--inputs"),
])
def test_bad_inputs_name_the_field(tmp_path, data, field):
    with pytest.raises(InputError) as e:
        load_inputs(write(tmp_path, data))
    assert field in e.value.fields


def test_cli_exits_2_without_calling_the_model(tmp_path):
    # A stand-in `claude` first on PATH leaves a marker if anything tries to call the model.
    bindir = tmp_path / "bin"; bindir.mkdir()
    marker = tmp_path / "model_was_called"
    fake = bindir / "claude"
    fake.write_text(f"#!/bin/sh\ntouch {marker}\n"); fake.chmod(0o755)
    bad = write(tmp_path, {"job_posting_url": JOB_URL, "budget": 5})
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"}
    proc = subprocess.run([sys.executable, "-m", "sidequest", "--config", str(tmp_path / "none.yaml"), "crew",
                           "--inputs", str(bad)], cwd=ROOT, env=env, capture_output=True, text=True)
    assert proc.returncode == 2
    assert "budget" in proc.stderr
    assert not marker.exists()
