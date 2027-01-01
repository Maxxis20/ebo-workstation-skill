#!/usr/bin/env python3
"""high_limit.py - what one wrong supply temperature does to the heating valve of Sub.aut, offline.

    python3 high_limit.py [folder with an older Sub.aut]      tables on the screen (kept in results/offline/high-limit.txt); older one beside it

Runs Substation/Sub in ../heatpump/autsim.py, an offline interpreter: NOT EBO, and nothing here ran on a server. The
heating loop is brought to about 40 % and held at its set value; then the supply sensor TS reads one wrong value for 1,
2 or 10 cycles of 1 s, and the set value again. The supply temperature does not answer the valve here.
Table 2: wrong and good readings in turn. Table 3: a supply temperature that rises slowly through the limit, with a reading that dithers around it.
"""
import copy, os, random, statistics, sys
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


def settled(code):
    """-> a function (list of readings) -> cycle in which the high limit trips, or None; every call starts from the same settled loop"""
    sub, pin = Instance(code, "Sub"), {code.name[i].split("/")[-1]: i for i in code.inputs}
    for n, v in INPUTS.items():
        sub.ext[pin[n]] = float(v)
    for _ in range(30000):
        sub.ext[pin["TS"]] = sub.get("TV1/TS_SP") if _ else 45.0
        code.step(sub.v, sub.st, sub.ext, CLK)
    st, v = copy.deepcopy(sub.st), list(sub.v)

    def trip(readings):
        sub.st, sub.v = copy.deepcopy(st), list(v)
        for n, x in enumerate(readings, 1):
            sub.ext[pin["TS"]] = float(x)
            code.step(sub.v, sub.st, sub.ext, CLK)
            if sub.get("TV1/HL_Trip"):
                return n
        return None
    return trip


def more(codes):
    trips, fails = [settled(c) for c in codes], [0] * len(codes)
    head = "".join(f"{n:>24s}      " for n in ("this program", "older one")[:len(codes)])
    print("\n2. Readings of 90 degC (1) and 50 degC (0), one per cycle: the high limit trips in cycle\n" + " " * 26 + head)
    for p, want in (("1111", None), ("11111", 5), ("1110111", 6), ("10" * 10, 9), ("10000" * 8, 21), ("100000" * 20, None), ("111" + "0" * 5 + "111", None)):
        v = [t([90 if c == "1" else 50 for c in p + "0" * 10]) for t in trips]
        ok = [x == want for x in v]; fails = [f + (not o) for f, o in zip(fails, ok)]
        print(f"{p if len(p) < 18 else p[:14] + '...':26s}" + "".join(f"{'no' if x is None else x:>24}  {'pass' if o else 'FAIL'}" for x, o in zip(v, ok)))
    print("\n3. The supply rises through 75 degC, the reading dithers by +-a: seconds from the true crossing to the trip, median / latest of 41 runs.")
    print("   Allowed: median 6 s, latest 5 s after the reading has left the band for good (a / rate + 6)\n" + " " * 26 + head)
    for rate in (0.01, 0.05):
        for a in (0.0, 0.1, 0.3):
            lead, v = int((a + 0.2) / rate), []
            for t in trips:
                w = []
                for seed in range(41 if a else 1):
                    r = random.Random(seed)
                    w.append(t([75 + rate * k + r.uniform(-a, a) for k in range(-lead, 1000)]) - lead - 1)
                v.append(w)
            ok = [max(w) <= a / rate + 6 and statistics.median(w) <= 6 for w in v]; fails = [f + (not o) for f, o in zip(fails, ok)]
            print(f"{rate} K/s, a = {a} K".ljust(26) + "".join(f"{f'{statistics.median(w):+.0f} / {max(w):+.0f} s':>24}  {'pass' if o else 'FAIL'}" for w, o in zip(v, ok)))
    print("\n" + "; ".join(f"{n}: {f} of 13 cases fail" for n, f in zip(("tables 2 and 3, this program", "older one"), fails)))


if __name__ == "__main__":
    code = Code(os.path.join(HERE, "Sub.aut"))
    print("Heating valve TV1 after a wrong supply temperature, supply held at the set value. Offline interpreter, not EBO.")
    print("TS reads  cycles  before %  1800 s later %  > 1 % off for s  high limit latched")
    for wrong in (-50, 90, 150):
        for calls in (1, 2, 10):
            b, now, far, hl = case(code, wrong, calls)
            print(f"{wrong:8d}  {calls:6d}  {b:8.1f}  {now:14.1f}  {far:15d}  {'yes' if hl else 'no'}")
    more([code] + [Code(os.path.join(d, "Sub.aut")) for d in sys.argv[1:2]])
