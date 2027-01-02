#!/usr/bin/env python3
"""judge_stage.py - judges the run of make_stage.py.

    python3 judge_stage.py <trace.txt>                     the server run
    python3 judge_stage.py --offline <older AHU01.aut>     the same hours in ../../heatpump/autsim.py, to compare (NOT EBO)

Events: N (this program) beside U, O (the older one) beside V, its own undisturbed copy; 15 s to 58 min after the wrong reading. N passes when TV1 stays within 2 % and the supply
air within 0.5 K of U. Swing: supply air and valve over the last two hours, set value curve 17.5 / 12, -5 degC outside; passes with less than 1 K from lowest to highest.
A window with a hole in the trace is NOT JUDGED.
"""
import os, re, sys
import stage_events as E
HERE = os.path.dirname(os.path.abspath(__file__))
COL = {"run": "AHU/Operation/Run", "tv1": "AHU/ST/TV1_Seq", "rot": "AHU/ST/SC3_Seq", "te2": "SIM/PLANT/TE2", "hc": "AHU/ST/HC_Act"}


def server(path):
    rows, cur = [], {}
    for line in open(path, encoding="utf-8", errors="replace"):
        m = re.match(r".*?HT/(\S+) (\S+)\s*$", line)
        if m:
            if m[1] in cur:
                rows.append(cur); cur = {}
            v = m[2].lower(); cur[m[1]] = {"true": 1.0, "false": 0.0}[v] if v in ("true", "false") else float(m[2])
    rows.append(cur); full = max(map(len, rows)); n = len(rows); rows = [r for r in rows if len(r) == full]
    print(f"{n} rounds, {n - len(rows)} incomplete and dropped")
    return [(r["Drv/Out/Time"], {k: {c: r[f"{k}/{p}"] for c, p in COL.items()} for k in E.COPIES}) for r in rows]


def copy_run(a):
    k, old = a
    sys.path.insert(0, os.path.join(HERE, ".."))
    from protect_check import Unit, autsim                    # noqa: F401
    kind, dist, sets = E.COPIES[k]; u = Unit.__new__(Unit)
    start = Unit.cycle
    n = [0]
    u.__init__(old if kind == "O" else os.path.join(HERE, "..", "AHU01.aut"))      # runs 1 h at 0 degC first
    u.s.set("TEST/OT_Manual", -5); out = []
    for s, v in sets.items():
        u.a.set("ST/" + s, v)
    for t in range(3600, E.END):
        w = {}
        for a0, d, sig, v, who, _f in E.RAW:
            if k in who and a0 <= t < a0 + d:
                w[sig] = v
        u.a.ext[u.pin["Time_Schedule"]] = float(w.pop("Time_Schedule", 1))
        u.cycle(w)
        if t % 10 == 0:
            out.append((t, {"run": u.get("Operation/Run"), "tv1": u.get("ST/TV1_Seq"), "rot": u.get("ST/SC3_Seq"), "hc": u.get("ST/HC_Act"), "te2": u.s.get("PLANT/TE2")}))
    return k, out


def offline(old):
    from multiprocessing import Pool
    with Pool(len(E.COPIES)) as p:
        r = dict(p.map(copy_run, [(k, old) for k in E.COPIES]))
    return [(t, {k: r[k][i][1] for k in r}) for i, (t, _x) in enumerate(r["N"])]


def hole(rows, a, b, limit=25):
    t = [a] + sorted(x for x, _r in rows if a <= x < b) + [b]
    return next(((x, y) for x, y in zip(t, t[1:]) if y - x > limit), None)


if __name__ == "__main__":
    off = sys.argv[1] == "--offline"
    rows = offline(sys.argv[2]) if off else server(sys.argv[1]); bad = {"N": 0, "O": 0}
    print("OFFLINE, not EBO" if off else "server", f"- driver time {rows[0][0]:.0f} to {rows[-1][0]:.0f} s of {E.END}\n")
    print(f"{'wrong reading':52s}{'copy':>6s}{'TV1 %':>20s}{'more than 2 %':>15s}{'supply air K':>20s}{'more than 0.5 K':>17s}   verdict")
    for (a, text) in E.EVENTS:
        a0 = a + (E.ON if "start" in text else 0); h = hole(rows, a, a + E.STEP - 120)
        for n, u in (("N", "U"), ("O", "V")):
            w = [(t, r) for t, r in rows if a0 + 15 <= t < a + E.STEP - 120]
            d = {c: [(t, r[n][c] - r[u][c]) for t, r in w] for c in ("tv1", "te2")}
            last = lambda c, lim: f"{max((t - a0 for t, x in d[c] if abs(x) > lim), default=0) / 60:.0f} min"
            ok = max(abs(x) for _t, x in d["tv1"]) <= 2 and max(abs(x) for _t, x in d["te2"]) <= 0.5 and w[-1][1][n]["run"] == 1
            v = f"NOT JUDGED, hole {h[0]:.0f}..{h[1]:.0f}" if h else "pass" if ok else "FAIL"; bad[n] += v != "pass"
            r = lambda c: f"{min(x for _t, x in d[c]):+7.2f} .. {max(x for _t, x in d[c]):+7.2f}"
            print(f"{text:52s}{n:>6s}{r('tv1'):>20s}{last('tv1', 2):>15s}{r('te2'):>20s}{last('te2', .5):>17s}   {v}")
    print("\nSwing, last two hours, set value curve 17.5 / 12 degC")
    for k, text in (("X", "this program, 1.5 / 45 s"), ("Y", "older program, 1.5 / 45 s"), ("W", "older program, 1.0 / 200 s")):
        h = hole(rows, *E.SWING); w = [r[k] for t, r in rows if E.SWING[0] <= t < E.SWING[1]]
        te, tv = [x["te2"] for x in w], [x["tv1"] for x in w]; m = (max(te) + min(te)) / 2
        up = [i for i in range(1, len(te)) if te[i - 1] < m <= te[i]]
        per = f"{(up[-1] - up[0]) / (len(up) - 1) / 6:.1f} min a swing" if len(up) > 2 and max(te) - min(te) >= 1 else "no swing"
        print(f"{text:30s} supply air {min(te):5.2f} .. {max(te):5.2f} degC   TV1 {min(tv):5.1f} .. {max(tv):5.1f} %   {per:18s} " + ("NOT JUDGED, hole" if h else "pass" if max(te) - min(te) < 1 else "FAIL"))
    print(f"\nthis program: {bad['N']} of {len(E.EVENTS)} events fail or are not judged; older program: {bad['O']}")
