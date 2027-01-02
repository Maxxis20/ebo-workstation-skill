#!/usr/bin/env python3
"""sensor_back_offline.py - the way back after the 10 min sensor losses of events.py: the server's rows beside the offline interpreter.

    python3 sensor_back_offline.py <out dir of make_twin.py>        table on the screen (kept in ../results/sensor-back-offline.txt), some seconds

The version O of the folder is run, the older one: the server's rows in ../results/sensor-back-server.txt are of the version of 2026-12-30.
"delay": the hold block (SHR) shows a new sample one cycle later, as on a server, the default of ../../heatpump/autsim.py. "none": in the same cycle.
"""
import os, re, sys
from multiprocessing import Pool
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "heatpump")]
import autsim, judge                                               # noqa: E402,E401

W = 7200
SIGNAL = {"Hot water": (W + 9000, "TV2", "TDHW"), "Supply": (W + 6600, "TV1", "TS"), "Extract fan": (W + 6600, "Fan", "Pa")}   # sensor back at, output, plant


def rows(delay):
    autsim.SHR_DELAY = delay
    return {int(r["t"]): r for r in judge.offline(sys.argv[1], phase=4)}


if __name__ == "__main__":
    with Pool(2) as pool:
        on, off = pool.map(rows, (True, False))
    print("The way back after a sensor loss of 10 min: the server rows of sensor-back-server.txt beside the offline interpreter, NOT EBO,")
    print("with the same programs, plant models and times. Columns: output % and what the loop controls (degC, Pa).\n")
    sec, far = None, {}
    for l in open(os.path.join(HERE, "..", "results", "sensor-back-server.txt"), encoding="utf-8"):
        m = re.match(r"(Hot water|Supply|Extract fan) \(", l)
        if m:
            sec = SIGNAL[m[1]]; name = m[1]
            print(l.rstrip() + "\n       s            server             delay              none"); continue
        m = re.match(r"\s+(before|-?\d+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s*$", l)
        if not (sec and m):
            continue
        k = sec[0] + (-606 if m[1] == "before" else int(m[1])); srv = float(m[2]), float(m[3])
        a, b = ([r[k]["O" + n] for n in sec[1:]] for r in (on, off))
        print(f"{m[1]:>8s}" + "".join(f"  {x:7.1f} {y:8.1f}" for x, y in (srv, a, b)))
        for w, r in (("delay", a), ("none", b)):
            old = far.get((name, w), (0, 0)); far[name, w] = tuple(max(o, abs(x - y)) for o, x, y in zip(old, r, srv))
    print("\nFurthest from the server, output % and what the loop controls:")
    for (n, w), v in far.items():
        print(f"  {n:12s} {w:6s} {v[0]:6.1f} {v[1]:6.1f}")
