#!/usr/bin/env python3
"""swing_check.py - does the supply air of AHU01 swing when little heat is asked for, and with values passed between program and plant model less often? Offline.

    python3 swing_check.py [older AHU01.aut]      table on the screen (kept in results/swing-offline.txt); some minutes

The program with its plant model in ../heatpump/autsim.py, an offline interpreter: NOT EBO. Set value curve 17.5 / 12 degC, heating coil in control, six hours
after one hour of normal running; shown are the third and the sixth hour. "every 1 s" is what the server does. "every 10 s" is ARTIFICIAL, a delay put in to see how
much margin the loop has: the values go from the plant model to the program in one cycle of ten, back in the same one (phase 0) or 5 s later (phase 5).
"one swing" = time from one upward crossing of the mean to the next, only where the supply air moves by more than 0.5 K. Shown, not judged.
"""
import os, sys
from multiprocessing import Pool
from protect_check import HERE, Unit

FILES = [("this program", os.path.join(HERE, "AHU01.aut"))] + [("older one", f) for f in sys.argv[1:2]]
# outdoor degC, values passed every s, phase s, gain, integral time s
CASES = [(-5, 1, 0, 1.5, 45), (-5, 10, 0, 1.5, 45), (-5, 10, 5, 1.5, 45), (0, 10, 5, 1.5, 45)] + \
        [(ot, 10, 5, g, ti) for g, ti in ((1.0, 200), (0.7, 120)) for ot in (-5, 0, 5)]


def one(job):
    path, (ot, n, phase, gain, ti) = job
    u = Unit(path); there, back = u.a.links, u.s.links
    u.s.set("TEST/OT_Manual", ot)
    for k, v in (("SP_Y1", 17.5), ("SP_Y2", 12), ("HC_Gain", gain), ("HC_Ti", ti)):
        u.a.set("ST/" + k, v)
    r, o = [], []
    for k in range(6 * 3600):
        u.a.links = there if k % n == 0 else []; u.s.links = back if k % n == phase else []
        u.b.step(); r.append((u.s.get("PLANT/TE2"), u.get("Outputs/TV1_Ctrl")))
    for h in (3, 6):
        air, valve = zip(*r[(h - 1) * 3600:h * 3600]); mean = sum(air) / len(air)
        up = [i for i in range(1, len(air)) if air[i - 1] < mean <= air[i]]
        swing = f"{(up[-1] - up[0]) / (len(up) - 1) / 60:4.1f} min" if len(up) > 1 and max(air) - min(air) > 0.5 else "    none"
        o.append(f"{min(air):6.2f} .. {max(air):5.2f}   {min(valve):5.1f} .. {max(valve):4.1f}   {swing}")
    return f"{ot:+5d}   {n:4d} s {phase:4d}   {gain:4.1f} {ti:4d} s   " + "     ".join(o)


if __name__ == "__main__":
    with Pool() as pool:
        rows = pool.map(one, [(f, c) for _, f in FILES for c in CASES], chunksize=1)
    print("AHU01, heating coil with little heat asked for. Offline interpreter with the plant model, not EBO. Set value curve 17.5 / 12 degC.")
    for i, (name, _) in enumerate(FILES):
        print(f"\n{name}\n{'':36s}{'hour 3':46s}hour 6")
        print("outdoor  every phase  gain     Ti   supply air degC      valve %   one swing     supply air degC      valve %   one swing")
        print("\n".join(rows[i * len(CASES):(i + 1) * len(CASES)]))
