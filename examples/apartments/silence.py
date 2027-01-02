#!/usr/bin/env python3
"""silence.py - the room sensor of an apartment is silent for a while and comes back: when is it used again? And is a stuck sensor still found? Offline.

    python3 silence.py [older Apt.aut]      tables on the screen (kept in results/offline/silence.txt)

Apt.aut in ../heatpump/autsim.py, an offline interpreter: NOT EBO. Reports every 10 min (`Seq` counts), cycles of 10 s (Warp 10). Three days of a room
whose temperature and moisture move slowly, then silence; then reports again. Judged: the sensor is valid within 20 s of the first report. That first value
is the one from before the silence, or 0.02 K from it, or has moved by 1 K: a sensor is not stuck because nobody heard it.
Second table, guard: a sensor that sends one value for good must be found, also if it drops out now and then. Flat_Time is 6 h; a silence counts for its first 45 min.
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "heatpump"))
from autsim import Code, Instance                             # noqa: E402
CLK = dict.fromkeys(("HOUR", "MINUTE", "SECOND", "WDAY", "DATE", "MONTH"), 1.0); CLK["TCYC"] = 1.0
H, DT = 3600, 10


def run(C, hours, silent, value):
    """silent(t) -> no report; value(t) -> (T, RH) the sensor measures. Yields (t, state dict) per cycle of 10 s"""
    x = Instance(C, "Apt"); pin = {C.name[i].split("/")[-1]: i for i in C.inputs}; seq, sent = 1, value(0)
    for t in range(0, int(hours * H), DT):
        if t % 600 == 0 and not silent(t):
            seq += 1; sent = value(t)
        for k, v in dict(T=sent[0], RH=sent[1], Seq=seq, Batt=90, Heat_On=1, AH_Out=4, Hour=t / H % 24, Hour_Num=1 + t // H, Day_Num=1 + t // (24 * H),
                         Month_Num=1, Warp=DT).items():
            x.ext[pin[k]] = float(v)
        C.step(x.v, x.st, x.ext, CLK)
        yield t, {k: x.get("Sensor/" + k) for k in ("T_Valid", "RH_Valid", "Sensor_Fault", "Stale", "T_Flat", "RH_Flat")}


def back(C, hours, jump):
    """minutes from the first report after the silence until T and RH are valid (None: not within 8 h of steady reports of that value)"""
    a, b = 72 * H, int((72 + hours) * H)

    def value(t):
        u = min(t, a - 600)                                   # the last value before the silence
        d = (0, 0) if t < b else (jump, jump * 4)
        m = (u // 1800) % 3 + (max(t - b, 0) // 1800) % 3      # the value moves again half an hour after the first report
        return 21 + 0.1 * m + d[0], 40 + 0.5 * m + d[1]
    out = {"T_Valid": None, "RH_Valid": None}; fault = False
    for t, s in run(C, 72 + hours + 5, lambda t: a <= t < b, value):
        if t >= b:
            for k in out:
                out[k] = (t - b) / 60 if out[k] is None and s[k] else out[k]
            fault = fault or bool(s["Sensor_Fault"])
    return out["T_Valid"], out["RH_Valid"], fault


def stuck(C, on, off):
    """hours of reports until a sensor that sends one value is called stuck; silent for `off` h after every `on` h"""
    reports = 0
    for t, s in run(C, 120, lambda t: off and t % int((on + off) * H) >= on * H, lambda t: (21.0, 40.0)):
        if not (off and t % int((on + off) * H) >= on * H):
            reports += DT
        if s["T_Flat"] and s["RH_Flat"]:
            return t / H, reports / H
    return None


if __name__ == "__main__":
    P = [("this program", Code(os.path.join(HERE, "Apt.aut")))] + [("older one", Code(f)) for f in sys.argv[1:2]]
    bad = [0] * len(P); n = 0
    print("A room sensor after a silence. Offline interpreter, not EBO. Minutes from the first report until the value is valid (T / RH); none = not within 5 h\n")
    print("silent for   first value   " + "".join(f"{x:>34s}" for x, _c in P) + "   verdict")
    f = lambda x: "none" if x is None else f"{x:.1f}"
    for hours in (0.5, 1, 5.5, 6.5, 12, 60):
        for jump in (0, 0.02, -0.02, 1, -1):
            r = [back(c, hours, jump) for _n, c in P]; v = []; n += 1
            for i, x in enumerate(r):
                ok = x[0] is not None and x[1] is not None and max(x[:2]) <= 0.34 and not x[2]
                bad[i] += not ok; v.append("pass" if ok else "FAIL")
            print(f"{hours:6.1f} h     {jump:+5.2f} K       " + "".join(f"{f(x[0]) + ' / ' + f(x[1]) + (', fault shown' if x[2] else ''):>34s}" for x in r) + "   " + " / ".join(v))
    for (name, _c), b in zip(P, bad):
        print(f"{name}: {b} of {n} fail")
    print("\nA sensor that sends one value for good: stuck after (hours of plant time / of these with reports), Flat_Time 6 h")
    for on, off in ((1, 0), (5, 0.5), (4, 2), (2, 8)):
        r = [stuck(c, on, off) for _n, c in P]
        print(f"{'without a break' if not off else f'silent {off} h after every {on} h':32s}" + "".join(f"{x:>14s}: " + ("never in 120 h" if y is None else f"{y[0]:5.1f} / {y[1]:4.1f} h") for (x, _c), y in zip(P, r)))
        bad[0] += r[0] is None
    sys.exit(bad[0] > 0)
