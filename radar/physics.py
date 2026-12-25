"""What reaches the receiver of the radar: echoes and noise.

An FMCW radar at 76.5 GHz sends 128 short chirps. The frequency of each chirp rises by 300 MHz. All values are my own
choice, but typical for textbooks. Positive speed means that the target drives away.
"""
from dataclasses import dataclass

import numpy as np

C = 299_792_458.0
CARRIER, BANDWIDTH, CHIRP = 76.5e9, 300e6, 20e-6   # Hz, Hz, s
SAMPLES, CHIRPS, ANTENNAS = 512, 128, 8
WAVE = C / CARRIER
RANGE_STEP = C / (2 * BANDWIDTH)                    # 0.50 m
RANGE_MAX = RANGE_STEP * SAMPLES                    # 256 m
SPEED_STEP = WAVE / (2 * CHIRPS * CHIRP)            # 0.77 m/s
SPEED_MAX = WAVE / (4 * CHIRP)                      # 49 m/s, 176 km/h
STRENGTH = -14.0   # dB, one sample of a car (10 dBsm) in 100 m compared with the noise


@dataclass
class Echo:
    range: float          # m
    speed: float = 0.0    # m/s
    rcs: float = 10.0     # dBsm: car about 10, person about -8
    angle: float = 0.0    # degrees


def amplitude(echo):
    """Radar equation: the echo gets weaker with the 4th power of the distance."""
    return 10 ** ((STRENGTH + echo.rcs - 10 - 40 * np.log10(echo.range / 100)) / 20)


def receive(echoes, random, flicker=False, noise=True):
    """The samples of one measurement, [antenna, chirp, sample]. flicker: real targets change their strength
    from measurement to measurement (Swerling 1), a signal generator does not."""
    out = np.zeros((ANTENNAS, CHIRPS, SAMPLES), np.complex64)
    fast, slow = np.arange(SAMPLES) * CHIRP / SAMPLES, np.arange(CHIRPS)[:, None] * CHIRP
    for e in echoes:
        delay = 2 * (e.range + e.speed * (slow + fast)) / C
        phase = 2 * np.pi * (CARRIER * (delay - 2 * e.range / C) + BANDWIDTH / CHIRP * delay * fast)
        antennas = np.exp(1j * np.pi * np.arange(ANTENNAS) * np.sin(np.radians(e.angle)))
        size = amplitude(e) * np.exp(2j * np.pi * random.random())
        if flicker:
            size *= np.sqrt(random.exponential())
        out += (size * antennas[:, None, None] * np.exp(1j * phase)[None]).astype(np.complex64)
    if noise:
        out += (random.standard_normal((*out.shape, 2), np.float32) * np.float32(np.sqrt(0.5))).view(np.complex64)[..., 0]
    return out
