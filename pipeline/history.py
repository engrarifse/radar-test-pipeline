"""Remembers every night in a small SQLite file and finds slow changes.

A limit alone is not enough. If the error grows from 0.035 to 0.060 m and the limit is 0.10 m, every test stays green.
The history shows it.
"""
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache

import numpy as np

NEEDED = 6        # nights that are needed before anything is said
EACH = 2          # nights that are needed on each side of a change


class History:
    def __init__(self, file):
        self.file = str(file)
        with closing(self._open()) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS nights (id INTEGER PRIMARY KEY, time TEXT, version TEXT, state TEXT, jobs TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS metrics (night INTEGER REFERENCES nights(id), name TEXT, value REAL)")

    def _open(self):
        return sqlite3.connect(self.file)

    def add(self, version, state, results, time=None):
        with closing(self._open()) as db, db:
            night = db.execute("INSERT INTO nights (time, version, state, jobs) VALUES (?, ?, ?, ?)",
                               (time or datetime.now().isoformat(timespec="seconds"), version, state, json.dumps([r.as_dict() for r in results.values()]))).lastrowid
            db.executemany("INSERT INTO metrics VALUES (?, ?, ?)", [(night, n, v) for r in results.values() for n, v in r.metrics.items()])
        return night

    def set_state(self, night, state):
        with closing(self._open()) as db, db:
            db.execute("UPDATE nights SET state = ? WHERE id = ?", (state, night))

    def last(self):
        with closing(self._open()) as db:
            return db.execute("SELECT COALESCE(MAX(id), 0) FROM nights").fetchone()[0]

    def nights(self, count=30):
        with closing(self._open()) as db:
            rows = db.execute("SELECT id, time, version, state, jobs FROM nights ORDER BY id DESC LIMIT ?", (count,)).fetchall()
        return [dict(zip(("id", "time", "version", "state", "jobs"), (*r[:4], json.loads(r[4])))) for r in reversed(rows)]

    def series(self, count=30):
        """{metric: [(night, version, value)]}"""
        out = {}
        with closing(self._open()) as db:
            for name, night, version, value in db.execute(
                    "SELECT m.name, n.id, n.version, m.value FROM metrics m JOIN nights n ON n.id = m.night WHERE n.id > (SELECT MAX(id) FROM nights) - ? ORDER BY n.id", (count,)):
                out.setdefault(name, []).append((night, version, value))
        return out


@dataclass
class Change:
    metric: str
    night: int          # first night with the new level
    version: str
    before_version: str
    before: float
    after: float
    chance: float       # chance that pure luck looks like this
    worse: bool


def _step(rows):
    """For each row the best place to cut it into two levels, and how big the step is compared with the noise (t value)."""
    n = rows.shape[1]
    places = np.arange(EACH, n - EACH + 1)
    total, squares = np.cumsum(rows, 1), np.cumsum(rows ** 2, 1)
    left, right = total[:, places - 1], total[:, -1:] - total[:, places - 1]
    inside = squares[:, -1:] - left ** 2 / places - right ** 2 / (n - places)
    noise = np.sqrt(np.maximum(inside, 0) / (n - 2) * (1 / places + 1 / (n - places)))
    t = np.abs(left / places - right / (n - places)) / np.maximum(noise, 1e-12)
    return places[t.argmax(1)], t.max(1)


@lru_cache(maxsize=128)
def _luck(n, tries=20000):
    """How big the best step is by pure luck, in n nights without any change. Computed once with normal noise."""
    return np.sort(_step(np.random.default_rng(n).standard_normal((tries, n)))[1])


def find_change(values):
    """(place, chance that it is only luck) of the clearest step, or None."""
    values = np.asarray(values, float)
    if len(values) < NEEDED or np.ptp(values) == 0:
        return None
    place, t = _step((values - values.mean())[None])
    luck = _luck(len(values))
    return int(place[0]), float((1 + len(luck) - np.searchsorted(luck, t[0])) / (len(luck) + 1))


def all_changes(values, chance):
    """Every clear step: after one is found, both sides are searched again."""
    found = find_change(values)
    if not found or found[1] > chance:
        return []
    place = found[0]
    return [*all_changes(values[:place], chance), found, *[(place + p, c) for p, c in all_changes(values[place:], chance)]]


def changes(series, rules, chance=0.01, smallest=0.10):
    """Real changes in all metrics. smallest: a change below 10 percent of the limit is not worth a message."""
    out, limits = [], {r["metric"]: r for r in rules.values()}
    for name, points in series.items():
        rule = limits.get(name)
        values = [v for _, _, v in points]
        if not rule:
            continue
        steps = all_changes(values, chance / len(series))   # many metrics, so each one must be more certain
        edges = [0, *[p for p, _ in steps], len(values)]
        for i, (place, luck) in enumerate(steps, 1):
            before, after = float(np.mean(values[edges[i - 1]:place])), float(np.mean(values[place:edges[i + 1]]))
            if abs(after - before) < smallest * (rule["limit"] if "limit" in rule else 1 - rule["least"]):
                continue
            out.append(Change(name, points[place][0], points[place][1], points[place - 1][1], round(before, 4), round(after, 4), luck, (after > before) == ("limit" in rule)))
    return out
