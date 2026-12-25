"""The radar software against physics, without a bench."""
import numpy as np
import pytest
from hypothesis import given, settings, strategies as st
from scipy import stats
from scipy.special import gammainccinv

from radar.physics import ANTENNAS, CARRIER, CHIRPS, RANGE_STEP, SAMPLES, SPEED_STEP, STRENGTH, Echo, amplitude, receive
from radar.processing import BUGS, Software, detect, noise_floor, spectrum, version, weights


def loss(w):
    """What a window costs: the noise bandwidth in cells."""
    return len(w) * (w ** 2).sum() / w.sum() ** 2


WINDOW = loss(weights("chebyshev", SAMPLES)) * loss(weights("chebyshev", CHIRPS))


def rng(seed=0):
    return np.random.default_rng(seed)


def test_double_distance_is_12_db_weaker():
    assert 20 * np.log10(amplitude(Echo(50)) / amplitude(Echo(100))) == pytest.approx(12.04, abs=0.01)


def test_sizes_of_the_cells():
    assert RANGE_STEP == pytest.approx(0.4997, abs=1e-4) and SPEED_STEP == pytest.approx(0.765, abs=1e-3) and CARRIER == 76.5e9


@settings(max_examples=60, deadline=None)
@given(st.floats(10, 240), st.floats(-48, 48), st.floats(-45, 45))
def test_echo_without_noise_is_found_exactly(distance, speed, angle):
    found = detect(receive([Echo(distance, speed, 10, angle)], rng(), noise=False) + 1e-4 * receive([], rng()))[0]
    assert found.range == pytest.approx(distance, abs=0.10)
    assert found.speed == pytest.approx(speed, abs=0.12)
    assert found.angle == pytest.approx(angle, abs=0.6)


def test_noise_has_mean_power_one():
    """Otherwise the threshold would be wrong."""
    power = np.abs(spectrum(receive([], rng()))) ** 2
    assert power.mean() == pytest.approx(1, abs=0.01)


def test_signal_strength_agrees_with_the_radar_equation():
    distance = 300 * RANGE_STEP
    expected = STRENGTH - 40 * np.log10(distance / 100) + 10 * np.log10(SAMPLES * CHIRPS) - 10 * np.log10(WINDOW)
    measured = [detect(receive([Echo(distance)], rng(i)))[0].snr for i in range(20)]
    assert 10 * np.log10(np.mean(10 ** (np.array(measured) / 10)) - 1) == pytest.approx(expected, abs=0.5)


def test_false_alarms_agree_with_theory():
    """With 1 false alarm in 1000 cells there are enough of them to count."""
    wanted, limit = 1e-3, gammainccinv(ANTENNAS, 1e-3) / ANTENNAS
    hits = [(p > limit * noise_floor(p)).mean() for p in ((np.abs(spectrum(receive([], rng(i)))) ** 2).mean(0) for i in range(8))]
    assert np.mean(hits) == pytest.approx(wanted, rel=0.3)


def test_detection_of_flickering_targets_agrees_with_theory():
    """Swerling 1: the strength changes from measurement to measurement. The theory gives the share that is found."""
    r, distance = rng(3), 400 * RANGE_STEP
    mean = 10 ** ((STRENGTH - 40 * np.log10(distance / 100)) / 10) * SAMPLES * CHIRPS / WINDOW
    limit = gammainccinv(ANTENNAS, Software().false_alarm)
    strength = stats.expon.ppf((np.arange(2000) + 0.5) / 2000) * mean
    theory = stats.ncx2.sf(2 * limit, 2 * ANTENNAS, 2 * ANTENNAS * strength).mean()
    found = np.mean([any(abs(t.range - distance) < 1 for t in detect(receive([Echo(distance)], r, flicker=True))) for _ in range(150)])
    assert found == pytest.approx(theory, abs=0.07)


def test_truck_does_not_raise_the_noise_estimate():
    power = (np.abs(spectrum(receive([Echo(40, rcs=30)], rng()))) ** 2).mean(0)
    place = CHIRPS // 2, int(46 / RANGE_STEP)
    assert noise_floor(power)[place] == pytest.approx(1, abs=0.1) and noise_floor(power, censor=False)[place] > 100


def test_window_keeps_leaks_below_the_noise():
    w = weights("chebyshev", SAMPLES)
    level = 20 * np.log10(np.abs(np.fft.rfft(w, 16 * SAMPLES)) / w.sum() + 1e-12)
    assert level[16 * 4:].max() < -74      # from 4 cells on


def test_versions():
    assert version("1.0") == Software() and version("deaf") is BUGS["deaf"]
    assert version("1.1+correction=0.75").correction == 0.75 and version("2+interpolate=False").interpolate is False
    with pytest.raises(AttributeError):
        version("1.0+nonsense=1")
