#!/usr/bin/env python3
"""loop_check.py - the three PI loops of the apartment block (supply valve TV1, hot water valve TV2, extract fan) against a plain PI law, offline.

    python3 loop_check.py [folder with Sub.aut and Fan.aut]      two tables on the screen (kept in results/offline/loop-check.txt)

Programs and plant models in ../heatpump/autsim.py, an offline interpreter: NOT EBO, nothing here ran on a server. The plain law drives the same
plant model in the program's place: u = G*e + I, clamped to the output's range, I not integrated further into a limit, the same last
good value of the sensor, nothing else. The models are always the ones of this folder.
Table 1: ONE wrong reading for 1, 2 or 10 cycles of 1 s. "off" = difference to the same run without the wrong reading, counted AFTER the reading
is right again; "+" = valve or fan further open. Table 2: real events, difference program - plain law, with its sign.
A case fails when the program is more than 2 % further off than the plain law, on either side, or swings more than 2 % more in the last 10 minutes.
A supply reading above the high limit (75 degC) for 5 cycles or more latches the limit: that is its duty and no fault.
In table 2 the two may differ while the start, a hand value or a fault position acts; there only the last 10 minutes and the swing are judged.
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "heatpump"))
from autsim import SHR_DELAY, Code, Instance                             # noqa: E402
CLK = dict.fromkeys(("HOUR", "MINUTE", "SECOND", "WDAY", "DATE", "MONTH"), 1.0); CLK["TCYC"] = 1.0
DIR = sys.argv[1] if len(sys.argv) > 1 else HERE
K = "TS TR TRP TDHW Main_M DHW_M R_AN R_AS R_BN R_BS R_CN R_CS".split()
SUB = dict(ctl="Sub", sim="SubSim", to_sim=dict(TV1="TV1/TV1_Cmd", TV2="DHW/TV2_Cmd", P1="TV1/P1_Cmd", P2="DHW/P2_Cmd"),
           to_ctl={k: "Model/" + k for k in K}, warm=30000, sim_in=dict(Warp=1, T_A11=21, F_A11=2, H_A11=1),
           ctl_in=dict(OT=-5, Hour=12, WDay=2, Day_Num=1, Month_Num=1, Hour_Num=1, Warp=1))
LOOPS = {
    "supply": dict(SUB, out="TV1", sp="TV1/TS_SP", pin="TS", good=(0, 120), plant="Model/TS_True", G=2, Ti=60, lo=0, unit="K",
                   wrong=(0, 20, 70, 74, 90, 119),
                   events={"set value +5 K": {"#TV1/Shift_Man": 5}, "set value -15 K": {"#TV1/Shift_Man": -15}, "sensor lost": {"TS": -50},
                           "hand 50 %": {"#TV1/TV1_Man": 50}, "hand 0 %": {"#TV1/TV1_Man": 0}, "restart": {"restart": 1}}),
    "hot water": dict(SUB, out="TV2", sp="DHW/DHW_SP_Act", pin="TDHW", good=(0, 120), plant="Model/TDHW", G=3, Ti=30, lo=0, unit="K", warm=9000,
                      wrong=(0, 20, 50, 70, 90, 119),
                      events={"set value +7 K": {"#DHW/DHW_SP": 65}, "set value -18 K": {"#DHW/DHW_SP": 40}, "sensor lost": {"TDHW": -50},
                              "restart": {"restart": 1}}),
    "extract fan": dict(ctl="Fan", sim="FanSim", to_sim=dict(Speed="Ctrl/Speed_Cmd", Run="Ctrl/Run_Cmd"), to_ctl={"P": "Model/P"}, warm=3000,
                        ctl_in=dict(Hour=12, Warp=1), sim_in={}, out="Speed", sp="Ctrl/SP_Act", pin="P", good=(-50, 1000), plant="Model/P",
                        G=0.2, Ti=20, lo=20, unit="Pa", wrong=(-40, 0, 60, 200, 400, 1000),
                        events={"boost": {"#Set/Mode_Ovr": 3}, "low": {"#Set/Mode_Ovr": 1}, "stopped": {"#Set/Mode_Ovr": 4}, "sensor lost": {"P": -100},
                                "restart": {"restart": 1}})}
CODE = {}


def code(d, n):
    if (d, n) not in CODE:
        CODE[d, n] = Code(os.path.join(d, n + ".aut"))
    return CODE[d, n]


def run(L, plain, wrong=None, n=0, event=None, dur=0, after=3600):
    C, S = code(DIR, L["ctl"]), code(HERE, L["sim"])
    pc, ps = ({x.name[i].split("/")[-1]: i for i in x.inputs} for x in (C, S))
    c, s, out, I, good, seen = Instance(C, "ctl"), Instance(S, "sim"), [], None, None, None

    def new():
        x = Instance(C, "ctl")
        for k, v in L["ctl_in"].items():
            x.ext[pc[k]] = float(v)
        return x
    c = new()
    for k, v in L["sim_in"].items():
        s.ext[ps[k]] = float(v)
    first = new(); C.step(first.v, first.st, first.ext, CLK)                    # the operator values the program starts with
    keep = {a[1:]: first.get(a[1:]) for a in (event or {}) if a[0] == "#"}
    for k in range(-L["warm"], dur + after):
        for a, b in L["to_ctl"].items():
            c.ext[pc[a]] = s.get(b)
        if 0 <= k < n:
            c.ext[pc[L["pin"]]] = float(wrong)
        for a, v in (event or {}).items():
            if a == "restart":
                if k == 0:                                      # the plain law keeps its integral, not its set value
                    c = new()
                    for x, y in L["to_ctl"].items():
                        c.ext[pc[x]] = s.get(y)
            elif a[0] == "#":
                if not (plain and "Man" in a and "Shift" not in a):
                    c.set(a[1:], v if 0 <= k < dur else keep[a[1:]])
            elif 0 <= k < dur and not plain:
                c.ext[pc[a]] = float(v)
        C.step(c.v, c.st, c.ext, CLK)
        cmd = {a: c.get(b) for a, b in L["to_sim"].items()}
        if plain:
            mv = seen if SHR_DELAY and seen is not None else c.ext[pc[L["pin"]]]      # the program reads it from its hold block, one cycle later
            seen = c.ext[pc[L["pin"]]]
            good = mv if L["good"][0] <= mv <= L["good"][1] or good is None else good
            e = c.get(L["sp"]) - good
            if "Run" in cmd and not cmd["Run"]:
                cmd[L["out"]] = 0.0
            else:
                I = 0.0 if I is None else I
                J = I + L["G"] * e / L["Ti"]
                I = I if (J > I and L["G"] * e + I >= 100) or (J < I and L["G"] * e + I <= L["lo"]) else min(max(J, 0), 100)
                cmd[L["out"]] = min(max(L["G"] * e + I, L["lo"]), 100)
        for a, v in cmd.items():
            s.ext[ps[a]] = v
        S.step(s.v, s.st, s.ext, CLK)
        if k >= -1:
            out.append((cmd[L["out"]], s.get(L["plant"])))
    return out[1:]


def off(a, b, i=0, skip=0):
    d = [x[i] - y[i] for x, y in zip(a, b)][skip:]
    return min(d), max(d), sum(abs(x) > 1 for x in d)


def one(job):
    name, kind, x, n = job
    L, bad, meant = LOOPS[name], [], False
    if kind == "wrong":
        p, q = (off(run(L, z, x, n), run(L, z), 0, n + SHR_DELAY) for z in (0, 1))
        t = off(run(L, 0, x, n), run(L, 0), 1)
        if name == "supply" and 75 < x <= 120 and n >= 5:       # it stood long enough: the high limit latches, as meant
            meant = run(L, 0, x, n)[-1][0] == 0
        elif p[0] < q[0] - 2 or p[1] > q[1] + 2:
            bad.append("further off")
        return (f"{name:12s} {x:6d}  {n:6d}   {p[0]:+7.1f} .. {p[1]:+6.1f}  {p[2]:6d}     {q[0]:+7.1f} .. {q[1]:+6.1f}  {q[2]:6d}     "
                f"{t[0]:+7.1f} .. {t[1]:+6.1f} {L['unit']:2s}   {'FAIL' if bad else 'limit latched, as meant' if meant else 'pass'}"), bool(bad)
    dur = 1 if "restart" in L["events"][x] else 1800
    a, b = (run(L, z, event=L["events"][x], dur=dur) for z in (0, 1))
    v, t, e = off(a, b), off(a, b, 1), off(a[-600:], b[-600:])
    sw = [max(y[0] for y in o[-600:]) - min(y[0] for y in o[-600:]) for o in (a, b)]
    bad = e[0] < -2 or e[1] > 2 or sw[0] > sw[1] + 2
    return (f"{name:12s} {x:16s} {v[0]:+7.1f} .. {v[1]:+6.1f}  {v[2]:6d}     {t[0]:+7.1f} .. {t[1]:+6.1f} {L['unit']:2s}   {e[0]:+6.2f} .. {e[1]:+5.2f}   "
            f"{sw[0]:5.2f} / {sw[1]:5.2f}   {'FAIL' if bad else 'pass'}"), bad


if __name__ == "__main__":
    from multiprocessing import Pool
    w = [(k, "wrong", v, n) for k, L in LOOPS.items() for v in L["wrong"] for n in (1, 2, 10)]
    ev = [(k, "event", e, 0) for k, L in LOOPS.items() for e in L["events"]]
    with Pool() as pool:
        r = pool.map(one, w + ev, chunksize=1)
    print("The three PI loops of the apartment block beside a plain PI law. Offline interpreter with the plant models, not EBO.\n")
    print("1. One wrong reading, off after it by (lowest .. highest)")
    print("loop          reads  cycles   program %         > 1 % s    plain law %         > 1 % s    plant off, program   verdict")
    print("\n".join(x[0] for x in r[:len(w)]))
    print("\n2. Real events (30 min; restart: all memories lost), program - plain law")
    print("loop         event            valve or fan %    > 1 % s    plant                last 10 min %      swing prog / plain   verdict")
    print("\n".join(x[0] for x in r[len(w):]))
    print(f"\n{sum(x[1] for x in r)} of {len(r)} cases fail")
