"""Runs the jobs: independent jobs at the same time, bench jobs one after another on each bench."""
import os
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .jobs import ROOT

GREEN, UNSTABLE, RED, SKIPPED = "green", "unstable", "red", "skipped"


@dataclass
class Result:
    job: str
    state: str
    seconds: float = 0.0
    tries: int = 0
    reason: str = ""
    tests: list = field(default_factory=list)     # {name, state, seconds, message}
    metrics: dict = field(default_factory=dict)   # name: value

    def as_dict(self):
        return asdict(self)


def read_junit(file):
    """JUnit XML is what pytest writes and what Jenkins and GitLab read."""
    tests, metrics = [], {}
    for case in ET.parse(file).iter("testcase"):
        bad = next((case.find(k) for k in ("failure", "error") if case.find(k) is not None), None)
        state = "failed" if bad is not None else "skipped" if case.find("skipped") is not None else "passed"
        tests.append({"name": f"{case.get('classname', '')}.{case.get('name')}".strip("."), "state": state, "seconds": float(case.get("time", 0)),
                      "message": bad.get("message", "")[:300] if bad is not None else ""})
        for p in case.iter("property"):
            if p.get("name") != "requirement":
                metrics[p.get("name")] = float(p.get("value"))
    return tests, metrics


def run_job(name, job, folder, software, seed, root=ROOT):
    folder.mkdir(parents=True, exist_ok=True)
    states, begin, result = [], time.time(), Result(name, RED)
    for number in range(1, job.repeat + 2):
        file = folder / f"{name}-{number}.xml"
        file.unlink(missing_ok=True)
        # a list and no shell: nothing in jobs.yaml can become a command
        command = [sys.executable, "-m", "pytest", "-q", job.tests, f"--junitxml={file}", "-p", "no:cacheprovider"]
        with open(folder / f"{name}-{number}.log", "w", encoding="utf-8") as log:
            try:
                code = subprocess.run(command, cwd=root, stdout=log, stderr=subprocess.STDOUT, timeout=job.timeout,
                                      env={**os.environ, "RADAR_SOFTWARE": software, "RADAR_SEED": str(seed + number)}).returncode
                reason = ""
            except subprocess.TimeoutExpired:
                code, reason = -1, f"stopped after {job.timeout} s"
        tests, metrics = [], {}
        if file.exists():
            tests, metrics = read_junit(file)
        elif not reason:
            reason = f"no result file, exit code {code}"
        if code == 0 and not tests:
            code, reason = 5, "no test was found"
        states.append(code == 0)
        if number == 1 or states[-1]:
            result.tests, result.metrics, result.reason = tests, result.metrics or metrics, reason   # the first measurement counts, not the best one
        if code == 0:
            break
    result.state = GREEN if states == [True] else UNSTABLE if states[-1] else RED
    if result.state == UNSTABLE:
        result.reason = f"red first, green in try {len(states)}"
    result.tries, result.seconds = len(states), round(time.time() - begin, 1)
    return result


def run_all(jobs, plan, folder, software="1.0", seed=0, root=ROOT, say=lambda *_: None):
    """Returns {name: Result} in the order of the file."""
    chosen, done, running = jobs.chosen(plan), {}, {}
    benches = threading.Semaphore(jobs.settings.benches)

    def work(name, job):
        if not job.bench:
            return run_job(name, job, folder, software, seed, root)
        with benches:
            return run_job(name, job, folder, software, seed, root)

    with ThreadPoolExecutor(8) as pool:
        while len(done) < len(chosen):
            for name, job in chosen.items():
                if name in done or name in running.values():
                    continue
                broken = [n for n in job.needs if n in done and done[n].state in (RED, SKIPPED)]
                if broken:
                    done[name] = Result(name, SKIPPED, reason=f"{', '.join(broken)} is not green")
                    say(done[name])
                elif all(n in done for n in job.needs):
                    running[pool.submit(work, name, job)] = name
            if running:
                for ready in wait(running, return_when=FIRST_COMPLETED).done:
                    name = running.pop(ready)
                    done[name] = ready.result()
                    say(done[name])
    return {n: done[n] for n in chosen}
