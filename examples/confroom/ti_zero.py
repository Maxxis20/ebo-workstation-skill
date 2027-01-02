#!/usr/bin/env python3
"""ti_zero.py - an operator writes 0 (or a negative value, or something that is no number) into an integral time, offline.

    python3 ti_zero.py [folder of older examples]      table on the screen (kept in results/ti-zero.txt)

On a server X/0 gives X (measured), so a PI that divides by its integral time moves its integral as if that time were 1 s when 0 is written: the fastest
integral, where the writer wanted none. Every PI written as expressions in the examples: this room, the apartments' valves and fan, the stair fan, the heat pump plant.
The loop is settled; the value is written, 10 min later the true load or set value changes by a step, 30 min later the old value is written back.
Judged: while the value is written the integral part adds nothing: the output differs from G x (change of the error) by no more than 0.5 % (20 min each), and the
output swings no more than 1 % beyond G x (swing of the error; the room's sensor has a slow dither of 0.1 K). Second table, `DM_Step` 0 of the heat pump plant: how many peak heat stages a growing deficit calls, beside the default 150.
In ../heatpump/autsim.py, an offline interpreter: NOT EBO.
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); EX = os.path.join(HERE, ".."); sys.path[:0] = [HERE, os.path.join(EX, "heatpump")]
import loop_starts as LS                                      # noqa: E402
from autsim import Code, Instance                             # noqa: E402
CLK = LS.CLK; NAN = float("nan")
LOOPS = {n: dict(L) for n, L in LS.LOOPS.items()}
TI = {"room heating": "Set/Ti", "room cooling": "Set/Ti", "apartments supply": "TV1/TV1_Ti", "apartments hot water": "DHW/TV2_Ti", "apartments fan": "Set/Ti", "stair fan": "Set/Ti"}
STEP = {"room heating": ("#Set/H_Occ", 21.5), "room cooling": ("#Set/C_Occ", 23.5), "apartments supply": ("#TV1/Shift_Man", 3), "apartments hot water": ("#DHW/DHW_SP", 60),
        "apartments fan": ("#Set/SP_Normal", 130), "stair fan": ("#Set/SP", 48)}
LOOPS["stair fan"] = dict(ctl="firematrix/Stair", sim="firematrix/StairSim", to_sim=dict(Speed="Ctrl/Speed"), to_ctl=dict(DP="Model/DP", Door="Model/Door"), ctl_in=dict(Run=1),
                          sim_in=dict(Fan_Fb=1), out="Speed", sp="Set/SP", pin="DP", plant="Model/DP", unit="Pa", G=0.5, Ti=5, warm=900)


def run(d, name, ti):
    L = LOOPS[name]; C, S = LS.code(d, L["ctl"]), LS.code(EX, L["sim"])
    pc, ps = ({x.name[i].split("/")[-1]: i for i in x.inputs} for x in (C, S)); c, s, rows = Instance(C, "c"), Instance(S, "s"), []
    for x, p, v in ((c, pc, L["ctl_in"]), (s, ps, L["sim_in"])):
        for k, w in v.items():
            x.ext[p[k]] = float(w)
    for k, v in L.get("sim_set", {}).items():
        s.set(k, v)
    C.step(c.v, c.st, c.ext, CLK); was = c.get(TI[name]) ; sg = L.get("sign", 1)
    for k in range(-L["warm"], 3600):
        if k == 0:
            c.set(TI[name], ti)
        if k == 600:
            c.set(STEP[name][0][1:], STEP[name][1])
        if k == 2400:
            c.set(TI[name], was)
        for a, b in L["to_ctl"].items():
            c.ext[pc[a]] = s.get(b)
        C.step(c.v, c.st, c.ext, CLK)
        for a, b in L["to_sim"].items():
            s.ext[ps[a]] = c.get(b)
        S.step(s.v, s.st, s.ext, CLK)
        rows.append((c.get(L["to_sim"][L["out"]]), sg * (c.get(L["sp"]) - c.ext[pc[L["pin"]]])))
    return rows[L["warm"] - 1:]


def judge(name, r):
    L = LOOPS[name]; u0, e0 = r[0]; lo = L.get("lo", 0)
    dev = max(abs(u - min(max(u0 + L["G"] * (e - e0), lo), 100)) for u, e in r[300:600] + r[1200:2400])
    sw = lambda a, b: max(x[0] for x in r[a:b]) - min(x[0] for x in r[a:b])
    es = max(x[1] for x in r[1800:2400]) - min(x[1] for x in r[1800:2400])
    return dev, sw(1800, 2400), max(sw(1800, 2400) - L["G"] * es, 0), r[2400][0], min(x[0] for x in r[2400:]), max(x[0] for x in r[2400:]), abs(r[2401][0] - r[2400][0])


def dm(d, step):
    """Peak heat stages asked for while the deficit grows: B1 5 K under the curve, both units running"""
    C = Code(os.path.join(d, "heatpump", "Ctl.aut")); x = Instance(C, "Ctl"); p = {C.name[i].split("/")[-1]: i for i in C.inputs}
    base = dict(Warp=10, Hf=12, Wday=2, T_Out=-5, T_Sup=38, B1=45, B2=43, B3=41, B4=40, D1=60, D2=55, HP01_Avail=1, HP02_Avail=1, HP01_TCi=35, HP02_TCi=35,
                **{"Ok_" + k: 1 for k in ("B1", "B2", "B3", "B4", "D1", "D2", "Out")})
    for k in p:
        if k.endswith("_Comp"):
            base[k] = 1
    for k, v in base.items():
        x.ext[p[k]] = float(v)
    x.ext[p["B1"]] = 30.0; most = 0
    C.step(x.v, x.st, x.ext, CLK)
    if step != "default":
        x.set("Set/DM_Step", step)
    for _ in range(40000):
        try:
            C.step(x.v, x.st, x.ext, CLK)
        except ValueError:                                    # a whole number out of not-a-number: the interpreter stops, a server was not asked
            return NAN, NAN, NAN
        most = max(most, x.get("Peak/Req_B"))
    return most, x.get("Peak/DM"), x.get("Peak/All_Run")


PLANT = {"heat pump, mixing valve": ("Ctl", "Mix/Mix_Y", "Set/Mix_Ti"), "heat pump, pump speed": ("HP", "Pump/M_Cmd", "Set/Ti")}


def open_loop(d, name, ti):
    """Heat pump plant: inputs held still with an error; how far the output goes from 60 s to 10 min after the value was written"""
    f, out, sig = PLANT[name]; C = Code(os.path.join(d, "heatpump", f + ".aut")); x = Instance(C, f); p = {C.name[i].split("/")[-1]: i for i in C.inputs}
    base = dict(Warp=1, Hf=12, Wday=2, T_Out=0, T_Sup=36, B1=45, B2=43, B3=41, B4=40, D1=60, D2=55, HP01_Avail=1, HP02_Avail=1, HP01_TCi=35, HP02_TCi=35, T_Ci=35, T_Co=41, T_Bi=2,
                T_Bo=-1, P_El=5, Demand=1, Tp=5000, M_C=1, Run_Fb=1, BFlow=1, CFlow=1, Tco_Req=45, **{"Ok_" + k: 1 for k in ("B1", "B2", "B3", "B4", "D1", "D2", "Out", "T_Bi", "T_Bo", "T_Ci", "T_Co")})
    for k, v in base.items():
        if k in p:
            x.ext[p[k]] = float(v)
    row = []
    for k in range(1200):
        if k == 300 and ti != "default":
            x.set(sig, ti)
        C.step(x.v, x.st, x.ext, CLK); row.append(x.get(out))
    return row[360], row[900]


if __name__ == "__main__":
    P = [("this program", EX)] + [("older one", d) for d in sys.argv[1:2]]; bad = {n: 0 for n, _d in P}; total = 0
    print("An integral time of 0, -5 or not-a-number written into a settled loop. Offline interpreter with the plant models, not EBO.")
    print("off = largest distance of the output from the P part alone; swing = highest - lowest in the last 10 min before the old value is back; step = when it is written back; all in %\n")
    print(f"{'loop':22s}{'written':>9s}" + "".join(f"{n + ':  off':>24s}{'swing':>9s}{'step':>7s}" for n, _d in P) + "   verdict")
    for name in LOOPS:
        for ti in (0, -5, NAN):
            cells, v = "", []; total += 1
            for n, d in P:
                a, b, more, _c, _x, _y, j = judge(name, run(d, name, ti)); ok = a <= 0.5 and more <= 1 and j <= 1
                bad[n] += not ok; v.append("pass" if ok else "FAIL"); cells += f"{a:24.1f}{b:9.1f}{j:7.1f}" if a == a else f"{'no number any more':>40s}"
            print(f"{name:22s}{ti!s:>9s}{cells}   {' / '.join(v)}", flush=True)
    print("\nHeat pump plant, inputs held still with an error: output 1 min and 10 min after the value was written")
    for name in PLANT:
        for ti in ("default", 0, -5, NAN):
            o = [open_loop(d, name, ti) for _n, d in P]
            if ti != "default":
                total += 1
                for (n, _d), (a, b) in zip(P, o):
                    bad[n] += not abs(a - b) < 1e-6
            print(f"{name:26s}{ti!s:>9s}" + "".join(f"   {n}: {a:6.2f} {b:6.2f}" for (n, _d), (a, b) in zip(P, o)))
    print("\nHeat pump plant: peak heat stages called by a growing deficit, by `DM_Step`")
    for st in ("default", 0, -5, NAN):
        print(f"{st!s:>9s}" + "".join(f"   {n}: {m:.0f} stages (deficit held at {q:.0f} K min, units running {a:.0f})" for n, d in P for m, q, a in [dm(d, st)]))
    for n, b in bad.items():
        print(f"{n}: {b} of {total} fail")
    sys.exit(bad["this program"] > 0)
