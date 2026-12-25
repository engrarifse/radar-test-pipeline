"""Connects the device tests to a bench: a virtual one, or a real one with RADAR_BENCH=host:port:port"""
import os
from pathlib import Path

import numpy as np
import pytest
import yaml

from lab.control import EchoGenerator, RadarLink
from lab.server import Bench

RULES = yaml.safe_load((Path(__file__).parents[2] / "requirements.yaml").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def bench():
    address, own = os.environ.get("RADAR_BENCH"), None
    if address:
        host, a, b = address.split(":")
    else:
        own = Bench(os.environ.get("RADAR_SOFTWARE", "1.0"), seed=int(os.environ.get("RADAR_SEED", "1")))
        host, (a, b) = "127.0.0.1", own.ports
    generator, radar = EchoGenerator(f"TCPIP0::{host}::{a}::SOCKET"), RadarLink(host, int(b))
    yield generator, radar
    generator.close()
    radar.close()
    if own:
        own.stop()


@pytest.fixture
def generator(bench):
    return bench[0]


@pytest.fixture
def radar(bench):
    return bench[1]


@pytest.fixture
def scenes():
    """Always the same scenes, so that two versions can be compared."""
    return np.random.default_rng(2026)


@pytest.fixture
def check(record_property):
    """Stores the measured value in the JUnit file, also if the test passes. Then it compares it with the requirement."""
    def compare(requirement, value):
        rule, value = RULES[requirement], round(float(value), 4)
        record_property("requirement", requirement)
        record_property(rule["metric"], value)
        if "limit" in rule:
            assert value <= rule["limit"], f"{requirement}: {rule['metric']} is {value}, the limit is {rule['limit']}"
        else:
            assert value >= rule["least"], f"{requirement}: {rule['metric']} is {value}, it must be at least {rule['least']}"
    return compare
