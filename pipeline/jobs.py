"""Reads and checks jobs.yaml."""
import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

ROOT = Path(__file__).parent.parent


class JobsError(Exception):
    pass


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")   # a typing mistake is an error and is not ignored


class Settings(Strict):
    nightly: str = "H 1 * * *"
    benches: int = Field(default=1, ge=1, le=50)

    @field_validator("nightly")
    @classmethod
    def _five_parts(cls, value):
        if len(value.split()) != 5 or not re.fullmatch(r"[H\d*/,()\- ]+", value):
            raise ValueError("five parts are needed, for example: H 1 * * 1-5")
        return value


class Job(Strict):
    plan: Literal["commit", "nightly"]
    tests: str
    timeout: int
    needs: list[str] = []
    bench: bool = False
    repeat: int = Field(default=0, ge=0, le=3)

    @field_validator("timeout", mode="before")
    @classmethod
    def _seconds(cls, value):
        found = re.fullmatch(r"(\d+)([smh])", str(value))
        if not found or not int(found[1]):
            raise ValueError("write a time like 90s, 10m or 2h")
        return int(found[1]) * {"s": 1, "m": 60, "h": 3600}[found[2]]


class Jobs(Strict):
    settings: Settings = Settings()
    jobs: dict[str, Job] = Field(min_length=1)

    def chosen(self, plan):
        """nightly contains everything, commit only the quick jobs."""
        return {n: j for n, j in self.jobs.items() if plan == "nightly" or j.plan == "commit"}

    def order(self, plan="nightly"):
        """Groups of jobs that can run at the same time."""
        left, groups, done = dict(self.chosen(plan)), [], set()
        while left:
            ready = [n for n, j in left.items() if set(j.needs) <= done]
            groups.append(ready)
            done |= set(ready)
            for n in ready:
                del left[n]
        return groups


def read(file=ROOT / "jobs.yaml", root=ROOT):
    """All mistakes at once, in words that help."""
    try:
        data = yaml.safe_load(Path(file).read_text(encoding="utf-8"))
        jobs = Jobs.model_validate(data)
    except yaml.YAMLError as error:
        raise JobsError(f"This is not correct YAML: {error}") from error
    except ValidationError as error:
        raise JobsError("\n".join(f"{' > '.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())) from error
    wrong = []
    for name, job in jobs.jobs.items():
        if not re.fullmatch(r"[a-z][a-z0-9_-]*", name):
            wrong.append(f"{name}: use only small letters, digits, - and _")
        if not (Path(root) / job.tests.split("::")[0]).exists():
            wrong.append(f"{name}: {job.tests} does not exist")
        for need in job.needs:
            if need not in jobs.jobs:
                wrong.append(f"{name}: needs {need}, but there is no such job")
            elif job.plan == "commit" and jobs.jobs[need].plan == "nightly":
                wrong.append(f"{name}: runs after each change, but needs the nightly job {need}")
    if not wrong:
        done, rest = set(), dict(jobs.jobs)
        while ready := [n for n, j in rest.items() if set(j.needs) <= done]:
            done |= set(ready)
            rest = {n: j for n, j in rest.items() if n not in done}
        if rest:
            wrong.append(f"these jobs wait for each other: {', '.join(rest)}")
    if wrong:
        raise JobsError("\n".join(wrong))
    return jobs
