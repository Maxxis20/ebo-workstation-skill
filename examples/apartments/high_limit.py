#!/usr/bin/env python3
"""high_limit.py - what one wrong supply temperature does to the heating valve of Sub.aut, offline.

    python3 high_limit.py        table on the screen (kept in results/offline/high-limit.txt)

Runs Substation/Sub in ../heatpump/autsim.py, an offline interpreter: NOT EBO, and nothing here ran on a server. The
heating loop is brought to about 40 % and held at its set value; then the supply sensor TS reads one wrong value for 1,
2 or 10 cycles of 1 s, and the set value again. The supply temperature does not answer the valve here.
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "heatpump"))
from autsim import Code, Instance                             # noqa: E402

INPUTS = dict(OT=-5, TS=45, TR=35, TRP=30, TDHW=58, Hour=12, WDay=2, Day_Num=1, Month_Num=1, Hour_Num=1, Warp=1,
              **{f"R_{n}": 57 for n in ("AN", "AS", "BN", "BS", "CN", "CS")})
CLK = dict.fromkeys(("HOUR", "MINUTE", "SECOND", "WDAY", "DATE", "MONTH"), 1.0); CLK["TCYC"] = 1.0


def case(code, wrong, calls, after=1800):
    """-> valve before, valve `after` s later, seconds more than 1 % off, high limit latched"""
    sub = Instance(code, "Sub")
    pin = {code.name[i].split("/")[-1]: i for i in code.inputs}
    for n, v in INPUTS.items():
        sub.ext[pin[n]] = float(v)

    def cycle(ts):
        sub.ext[pin["TS"]] = float(ts)
        code.step(sub.v, sub.st, sub.ext, CLK)
        return sub.get("TV1/TV1_Cmd")
    sp = lambda: sub.get("TV1/TS_SP")
    for _ in range(30000):                                    # the outdoor filter (2 h) first: the set value stands
        cycle(sp())
    while cycle(sp() - 5) < 50:                               # 5 K off is 10 % of P part
        pass
    for _ in range(5):
        before = cycle(sp())
    far = 0
    for n in range(calls + after):
        now = cycle(wrong if n < calls else sp()); far += abs(now - before) > 1
    return before, now, far, sub.get("TV1/HL_Trip")


if __name__ == "__main__":
    code = Code(os.path.join(HERE, "Sub.aut"))
    print("Heating valve TV1 after a wrong supply temperature, supply held at the set value. Offline interpreter, not EBO.")
    print("TS reads  cycles  before %  1800 s later %  > 1 % off for s  high limit latched")
    for wrong in (-50, 90, 150):
        for calls in (1, 2, 10):
            b, now, far, hl = case(code, wrong, calls)
            print(f"{wrong:8d}  {calls:6d}  {b:8.1f}  {now:14.1f}  {far:15d}  {'yes' if hl else 'no'}")
