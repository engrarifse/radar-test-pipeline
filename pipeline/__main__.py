"""python -m pipeline check       checks jobs.yaml
python -m pipeline run         runs the nightly jobs once
python -m pipeline demo        plays 14 nights with different versions of the radar software
python -m pipeline jenkins     writes the Jenkinsfile
"""
import argparse
import shutil
import sys

import yaml

from .history import History, changes
from .jenkins import jenkinsfile
from .jobs import ROOT, JobsError, read
from .report import html
from .run import GREEN, RED, SKIPPED, UNSTABLE, run_all

REPORTS = ROOT / "reports"
RECENT = 7   # a change stays in the state for a week, later it is only in the report
CODES = {GREEN: 0, RED: 1, UNSTABLE: 2}
# An invented story. In night 6 a small mistake comes in: the test stays green. In night 12 it grows, and the test gets red.
STORY = ["1.0"] * 5 + ["1.1+correction=0.75"] * 6 + ["1.2+correction=0.3"] * 3


def one_night(jobs, plan, software, seed, history, folder, quiet=False):
    shutil.rmtree(folder, ignore_errors=True)
    results = run_all(jobs, plan, folder, software, seed, say=lambda r: None if quiet else print(f"  {r.job:12}{r.state:10}{r.seconds:6.1f} s  {r.reason}", flush=True))
    states = {r.state for r in results.values()}
    rules = yaml.safe_load((ROOT / "requirements.yaml").read_text(encoding="utf-8"))
    night = history.add(software, "", results)
    found = changes(history.series(), rules)
    state = RED if states & {RED, SKIPPED} else UNSTABLE if UNSTABLE in states or any(c.worse and night - c.night < RECENT for c in found) else GREEN
    history.set_state(night, state)
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "report.html").write_text(html(history.nights(1)[0], history.series(), found, rules), encoding="utf-8")
    return night, state, results, found


def main(arguments=None):
    parser = argparse.ArgumentParser(prog="python -m pipeline", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["check", "run", "demo", "jenkins"])
    parser.add_argument("--plan", choices=["commit", "nightly"], default="nightly")
    parser.add_argument("--software", default="1.0", help="version of the radar software, also a bug like masking or deaf")
    args = parser.parse_args(arguments)
    try:
        jobs = read()
    except JobsError as error:
        print(f"jobs.yaml is wrong:\n{error}")
        return 1
    if args.what == "check":
        for i, group in enumerate(jobs.order(), 1):
            print(f"step {i}: {', '.join(group)}")
        same = (ROOT / "Jenkinsfile").exists() and (ROOT / "Jenkinsfile").read_text(encoding="utf-8") == jenkinsfile(jobs)
        print("jobs.yaml is correct" if same else "jobs.yaml is correct, but the Jenkinsfile is old. Run: python -m pipeline jenkins")
        return 0 if same else 1
    if args.what == "jenkins":
        (ROOT / "Jenkinsfile").write_text(jenkinsfile(jobs), encoding="utf-8", newline="\n")
        print("Jenkinsfile is written")
        return 0
    REPORTS.mkdir(exist_ok=True)
    demo = args.what == "demo"
    file = REPORTS / ("demo.db" if demo else "history.db")
    if demo:
        file.unlink(missing_ok=True)
        jobs = jobs.model_copy(update={"jobs": {"accuracy": jobs.jobs["accuracy"].model_copy(update={"needs": []})}})   # one job is enough for the story
    history = History(file)
    for software in STORY if demo else [args.software]:
        seed = 100 * (history.last() + 1)   # every night has other noise, but the same night can be repeated
        night, state, _, found = one_night(jobs, args.plan, software, seed, history, REPORTS / "night", quiet=demo)
        note = "; ".join(f"{c.metric} {c.before:g} -> {c.after:g} since night {c.night}" for c in found if c.worse)
        print(f"night {night}: {state:9} software {software:20} {note}", flush=True)
    print("Report: reports/report.html")
    return CODES[state]


if __name__ == "__main__":
    sys.exit(main())
