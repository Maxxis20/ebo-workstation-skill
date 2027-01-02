#!/usr/bin/env python3
"""loop_starts.py - one wrong reading around the moment a PI loop takes over its valve, in every way it can take over, offline.

    python3 loop_starts.py [folder of older examples]     tables on the screen (kept in results/loop-starts.txt); some minutes

Loops: heating and cooling valve of this example, the two valves and the extract fan of ../apartments. Ways to take over: the sensor is back after 60 s
or 30 min (the valve stood at its fault position, so the true value has moved), from hand to automatic, a start of the program, and for the
apartments the reset of the high limit and the start of a stopped fan. ONE reading is wrong, by + or -, inside the sensor range: the last one
before the loss, or the last one in hand, stopped or latched ("before"), the 1st, 2nd, 3rd or 4th one after the take-over. "lost again": the 2nd reading after it is out of range and the one before it wrong.
Three runs per case, each against the same run without the wrong reading: this program, the older one, and a plain PI law that takes the valve
over at the first good reading, from where it stands, on the TRUE value. "off" = largest difference of the valve AFTER the wrong reading is right again.
A step of the valve that comes up to SHIFT = 15 s earlier or later is no difference: each value is compared with what the other run has within 15 s of it.
The programs of ../apartments see a reading one cycle later (hold block), so for them "after" begins one cycle later.
"in the run" = the same wrong reading an hour after the take-over: what one reading costs this program anyway.
A case fails when the program is more than 2 % further off than the larger of the plain law and its own "in the run", plus "moves": the gain times what
the true value itself moved over the first four readings. The middle of three readings of which one is wrong can be off by that much, not by more.
Second table: no wrong reading at all. What the take-over itself costs: the way back beside the plain law.
In ../heatpump/autsim.py, an offline interpreter: NOT EBO, nothing here ran on a server.
"""
import copy, os, sys
from multiprocessing import Pool
HERE = os.path.dirname(os.path.abspath(__file__)); EX = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(EX, "heatpump"))
from autsim import SHR_DELAY, Code, Instance                             # noqa: E402
CLK = dict.fromkeys(("HOUR", "MINUTE", "SECOND", "WDAY", "DATE", "MONTH"), 1.0); CLK["TCYC"] = 1.0
OLD = sys.argv[1] if len(sys.argv) > 1 else None
ROOM = dict(ctl="confroom/Room", sim="confroom/RoomSim", to_sim=dict(VAV_SP="Air/VAV_Cmd", HV="Ctrl/HV_Cmd", CV="Ctrl/CV_Cmd"),
            to_ctl={k: "Model/" + k for k in ("T", "RH", "CO2", "Flow", "Damper")}, ctl_in=dict(PIR=1, Sched=1, AHU_Run=1, T_Sup=18, P_Duct=80),
            pin="T", plant="Model/T_Room", unit="K", G=20, Ti=300, wrong=(-10, -3, 3, 10), bad=-40)
SUB = dict(ctl="apartments/Sub", sim="apartments/SubSim", to_sim=dict(TV1="TV1/TV1_Cmd", TV2="DHW/TV2_Cmd", P1="TV1/P1_Cmd", P2="DHW/P2_Cmd"),
           to_ctl={k: "Model/" + k for k in "TS TR TRP TDHW Main_M DHW_M R_AN R_AS R_BN R_BS R_CN R_CS".split()}, unit="K",
           ctl_in=dict(OT=-5, Hour=12, WDay=2, Day_Num=1, Month_Num=1, Hour_Num=1, Warp=1), sim_in=dict(Warp=1, T_A11=21, F_A11=2, H_A11=1),
           wrong=(-10, -3, 3, 10), bad=-50)
LOST = {"lost 60 s": ("bad", 60), "lost 30 min": ("bad", 1800)}
LOOPS = {
    "room heating": dict(ROOM, sim_in=dict(T_Sup=18, P_Duct=80, OT=10, RH_Base=30, CO2_Out=420), out="HV", sp="Ctrl/H_SP", warm=20000,
                         ways=dict(LOST, **{"hand 60 % to auto": ("#Set/HV_Man", 60, -1, 600), "start": ("start", 1)})),
    "room cooling": dict(ROOM, sim_in=dict(T_Sup=18, P_Duct=80, OT=25, RH_Base=10, CO2_Out=420), sim_set={"Test/Gain_W": 900}, out="CV", sp="Ctrl/C_SP", sign=-1, warm=20000,
                         ways=dict(LOST, **{"hand 60 % to auto": ("#Set/CV_Man", 60, -1, 600), "start": ("start", 1)})),
    "apartments supply": dict(SUB, out="TV1", sp="TV1/TS_SP", pin="TS", plant="Model/TS_True", G=2, Ti=60, warm=30000,
                              ways=dict(LOST, **{"hand 60 % to auto": ("#TV1/TV1_Man", 60, -1, 600), "start": ("start", 1),
                                                 "high limit reset": ("limit", 60)})),
    "apartments hot water": dict(SUB, out="TV2", sp="DHW/DHW_SP_Act", pin="TDHW", plant="Model/TDHW", G=3, Ti=30, warm=9000,
                                 ways=dict(LOST, start=("start", 1))),
    "apartments fan": dict(ctl="apartments/Fan", sim="apartments/FanSim", to_sim=dict(Speed="Ctrl/Speed_Cmd", Run="Ctrl/Run_Cmd"), to_ctl={"P": "Model/P"},
                           ctl_in=dict(Hour=12, Warp=1), sim_in={}, out="Speed", sp="Ctrl/SP_Act", pin="P", plant="Model/P", unit="Pa", G=0.2, Ti=20, lo=20,
                           wrong=(-50, -20, 20, 50), bad=-100, warm=3000,
                           ways=dict(LOST, **{"stopped to run": ("#Set/Mode_Ovr", 4, 0, 600), "start": ("start", 1)})),
}
WHEN = ("before", "1st", "2nd", "3rd", "4th", "lost again")
CODE, KEPT = {}, {}                                            # compiled programs; states of a run before the event and at the take-over


