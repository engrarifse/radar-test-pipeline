"""The pipeline itself: a test system with a bug is worse than no test system."""
import numpy as np
import pytest

from pipeline.history import History, changes, find_change
from pipeline.jenkins import jenkinsfile
from pipeline.jobs import ROOT, Jobs, JobsError, read
from pipeline.report import html
from pipeline.run import GREEN, RED, SKIPPED, UNSTABLE, Result, run_all

RULES = {"A": {"text": "a", "metric": "a", "limit": 0.1}, "B": {"text": "b", "metric": "b", "least": 0.9}}


def job(tests, **more):
    return {"plan": "commit", "tests": tests, "timeout": "60s", **more}


@pytest.fixture
def play(tmp_path):
    """Runs small test files in an empty folder."""
    def run(files, jobs, plan="nightly"):
        for name, text in files.items():
            (tmp_path / name).write_text(text)
        return run_all(Jobs.model_validate({"jobs": jobs}), plan, tmp_path / "out", root=tmp_path)
    return run


GOOD, BAD = "def test_a(record_property):\n    record_property('x', 1.5)\n", "def test_a(): assert 0, 'broken'\n"


def test_own_files_fit_together():
    assert (ROOT / "Jenkinsfile").read_text(encoding="utf-8") == jenkinsfile(read())


def test_green_red_and_skipped(play):
    r = play({"good.py": GOOD, "bad.py": BAD}, {"a": job("good.py"), "b": job("bad.py", needs=["a"]), "c": job("good.py", needs=["b"]), "d": job("good.py", needs=["c"])})
    assert [x.state for x in r.values()] == [GREEN, RED, SKIPPED, SKIPPED]
    assert r["a"].metrics == {"x": 1.5} and "broken" in r["b"].tests[0]["message"]


def test_green_after_red_is_unstable_and_never_green(play):
    text = "import pathlib\ndef test_a(record_property):\n    p = pathlib.Path('seen')\n    first = not p.exists()\n    p.write_text('')\n    record_property('x', 1 if first else 2)\n    assert not first\n"
    r = play({"t.py": text}, {"a": job("t.py", repeat=2)})["a"]
    assert r.state == UNSTABLE and r.tries == 2 and r.metrics == {"x": 1}   # the first measurement counts


def test_job_that_hangs_is_stopped(play):
    r = play({"t.py": "import time\ndef test_a(): time.sleep(60)\n"}, {"a": job("t.py", timeout="3s")})["a"]
    assert r.state == RED and "stopped after 3 s" in r.reason and r.seconds < 15


@pytest.mark.parametrize("text", ["", "import nothing_like_this\n", "import os\ndef test_a(): os._exit(0)\n"])
def test_a_job_without_a_result_is_red(play, text):
    """An empty test file, a broken import and a crash that looks like success must never be green."""
    assert play({"t.py": text}, {"a": job("t.py")})["a"].state == RED


def test_only_one_job_uses_the_bench(play):
    text = "import os, time\ndef test_a():\n    os.mkdir('busy')\n    time.sleep(0.5)\n    os.rmdir('busy')\n"
    assert {r.state for r in play({"t.py": text}, {n: job("t.py", bench=True) for n in "abc"}).values()} == {GREEN}


def test_commit_plan_leaves_out_nightly_jobs(play):
    assert list(play({"good.py": GOOD}, {"a": job("good.py"), "b": job("good.py", plan="nightly")}, "commit")) == ["a"]


@pytest.mark.parametrize("change, word", [
    ({"needs": ["x"]}, "no such job"), ({"timeout": "soon"}, "write a time"), ({"timeout": "0m"}, "write a time"), ({"tests": "nowhere"}, "does not exist"),
    ({"tets": "good.py"}, "Extra inputs"), ({"needs": ["a"]}, "wait for each other"), ({"plan": "sometimes"}, "commit"),
])
def test_mistakes_in_the_file_are_explained(tmp_path, change, word):
    import yaml
    (tmp_path / "good.py").write_text(GOOD)
    file = tmp_path / "jobs.yaml"
    file.write_text(yaml.safe_dump({"jobs": {"a": job("good.py") | change}}))
    with pytest.raises(JobsError, match=word):
        read(file, tmp_path)


def test_nightly_time_cannot_carry_code():
    with pytest.raises(ValueError):
        Jobs.model_validate({"settings": {"nightly": "H 1 * * *') } evil('"}, "jobs": {"a": job("x")}})


def points(values, name="a"):
    return {name: [(i + 1, f"1.{i}", v) for i, v in enumerate(values)]}


def test_small_step_below_the_limit_is_found_after_two_nights():
    r = np.random.default_rng(1)
    values = np.r_[0.035 + 0.001 * r.standard_normal(5), 0.067 + 0.001 * r.standard_normal(2)]
    found = changes(points(values), RULES)
    assert [(c.night, c.version, c.before_version, c.worse) for c in found] == [(6, "1.5", "1.4", True)]


def test_direction_is_right_for_both_kinds_of_limits():
    values = [0.95, 0.951, 0.949, 0.95, 0.91, 0.911, 0.909, 0.91]
    assert changes(points(values, "b"), RULES)[0].worse and not changes(points(values[::-1], "b"), RULES)[0].worse


def test_noise_gives_few_false_alarms():
    r, alarms = np.random.default_rng(2), 0
    for _ in range(300):
        found = find_change(r.standard_normal(20))
        alarms += found[1] < 0.01
    assert alarms <= 9    # 3 are expected


def test_no_message_for_unimportant_changes_and_short_series():
    assert changes(points([0.0350, 0.0351, 0.0349, 0.0350, 0.0370, 0.0371, 0.0369]), RULES) == []
    assert find_change([1, 1, 1, 9, 9]) is None and find_change([1.0] * 10) is None


def test_history_and_report(tmp_path):
    h = History(tmp_path / "h.db")
    for i in range(4):
        night = h.add(f"1.{i}<b>", "", {"a": Result("a", GREEN, metrics={"a": 0.05 + i / 100})})
        h.set_state(night, GREEN)
    assert h.last() == 4 and [v for _, _, v in h.series()["a"]] == pytest.approx([0.05, 0.06, 0.07, 0.08])
    page = html(h.nights(1)[0], h.series(), [], RULES)
    assert "1.3&lt;b&gt;" in page and "<b>" not in page and "<svg" in page
