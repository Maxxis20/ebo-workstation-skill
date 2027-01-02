#!/usr/bin/env python3
"""stair_events.py - what one wrong cycle does to the pressure loop of a stair, in every state of it, beside a plain PI law, offline.

    python3 stair_events.py [older Stair.aut]      tables on the screen (kept in results/offline/stair-events.txt)

Stair.aut with StairSim.aut in ../heatpump/autsim.py, an offline interpreter: NOT EBO. One cycle (or 3) is wrong: Run is lost, or the pressure reads
300, 0, 100, 1000 or -50 Pa, out of range, or no number. States: settled; 3 s and 10 s after the start; the cycle of the start; with the door open; the last cycle
before the door opens; 2 s after it closed. Each against the same run without it. The plain law: u = G*e + I, begins at Start, keeps I while the
door is open, without Run and without a pressure in range, with the same door step and the same cut above 60 Pa.
"off" = largest difference of the speed from the cycle after the wrong one(s) on, and seconds over 1 %. A case fails when it is more than 2 % further off than the plain law,
or lost: a speed that is no number any more. Second table: the events themselves, program beside plain law, nothing wrong.
"""
import math, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "heatpump"))
from autsim import Code, Instance                             # noqa: E402
CLK = dict.fromkeys(("HOUR", "MINUTE", "SECOND", "WDAY", "DATE", "MONTH"), 1.0); CLK["TCYC"] = 1.0
NAN = float("nan")
S = Code(os.path.join(HERE, "StairSim.aut")); G, TI, SP, START, STEP, MX, OG = 0.5, 5, 45, 50, 40, 60, 2
# door: (from, to) s after the start; at: second of the wrong cycle
STATES = {"cycle of the start": ((), 0), "3 s after the start": ((), 3), "10 s after the start": ((), 10), "settled": ((), 300), "door open": ((300, 400), 340),
          "last before the door opens": ((300, 400), 299), "2 s after the door closed": ((300, 400), 403), "started with the door open": ((-1, 60), 20)}
WRONG = [("no Run", "Run", 0)] + [(f"{v} Pa", "DP", v) for v in (0, 100, 300, 1000, -50, 2000, NAN)]


def run(C, state, wrong=None, n=0, after=600):
    (door, at) = STATES[state]; c = Instance(C or REF, "ctl"); s = Instance(S, "sim"); out = []; I = None; good = 0.0; last = START
    pc, ps = ({x.name[i].split("/")[-1]: i for i in x.inputs} for x in (c.code, S))
    for k in range(-60, at + n + after):
        on = k >= 0
        s.set("Test/Door_Open", 1 if door and door[0] <= k < door[1] else 0)
        x = {"Run": 1.0 if on else 0.0, "DP": s.get("Model/DP"), "Door": s.get("Model/Door")}
        if wrong and at <= k < at + n:
            x[wrong[1]] = float(wrong[2])
        if C:
            for a, v in x.items():
                c.ext[pc[a]] = v
            C.step(c.v, c.st, c.ext, CLK); u = c.get("Ctrl/Speed")
        else:
            good = x["DP"] if -100 <= x["DP"] <= 1000 else good
            e = SP - good
            if not on:
                I, u = None, 0.0
            else:
                if I is None:
                    I = START - G * (SP - s.get("Model/DP"))
                ok = good == x["DP"]
                if x["Run"] and not x["Door"] and ok and not (G * e + I >= 100 and e > 0) and not (G * e + I <= 0 and e < 0):
                    I += G * e / TI
                p = last if x["Door"] else min(max(G * e + I, 0), 100)
                last = p
                u = min(max(p + (STEP if x["Door"] else 0) - (OG * (good - MX) if good > MX else 0), 0), 100) if x["Run"] else 0.0
        s.ext[ps["Speed"]] = u; s.ext[ps["Fan_Fb"]] = x["Run"]
        S.step(s.v, s.st, s.ext, CLK)
        if k >= 0:
            out.append((u, s.get("Model/DP")))
    return out, at


def off(C, state, wrong, n):
    (a, at), (b, _) = run(C, state, wrong, n), run(C, state, None, n)
    d = [x[0] - y[0] for x, y in zip(a, b)][at + n:]; p = [x[1] - y[1] for x, y in zip(a, b)][at:]
    if any(map(math.isnan, d)):
        return None
    return max(d, key=abs), sum(abs(x) > 1 for x in d), max(p, key=abs)


REF = Code(os.path.join(HERE, "Stair.aut"))
if __name__ == "__main__":
    P = [("this program", REF)] + [("older one", Code(f)) for f in sys.argv[1:2]]
    bad, total, worst = [0] * len(P), 0, [(0, "")] * len(P)
    print("Stair pressure loop, one wrong cycle (and three). Offline interpreter with the plant model, not EBO.")
    print("speed off by, s over 1 %, pressure off by; each against the same run without the wrong cycle\n")
    print(f"{'state':28s}{'wrong':>9s} cycles" + "".join(f"{n:>34s}" for n, _c in P) + f"{'plain law':>34s}   verdict")
    f = lambda r: f"{'lost for good':>34s}" if r is None else f"{r[0]:+12.1f} % {r[1]:4d} s {r[2]:+8.1f} Pa"
    for st in STATES:
        for w in WRONG:
            for n in (1, 3):
                q = off(None, st, w, n); rs = [off(c, st, w, n) for _n, c in P]; v = []; total += 1
                for i, r in enumerate(rs):
                    ok = r is not None and abs(r[0]) <= abs(q[0]) + 2
                    bad[i] += not ok; v.append("pass" if ok else "FAIL")
                    if r and abs(r[0]) - abs(q[0]) > worst[i][0]:
                        worst[i] = (abs(r[0]) - abs(q[0]), f"{st}, {w[0]} for {n}: {r[0]:+.1f} %, {r[2]:+.1f} Pa; plain law {q[0]:+.1f} %")
                print(f"{st:28s}{w[0]:>9s} {n:6d}" + "".join(f"{f(r):>34s}" for r in rs) + f"{f(q):>34s}   {' / '.join(v)}")
    for (n, _c), b, w in zip(P, bad, worst):
        print(f"\n{n}: {b} of {total} cases fail; furthest past the plain law: {w[0]:.1f} % ({w[1]})")
    print("\nNothing wrong: highest pressure, seconds until the pressure stays within 2 Pa of 45, and the largest difference of the speed to the plain law")
    for what, st, t0 in (("start, door shut", "settled", 0), ("door closes after 100 s", "2 s after the door closed", 400), ("started with the door open 60 s, closes", "started with the door open", 60)):
        q = run(None, st)[0][t0:]
        for n, c in P + [("plain law", None)]:
            r = run(c, st)[0][t0:]
            t = max((k for k, x in enumerate(r) if abs(x[1] - 45) > 2), default=-1) + 1
            print(f"{what:40s}{n:14s} highest {max(x[1] for x in r):5.1f} Pa   lowest {min(x[1] for x in r):5.1f} Pa   within 2 Pa after {t:3d} s   speed off {max((x[0] - y[0] for x, y in zip(r, q)), key=abs):+6.1f} %")
    sys.exit(bad[0] > 0)
