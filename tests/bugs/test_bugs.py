"""Does the bench find bugs in the radar? Each version here has one bug on purpose. Takes a few minutes:

    python -m pytest tests/bugs
"""
import os
import subprocess
import sys

import pytest

from pipeline.jobs import ROOT
from pipeline.run import read_junit

EXPECTED = {
    "hann_window": {"test_no_ghosts_around_a_truck"},
    "no_correction": {"test_range"},
    "no_interpolation": {"test_range", "test_speed"},
    "no_window": {"test_speed", "test_no_ghosts_around_a_truck"},
    "deaf": {"test_person", "test_car_far_away"},
    "masking": {"test_person_behind_a_truck"},
    "nervous": {"test_empty_road", "test_no_ghosts_around_a_truck"},
}


@pytest.mark.parametrize("bug", EXPECTED)
def test_the_right_test_finds_the_bug(tmp_path, bug):
    file = tmp_path / "result.xml"
    subprocess.run([sys.executable, "-m", "pytest", "-q", "tests/device", f"--junitxml={file}", "-p", "no:cacheprovider"], cwd=ROOT, env={**os.environ, "RADAR_SOFTWARE": bug}, capture_output=True)
    tests, _ = read_junit(file)
    assert len(tests) == 9 and {t["name"].split(".")[-1] for t in tests if t["state"] == "failed"} == EXPECTED[bug]
