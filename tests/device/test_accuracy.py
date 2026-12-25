"""How exact are distance, speed and angle? 60 different scenes with one car."""
import numpy as np
import pytest


@pytest.fixture(scope="module")
def errors(bench):
    generator, radar = bench
    scenes, out = np.random.default_rng(2026), []
    for _ in range(60):
        car = {"range": round(scenes.uniform(15, 200), 3), "speed": round(scenes.uniform(-48, 48), 3), "angle": round(scenes.uniform(-30, 30), 3)}
        generator.scene(car)
        found = radar.measure()[0]
        assert found, f"the car was not found: {car}"
        out.append([found[0].range - car["range"], found[0].speed - car["speed"], found[0].angle - car["angle"]])
    return np.sqrt((np.array(out) ** 2).mean(0))


def test_range(errors, check):
    check("RNG-001", errors[0])


def test_speed(errors, check):
    check("SPD-001", errors[1])


def test_angle(errors, check):
    check("ANG-001", errors[2])