def code(d, n):
    if (d, n) not in CODE:
        CODE[d, n] = Code(os.path.join(d, n + ".aut"))
    return CODE[d, n]


def run(name, way, kind, when=None, wrong=0, after=5400, d=EX):
    """kind "program": the .aut; "plain": the plain law instead of it from the first good reading after the event on. Rows from there: (valve, plant)"""
    L = LOOPS[name]; W = L["ways"][way]
    C, S = code(d, L["ctl"]), code(EX, L["sim"])
    pc, ps = ({x.name[i].split("/")[-1]: i for i in x.inputs} for x in (C, S))
    valve, G, Ti, lo, sg = L["to_sim"][L["out"]], L["G"], L["Ti"], L.get("lo", 0), L.get("sign", 1)
    dur = W[-1]

    def new():
        x = Instance(C, "ctl")
        for k, v in L["ctl_in"].items():
            x.ext[pc[k]] = float(v)
        return x
    c, s, out, I, V = new(), Instance(S, "sim"), [], None, 0.0
    for k, v in L["sim_in"].items():
        s.ext[ps[k]] = float(v)
    for k, v in L.get("sim_set", {}).items():
        s.set(k, v)
    pos = {"before": -dur - 1 if W[0] in ("bad", "start") else -1, "1st": 0, "2nd": 1, "3rd": 2, "4th": 3, "lost again": 0, "in the run": 3600}.get(when)
    def keep(k):
        KEPT[d, name, way, k] = [(copy.deepcopy(x.st), list(x.v), dict(x.ext)) for x in (c, s)] + [V]
    start = -dur - 1 if when == "before" else 0               # everything before is the same in every run of this program
    if (d, name, way, start) in KEPT:
        *two, V = KEPT[d, name, way, start]
        for x, (st, v, ext) in zip((c, s), two):
            x.st, x.v, x.ext = copy.deepcopy(st), list(v), dict(ext)
    else:
        start = -L["warm"] - dur
    for k in range(start, after):
        if k in (-dur - 1, 0) and (d, name, way, k) not in KEPT and when is None:
            keep(k)
        ev = -dur <= k < 0
        for a, b in L["to_ctl"].items():
            c.ext[pc[a]] = s.get(b)
        true = s.get(L["to_ctl"][L["pin"]])
        if W[0] == "start" and k == 0:                        # a new program: every memory lost; the inputs are live from the first cycle
            c = new()
            for a, b in L["to_ctl"].items():
                c.ext[pc[a]] = s.get(b)
        if W[0][0] == "#" and -dur <= k <= 0:
            c.set(W[0][1:], W[1] if k < 0 else W[2])
        if W[0] == "bad" and ev:
            c.ext[pc[L["pin"]]] = float(L["bad"])
        if W[0] == "limit":                                   # 8 s above the high limit latch it, reset at k = 0
            if -dur <= k < -dur + 8:
                c.ext[pc[L["pin"]]] = 80.0
            c.set("TV1/HL_Reset", 1.0 if k in (0, 1) else 0.0)
        if pos is not None and k == pos:
            c.ext[pc[L["pin"]]] = true + wrong
        if when == "lost again" and k == 1:
            c.ext[pc[L["pin"]]] = float(L["bad"])
        mv = c.ext[pc[L["pin"]]]
        C.step(c.v, c.st, c.ext, CLK)
        cmd = {a: c.get(b) for a, b in L["to_sim"].items()}
        if kind == "plain" and k >= 0:
            if not (when == "lost again" and k == 1):
                held = mv
            e = sg * (c.get(L["sp"]) - held)
            if I is None:
                V = max(V, lo); I = min(max(V - G * sg * (c.get(L["sp"]) - true), lo - G * max(sg * (c.get(L["sp"]) - true), 0)), 100)
            J = I + G * e / Ti
            I = I if (J > I and G * e + I >= 100) or (J < I and G * e + I <= lo) else min(J, 100)
            cmd[L["out"]] = min(max(G * e + I, lo), 100)
        V = cmd[L["out"]]
        for a, v in cmd.items():
            s.ext[ps[a]] = v
        S.step(s.v, s.st, s.ext, CLK)
        if k >= 0:
            out.append((V, s.get(L["plant"])))
    assert C.by_name[valve]
    return out


