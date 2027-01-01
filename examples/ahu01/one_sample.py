#!/usr/bin/env python3
"""one_sample.py [older AHU01.aut] - how far and how long does ONE wrong temperature reading inside the sensor range (1 s) move the supply air of AHU01? Offline.

The program with its plant model in ../heatpump/autsim.py, an offline interpreter: NOT EBO. The unit runs for 3 h first, 0 degC outside; then one reading
is replaced for one cycle and the run goes on for 2 h, compared with the same run without the wrong reading. Shown, not judged. The table is in results/one-sample.txt.
"""
import os, sys
from protect_check import HERE, Unit

files = [("this program", os.path.join(HERE, "AHU01.aut"))] + [("older one", f) for f in sys.argv[1:2]]
print("AHU01, one wrong reading of 1 s. Offline interpreter with the plant model, not EBO.")
print("supply air: lowest .. highest difference to the run without the wrong reading, and the time after which it stays within 0.5 K; heating valve the same with 2 %\n")
for name, f in files:
    u = Unit(f)
    for _ in range(3 * 3600):
        u.cycle()
    kept = u.save()

    def run(wrong):
        u.load(kept)
        rows = []
        for k in range(7200):
            u.cycle(wrong if k == 0 else {})
            rows.append((u.s.get("PLANT/TE2"), u.get("Outputs/TV1_Ctrl")))
        return rows
    ref = run({})
    print(f"{name}: undisturbed supply air {min(r[0] for r in ref):.2f} .. {max(r[0] for r in ref):.2f} degC, heating valve {min(r[1] for r in ref):.1f} .. {max(r[1] for r in ref):.1f} %")
    for pin, v in (("TE2", 5), ("TE2", 60), ("TE2", 25), ("TE2", 15), ("TE1", 5), ("TE7", 60)):
        rows = run({pin: v}); o = []
        for i, lim in ((0, 0.5), (1, 2.0)):
            d = [a[i] - b[i] for a, b in zip(rows, ref)]
            last = max((k for k, x in enumerate(d) if abs(x) > lim), default=-1) + 1
            o.append(f"{min(d):+6.1f} .. {max(d):+6.1f}  {'never outside' if last == 0 else 'not within 120 min' if last >= 7200 else f'{last / 60:.0f} min'}")
        print(f"  {pin} = {v:<4} supply air K {o[0]:36s} valve % {o[1]}")
