#!/usr/bin/env python3
"""stair_one_cycle.py - the stair fan after ONE wrong cycle, second by second, offline.

    python3 stair_one_cycle.py [Stair.aut]      table on the screen (kept in results/offline/stair-one-cycle.txt)

Stair.aut with StairSim.aut in autsim.py, an offline interpreter: NOT EBO. The door is shut and the pressure has stood at its set value for
5 min; then one cycle of 1 s is wrong: the fan command (Run) is away, or the pressure reads 300 Pa. Beside it an undisturbed twin.
Second 0 is the wrong cycle itself, second 1 the first right one after it. "Largest" and "more than 1 %" count from second 1 on.
"""
import hashlib, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from autsim import Code, Instance                             # noqa: E402
CLK = dict.fromkeys(("HOUR", "MINUTE", "SECOND", "WDAY", "DATE", "MONTH"), 1.0); CLK["TCYC"] = 1.0
SHOW = (0, 1, 2, 3, 4, 5, 10, 20, 30, 35)


def run(C, S, wrong):
    """-> [(speed, pressure)] from the wrong cycle on"""
    pc, ps = ({x.name[i].split("/")[-1]: i for i in x.inputs} for x in (C, S)); c, s, out = Instance(C, "ctl"), Instance(S, "sim"), []
    for k in range(-360, 300):
        x = {"Run": float(k >= -300), "DP": s.get("Model/DP"), "Door": s.get("Model/Door")}
        if k == 0 and wrong:
            x[wrong[0]] = wrong[1]
        for name, v in x.items():
            c.ext[pc[name]] = v
        C.step(c.v, c.st, c.ext, CLK); u = c.get("Ctrl/Speed")
        s.ext[ps["Speed"]], s.ext[ps["Fan_Fb"]] = u, x["Run"]
        S.step(s.v, s.st, s.ext, CLK)
        if k >= 0:
            out.append((u, s.get("Model/DP")))
    return out


if __name__ == "__main__":
    f = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "Stair.aut")
    print("Stair.aut sha256", hashlib.sha256(open(f, "rb").read()).hexdigest())
    C, S = Code(f), Code(os.path.join(HERE, "StairSim.aut")); b = run(C, S, None)
    print(f"The stair fan after one wrong cycle of 1 s, beside an undisturbed twin at {b[0][0]:.1f} % and {b[0][1]:.1f} Pa. Offline interpreter, not EBO.\n")
    print("fan off by %, second " + "".join(f"{k:7d}" for k in SHOW) + "   largest   more than 1 %   pressure off, lowest .. highest")
    for head, w in (("no fan command", ("Run", 0.0)), ("reading of 300 Pa", ("DP", 300.0))):
        a = run(C, S, w); d, p = [x[0] - y[0] for x, y in zip(a, b)], [x[1] - y[1] for x, y in zip(a, b)]
        print(f"{head:21s}" + "".join(f"{d[k]:+7.1f}" for k in SHOW) + f"{max(d[1:], key=abs):+10.1f}{sum(abs(x) > 1 for x in d[1:]):14d} s{min(p):+16.1f} .. {max(p):+.1f} Pa")
