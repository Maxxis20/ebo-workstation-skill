#!/usr/bin/env python3
"""outdoor_start.py - the filtered outdoor temperature and the set value of the heating after a start and after a lost sensor, offline.

    python3 outdoor_start.py [folder of older examples]      table on the screen (kept in results/offline/outdoor-start.txt)

Two programs: Sub.aut here (`Outdoor/OT_F`, filter 2 h) and ../dh-ex2 (`TE2B_F`, 900 s). In ../heatpump/autsim.py, an offline interpreter: NOT EBO.
Every input reads 0 for the first 10 s, as on a server whose links are not live yet; then the outdoor sensor. Beside each program run two plain filters with
the same time on the true temperature: one that has always seen it, and one that begins at the true value when the readings become live (or come back): no program can know more than
the second at a start. "off" = how far the set value of the heating curve is outside the range between the two.
Judged: from the 5th reading after the program uses them (20 s after the start) the set value is within 1.5 K, and after 2 h within 1 K.
With a minute of zeros first: within 1.5 K from 30 min on. After a loss of the sensor: within 1.5 K from 5 readings after it is back. dh-ex2 takes a fallback of 0 degC while the sensor
is lost, by design: its rows of a loss are shown, not judged.
"""
import math, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); EX = os.path.join(HERE, ".."); sys.path.insert(0, os.path.join(EX, "heatpump"))
from autsim import Code, Instance, _curve                     # noqa: E402
CLK = dict.fromkeys(("HOUR", "MINUTE", "SECOND", "WDAY", "DATE", "MONTH"), 1.0); CLK["TCYC"] = 1.0
NAN = float("nan"); H = 3600
DH = next(d for d in ("dh-ex2", "../public/example-dh-ex2") if os.path.exists(os.path.join(EX, d, "wrong_state.py")))
U = {"apartments": dict(file="apartments/Sub", pin="OT", f="Outdoor/OT_F", sp="TV1/TS_SP", tau=7200, live=20, lim=(20, 70), xs=(-26, -20, -10, 0, 10, 20), ys=(64, 59, 50, 41, 30, 20),
                        ctl=dict(Hour=12, WDay=2, Day_Num=1, Month_Num=1, Hour_Num=1, Warp=1, TS=45, TDHW=55)),
     "dh-ex2": dict(file=DH + "/DH-ex2", pin="TE2B_IN", f="TE2B_F", sp="HEAT_SP", tau=900, live=20, lim=(18, 70), xs=(-20, 0, 20), ys=(58, 41, 20), ctl=dict(TE1_IN=58, TE2A_IN=40))}
SWING = lambda t: -5 + 5 * math.sin(2 * math.pi * (t / H - 9) / 24)
# name: (true temperature by seconds, {reading: wrong value}, seconds of zeros, loss (from, to) s)
CASES = {"-20 degC": (lambda t: -20.0, {}, 0, None), "+15 degC": (lambda t: 15.0, {}, 0, None), "-5 +-5 K over the day": (SWING, {}, 0, None),
         "falls 2 K per h from 0": (lambda t: -2.0 * t / H, {}, 0, None)}
for n in (1, 2, 3, 4, 10):
    for w in (40.0, -40.0):
        CASES[f"-5 degC, reading {n} is {w:+.0f} K off"] = (lambda t: -5.0, {n: w}, 0, None)
CASES["-5 degC, reading 2 is no number"] = (lambda t: -5.0, {2: NAN}, 0, None)
CASES["-20 degC, 60 s of zeros first"] = (lambda t: -20.0, {}, 60, None)
CASES["-15 degC, sensor lost 5 min"] = (lambda t: -15.0, {}, 0, (4 * H, 4 * H + 300))
CASES["lost 12 h, fell from 5 to -15 meanwhile"] = (lambda t: 5.0 - 20 * min(max((t - 4 * H) / (12 * H), 0), 1), {}, 0, (4 * H, 16 * H))


def run(d, u, case):
    C = CODE.setdefault((d, u["file"]), Code(os.path.join(d, ("dh-ex2/DH-ex2" if u["pin"][0] == "T" and d != EX else u["file"]) + ".aut")))
    true, wrong, zeros, loss = case; x = Instance(C, "ctl"); pin = {C.name[i].split("/")[-1]: i for i in C.inputs}
    name = {n.split("/")[-1]: n for n in C.by_name}; sp = name[u["sp"].split("/")[-1]]
    y = true(0) if true is not SWING else None
    if y is None:
        y = true(-5 * 24 * H)
        for t in range(-5 * 24 * H, 0, 60):
            y += (true(t) - y) * 60 / u["tau"]
    elif true(H) != true(0) and true(5 * H) != true(0):       # a steady fall: the filter lags by tau
        y = true(-u["tau"])
    out = []; end = (loss[1] if loss else 0) + 3 * H
    a = loss[1] if loss else u["live"]; z = None
    spv = lambda q: min(max(_curve(q, u["xs"], u["ys"]), u["lim"][0]), u["lim"][1])
    for t in range(end):
        for k, v in u["ctl"].items():
            x.ext[pin[k]] = float(v) if t >= 10 else 0.0
        v = true(t); y += (v - y) / u["tau"]
        z = v if t <= a else z + (v - z) / u["tau"]
        n = t - u["live"] + 1 if t >= u["live"] else 0        # 1 = the first reading the program may use
        if t < 10 or 0 < n <= zeros:
            v = 0.0
        if n in wrong:
            v = v + wrong[n]
        if loss and loss[0] <= t < loss[1]:
            v = -99.0
        x.ext[pin[u["pin"]]] = v
        C.step(x.v, x.st, x.ext, CLK)
        if t >= a:
            s, lo, hi = x.get(sp), *sorted((spv(y), spv(z)))
            out.append(s - s if math.isnan(s) else min(s - lo, 0) + max(s - hi, 0))
    return out


CODE = {}
if __name__ == "__main__":
    P = [("this program", EX)] + [("older one", d) for d in sys.argv[1:2]]
    print("Set value of the heating after a start and after a lost outdoor sensor, off from the plain filters. Offline interpreter, not EBO.")
    print("K; worst from the 5th reading on, after 15 min, after 2 h, last time more than 1.5 K off\n")
    fails = {n: 0 for n, _d in P}; total = 0
    print(f"{'program':12s}{'outdoor':42s}" + "".join(f"{n:>46s}" for n, _d in P) + "   verdict")
    for name, u in U.items():
        for c, case in CASES.items():
            cells, v = "", []; judged = not (case[3] and name == "dh-ex2"); total += judged
            for n, d in P:
                r = run(d, u, case); first = 1800 if case[2] else 4
                if any(map(math.isnan, r)):
                    cells += f"{'no number any more':>46s}"; ok = False
                else:
                    w = max(r[4:], key=abs); last = max((k for k, x in enumerate(r) if abs(x) > 1.5), default=-1) + 1
                    cells += f"{w:+10.1f} {r[900]:+8.1f} {r[7200]:+8.1f}  {last / 60:8.1f} min    "
                    ok = max(map(abs, r[first:])) <= 1.5 and max(map(abs, r[7200:])) <= 1
                fails[n] += judged and not ok; v.append("pass" if ok else "FAIL")
            print(f"{name:12s}{c:42s}{cells}   {' / '.join(v) if judged else 'not judged'}")
    for n, b in fails.items():
        print(f"{n}: {b} of {total} fail")
    sys.exit(fails["this program"] > 0)