SHIFT = 15
FROM = {"before": 0, "1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "lost again": 2, "in the run": 3601}


def off(a, b, when, late=0):
    d, n = [], len(b)
    for k in range(FROM[when] + late, n):
        w = [y[0] for y in b[max(k - SHIFT, 0):k + SHIFT + 1]]
        x = a[k][0]; lo, hi = min(w), max(w)
        d.append(x - lo if x < lo else x - hi if x > hi else min((x - y for y in w), key=abs))
    t = [x[1] - y[1] for x, y in zip(a, b)]
    return max(d, key=abs), sum(abs(x) > 1 for x in d), max(t, key=abs)


def one(job):
    name, way = job
    L = LOOPS[name]; res = {}
    who = [("this", "program", EX), ("plain", "plain", EX)] + ([("older", "program", OLD)] if OLD else [])
    for w, kind, d in who:
        ref = run(name, way, kind, d=d)
        res[w, "ref"] = ref
        p = [x[1] for x in ref[:5]]; res[w, "moves"] = L["G"] * (max(p) - min(p))
        again = run(name, way, kind, "lost again", 0, d=d)     # the same second loss, with a right reading before it
        for x in L["wrong"]:
            for when in WHEN + ("in the run",):
                res[w, when, x] = off(run(name, way, kind, when, x, d=d), again if when == "lost again" else ref, when, SHR_DELAY * (L["ctl"] != "confroom/Room"))
    return job, res


if __name__ == "__main__":
    jobs = [(n, w) for n, L in LOOPS.items() for w in L["ways"]]
    with Pool() as pool:
        R = dict(pool.map(one, jobs, chunksize=1))
    who = ["this"] + (["older"] if OLD else [])
    print("One wrong reading around the moment a loop takes over its valve. Offline interpreter with the plant models, not EBO.")
    print("off: largest difference of the valve (fan) in % after the wrong reading, and seconds with more than 1 %\n")
    print(f"{'loop':22s}{'takes over after':19s}{'reading':11s}{'wrong':>6s}   " + "".join(f"{x + ' program':>18s}   {'plant':>7s}   " for x in who) + f"{'plain law':>16s}   in the run  moves   verdict" + (" this / older" if OLD else ""))
    bad, worst = dict.fromkeys(who, 0), {w: (0, "") for w in who}; n = 0
    for (name, way), r in R.items():
        L = LOOPS[name]
        for when in WHEN:
            for x in L["wrong"]:
                p = r["plain", when, x]; n += 1; v = []; cells = ""
                for w in who:
                    q, own = r[w, when, x], r[w, "in the run", x]
                    ok = abs(q[0]) <= max(abs(p[0]), abs(own[0])) + 2 + r[w, "moves"]
                    bad[w] += not ok; v.append("pass" if ok else "FAIL")
                    if abs(q[0]) > abs(worst[w][0]):
                        worst[w] = (q[0], f"{name}, {way}, {when} reading {x:+d}, {q[1]} s, plant {q[2]:+.1f} {L['unit']}")
                    cells += f"{q[0]:+10.1f} {q[1]:5d} s   {q[2]:+6.1f} {L['unit']:2s} "
                print(f"{name:22s}{way:19s}{when:11s}{x:+6d}   {cells}{p[0]:+8.1f} {p[1]:5d} s   {r['this', 'in the run', x][0]:+8.1f}  {r['this', 'moves']:5.1f}     {' / '.join(v)}")
    for w in who:
        print(f"\n{w} program: {bad[w]} of {n} cases fail; largest: {worst[w][0]:+.1f} % ({worst[w][1]})")
    print("\nNo wrong reading: the take-over itself. Valve and plant beside the plain law (program - plain law), whole 90 min; and the last 10 min")
    print(f"{'loop':22s}{'takes over after':19s}" + "".join(f"{x + ' program: valve %':>32s}{'plant':>20s}{'last 10 min %':>18s}" for x in who))
    for (name, way), r in R.items():
        o = ""
        for w in who:
            d = [[a[i] - b[i] for a, b in zip(r[w, "ref"], r["plain", "ref"])] for i in (0, 1)]
            o += f"{min(d[0]):+18.1f} .. {max(d[0]):+8.1f}  {min(d[1]):+9.2f} .. {max(d[1]):+6.2f}{min(d[0][-600:]):+9.2f} .. {max(d[0][-600:]):+5.2f}"
        print(f"{name:22s}{way:19s}{o}")
    sys.exit(bad["this"] > 0)
