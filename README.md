# Radar test pipeline

Tests the software of a long range car radar every night. A signal generator plays echoes, the radar measures them, and a pipeline compares every value with the requirements and with the nights before. So it also finds small mistakes that no single test sees.

I build this project step by step with the help of AI tools.

![Distance error over 14 nights: it doubles in night 6, but stays below the limit until night 12](docs/slow_change.svg)

*Night 6: a small mistake comes into the radar software. All tests stay green, because the error is still below the limit. The pipeline reports the change in night 7, five nights before the first red test.*

## Why

I tested long range radar in my work, with signal generators, regression tests and nightly builds. This project shows the method with a virtual radar, public standards and my own code. It contains nothing from a customer or employer.

## How it works

```mermaid
flowchart LR
  Y[jobs.yaml] --> P[Pipeline]
  J[Jenkins or GitHub Actions, every night] --> P
  P --> T[pytest]
  T -- SCPI with PyVISA --> G[Signal generator]
  G -- echoes and noise --> R[Radar software]
  R -- list of targets --> T
  T -- JUnit XML --> P
  P --> H[History of all nights] --> S[Search for changes]
  S --> E[HTML report]
```

| Part | What it does | Tools |
|---|---|---|
| Radar | FMCW signal at 76.5 GHz, range and speed with a 2D FFT, CFAR detection, angle with 8 antennas | NumPy, SciPy |
| Bench | Signal generator with SCPI commands and error queue, radar on a second port | TCP, PyVISA |
| Tests | 42 tests for software and pipeline, 9 tests on the bench, 7 planted bugs | pytest, Hypothesis |
| Pipeline | Jobs in YAML, order, time limits, repeats, one bench for one job at a time | Python, pydantic |
| History | Every measured value of every night, search for changes | SQLite, statistics |
| Nightly run | The Jenkinsfile is written from jobs.yaml | Jenkins, GitHub Actions |

## Requirements and results

| | Requirement | Measured, with different noise |
|---|---|---|
| RNG-001 | Distance error at most 0.10 m | 0.033 to 0.034 m |
| RNG-002 | Two cars 2 m apart are seen as two | 100 % |
| SPD-001 | Speed error at most 0.10 m/s | 0.048 to 0.052 m/s |
| ANG-001 | Angle error at most 0.5 degrees | 0.11 to 0.14 degrees |
| DET-001 | A car in 200 m is found in 85 % | 91.5 to 95.5 % |
| DET-002 | A person in 80 m is found in 80 % | 88.5 to 92.5 % |
| DET-003 | A person 6 m behind a truck is found in 90 % | 100 % |
| FAL-001 | At most 2 false targets in 100 measurements | 0 to 1.0 |
| FAL-002 | At most 2 ghosts in 100 measurements next to a truck | 0 |

The virtual radar is also compared with theory: signal strength (radar equation), false alarms, and the share of flickering targets that is found (Swerling 1).

## Do the tests find bugs?

| Planted bug | Found by |
|---|---|
| Speed changes the distance and is not corrected | distance |
| Only whole cells, no values between them | distance, speed |
| No window function | speed, ghosts |
| Usual Hann window | ghosts |
| Threshold too high | car, person |
| Threshold too low | empty road, ghosts |
| Strong echo raises the noise estimate | person behind a truck |

`python -m pytest tests/bugs` shows this in a few minutes.

## How changes are found

For each value, the pipeline looks for the best place to cut the nights into two levels. It compares the step with the normal noise, and with the steps that pure luck makes in 20,000 random series. A message also needs a step of at least 10 percent of the limit. In a simulation, 1 of 100 values without any change gave a false message within 60 nights.

A night has one of three results: **green**, **red**, or **unstable**. Unstable means that a test was red and then green, or that a value got worse in the last 7 nights. Green after red is never reported as good.

## What went wrong on the way

1. **The person behind the truck was invisible.** The strong echo of the truck raised the noise estimate around it. Now cells with strong echoes are left out.
2. **A test was green for the wrong reason.** Without the window function, a ghost of the truck stood where the person should be. So I wrote a test for ghosts.
3. **The new test then found ghosts in the good version too.** The usual Hann window was too weak for a truck. Now a stronger window is used.
4. **The first change search found nothing.** It shuffled the nights, and with so few nights this can never be sure enough. The new one compares with the noise.
5. **Some limits were too near.** About 1 night in 50 would have been red by luck. I made the threshold of the radar stricter and did not change the limit.

## Start on Windows

Python 3.12 or newer.

```
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m pytest
python -m pipeline check
python -m pipeline run
```

The report is `reports\report.html`. More:

```
python -m pipeline run --software masking
python -m pipeline demo
```

`masking` is one of the planted bugs, others are `deaf`, `nervous`, `hann_window`, `no_window`, `no_correction` and `no_interpolation`. `demo` plays the 14 nights from the picture.

## With real devices

Set `RADAR_BENCH=host:port:port` and the tests use another bench. The commands in `lab/control.py` belong to my virtual generator. A real instrument has other SCPI commands, so this file must be changed.

## Limits

- The radar and the generator are software. Real antennas, cables and temperature have faults that are not included.
- Targets are single points. Real cars have many echoes, and there is no clutter from the road.
- The Jenkinsfile was not tested on a real Jenkins server yet.

## Author

Md Arifur Rahman, Erlangen, Germany. [github.com/engrarifse](https://github.com/engrarifse)
