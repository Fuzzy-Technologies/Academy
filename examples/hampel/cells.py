"""Editable examples. Keep these functions usable in CPython and Pyodide."""

import csv
from pathlib import Path

with Path(__file__).with_name("candles.csv").open(encoding="utf-8") as fixture:
    candles = [[float(v) for v in row] for row in list(csv.reader(fixture))[1:]]


# %% samples
def Wicks(candles):
    """Measure the upper wick of each OHLC candle in points."""

    return [round(high - max(opening, close), 2)
            for opening, high, low, close in candles]


x = Wicks(candles)
print(len(x), "OHLC")
print("#67", x[66])

# %% filter
def LocalStats(values, window):
    """Shift the full window inward at the edges of the series."""

    from statistics import median

    if window < 3 or window > len(values) or window % 2 == 0:
        raise ValueError("Choose an odd window from 3 to the sample size.")

    centers, scales = [], []

    for i in range(len(values)):
        left = min(max(0, i - window // 2), len(values) - window)
        sample = values[left:left + window]
        center = median(sample)
        mad = median(abs(v - center) for v in sample)
        centers.append(center)
        scales.append(1.4826 * mad)

    return centers, scales


def Flags(values, stats, k):
    """Return one decision per observation, using strict inequality."""

    if k <= 0:
        raise ValueError("Choose a positive threshold.")

    centers, scales = stats
    return [abs(v - m) > k * s for v, m, s in zip(values, centers, scales)]


print(Flags([1, 1, 9, 1, 1], LocalStats([1, 1, 9, 1, 1], 5), 3))

# %% compare
window, k = 5, 3
position = 67
stats = LocalStats(x, window)
i = position - 1
upper = stats[0][i] + k * stats[1][i]
flags = Flags(x, stats, k)
print(f"w = {window}, k = {k}, N = {sum(flags)}")
print(f"#{position}   x = {x[i]:.2f}   U = {upper:.3f}   flag = {flags[i]}")

# %% grid
windows = list(range(5, 76, 2))
thresholds = [1 + i / 4 for i in range(17)]
profiles = [LocalStats(x, w) for w in windows]
counts = [[sum(Flags(x, profile, t)) for profile in profiles]
          for t in thresholds]

for w in (5, 45, 75):
    print(w, "→", counts[thresholds.index(3)][windows.index(w)])

result = dict(x=x, stats=profiles, z=counts)

# %% hypothesis
prediction = None
rises = any(a < b for row, following in zip(counts, counts[1:])
            for a, b in zip(row, following))
print("N(w=5) =", [row[0] for row in counts])
result = dict(prediction=prediction, rises=rises)

# %% wave
def Wave(x_coord, y_coord):
    """Evaluate the continuous extension of the normalized radial sinc."""

    from math import hypot, pi, sin

    u = pi * hypot(x_coord, y_coord)
    return sin(u) / u if u else 1.0


def Section(c):
    """Return a horizontal sequence of 201 ordinates."""

    return [round(Wave(i / 25, c), 8) for i in range(-100, 101)]


print("z(0, 0) =", Wave(0, 0))
print("z(0, 1) ≈", round(Wave(0, 1), 8))
result = dict(lines=[Section(j / 10) for j in range(-40, 41)])
