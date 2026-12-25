"""The software of the radar: from samples to a list of targets."""
from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np
from scipy.fft import fft2, fftshift
from scipy.ndimage import maximum_filter, uniform_filter
from scipy.signal.windows import chebwin
from scipy.special import gammainccinv

from .physics import ANTENNAS, BANDWIDTH, CARRIER, CHIRP, CHIRPS, RANGE_STEP, SAMPLES, SPEED_STEP


@dataclass(frozen=True)
class Software:
    """One version of the radar software. The settings after "name" let me plant bugs for the tests."""
    name: str = "1.0"
    false_alarm: float = 2e-8       # wanted chance of a false alarm in one cell
    window: str = "chebyshev"       # chebyshev, hann or none
    correction: float = 1.0         # part of the range-speed correction that is done, 1 is right
    interpolate: bool = True        # better than one cell
    threshold_db: float = 0.0       # mistake in the threshold
    censor: bool = True             # leave strong echoes out of the noise estimate


@dataclass
class Target:
    range: float
    speed: float
    angle: float
    snr: float    # dB


@lru_cache
def weights(name, count):
    """The window. A strong echo leaks into other cells and makes ghosts there. A truck is up to 66 dB above the noise,
    so the leak must be smaller than that. The Hann window from every textbook has 31 dB, this one has 75 dB."""
    return {"chebyshev": lambda: chebwin(count, 75), "hann": lambda: np.hanning(count + 1)[:-1], "none": lambda: np.ones(count)}[name]()


def spectrum(samples, software=Software()):
    """Range and speed as a picture for each antenna: [antenna, speed cell, range cell]. Noise has the mean power 1."""
    fast, slow = weights(software.window, SAMPLES), weights(software.window, CHIRPS)
    scale = np.sqrt((fast ** 2).sum() * (slow ** 2).sum())
    weight = (slow[:, None] * fast[None] / scale).astype(np.float32)
    return fftshift(fft2(samples * weight, axes=(1, 2)), axes=1)


def noise_floor(power, censor=True, guard=4, width=10):
    """CFAR: the mean noise around each cell, without the cell itself and its neighbours.

    censor: cells that clearly hold an echo are left out. Without this, a truck raises the noise estimate around it
    and hides a person behind it (masking)."""
    big, small = 2 * (guard + width) + 1, 2 * guard + 1
    mode = ("wrap", "nearest")   # the speed axis is a ring, the range axis has ends
    use = (power < 3 * np.median(power) if censor else np.ones(power.shape, bool)).astype(np.float64)

    def ring(values):
        return uniform_filter(values, big, mode=mode) * big ** 2 - uniform_filter(values, small, mode=mode) * small ** 2

    count = ring(use)
    return np.where(count > 50, ring(power * use) / np.maximum(count, 1), np.median(power))


def _between(left, middle, right):
    """The top of a parabola through three points, in cells from -0.5 to 0.5."""
    below = left - 2 * middle + right
    return float(np.clip(0.5 * (left - right) / below, -0.5, 0.5)) if below < 0 else 0.0


def _angle(antennas):
    beams = np.abs(np.fft.fftshift(np.fft.fft(antennas, 256))) ** 2
    top = int(beams.argmax())
    place = top + _between(*np.log(beams[[top - 1, top, (top + 1) % 256]] + 1e-12)) - 128
    return float(np.degrees(np.arcsin(np.clip(place / 128, -1, 1))))


def detect(samples, software=Software()):
    """The list of targets, the strongest first."""
    cells = spectrum(samples, software)
    power = (np.abs(cells) ** 2).mean(0)
    limit = gammainccinv(ANTENNAS, software.false_alarm) / ANTENNAS * 10 ** (software.threshold_db / 10)
    floor = noise_floor(power, software.censor)
    found = (power > limit * floor) & (power == maximum_filter(power, 3, mode=("wrap", "nearest")))
    out, level = [], np.log(power)
    for d, r in np.argwhere(found):
        between_r = between_d = 0.0
        if software.interpolate:
            between_d = _between(level[d - 1, r], level[d, r], level[(d + 1) % CHIRPS, r])
            if 0 < r < SAMPLES - 1:
                between_r = _between(level[d, r - 1], level[d, r], level[d, r + 1])
        speed = (d - CHIRPS // 2 + between_d) * SPEED_STEP
        # a moving target changes the frequency inside one chirp, and this looks like another distance
        distance = (r + between_r) * RANGE_STEP - software.correction * speed * CARRIER * CHIRP / BANDWIDTH
        out.append(Target(float(distance), float(speed), _angle(cells[:, d, r]), float(10 * np.log10(power[d, r] / floor[d, r]))))
    return sorted(out, key=lambda t: -t.snr)


# Bugs for the tests: every one must be found by a device test
BUGS = {
    "no_window": replace(Software(), name="no_window", window="none"),
    "hann_window": replace(Software(), name="hann_window", window="hann"),
    "no_correction": replace(Software(), name="no_correction", correction=0.0),
    "no_interpolation": replace(Software(), name="no_interpolation", interpolate=False),
    "deaf": replace(Software(), name="deaf", threshold_db=4.0),
    "masking": replace(Software(), name="masking", censor=False),
    "nervous": replace(Software(), name="nervous", threshold_db=-2.0),
}


def version(name):
    """A version by its name. "1.0+correction=0.8" is version 1.0 with one changed setting."""
    if name in BUGS:
        return BUGS[name]
    changes = {}
    for part in name.split("+")[1:]:
        key, value = part.split("=")
        kind = type(getattr(Software(), key))
        changes[key] = value == "True" if kind is bool else kind(value)
    return replace(Software(), name=name, **changes)
