#!/usr/bin/env python3
"""sensors.py [name part ...] : every sensor input of every program made bad in turn, on the offline bench (autsim.py, not EBO).
A NaN or a missing binding cannot be made on the server from outside, so there is no live version of this one.

Plant: -10 degC, price control and hour guard on; once with both units (a) and once with the lead unit faulted (b), when the
peak boiler must carry on. One hour as it is, three hours with the bad reading, two hours after it. Bad readings:
    nan    the source gives "not a number", its status says good          far    a value far outside the range, status good
    zero   the source gives 0, its status says good                       gone   ONE binding is lost: that input reads 0
Judged on the plant (the model's real values), not on the programs' own flags:
    supply from an hour after the event on never more than 5 K below the curve and not more than 2 K for longer than 15 min (a
    hot water priority takes both units for a while, that is allowed), or 1 K and 5 min more than in the same run with good
    sensors and the same number of units (a unit without brine out or condenser out stops: it counts as a faulted one),
    T_in >= 20.5 degC, D1 >= 50 degC,
    no clock hour above 50 kWh by the real powers unless the program logged an exception,
    a unit without brine out or condenser out does not run on after one plant minute (two trace rows of 10 s for the bindings),
    and two hours after the reading is back no public signal of any program is "not a number".
KNOWN = a limit of the programs, counted apart: one lost value binding while the status binding of the same sensor still says
good, on a sensor for which 0 is a real value. A point that is gone as a whole takes its status with it: kind "both".
Then SCENES: other weather, more than one sensor, a restart of the controller with a bad sensor, readings that fail before the load
comes on, COP sums. Each found a fault that one bad sensor at -10 degC does not show (the independent read of the change).
Writes results/offline/sensors.txt."""
import math, os, re, sys

PICK, sys.argv = sys.argv[1:], sys.argv[:1]
import test as T
from benchlib import SRV
from concurrent.futures import ProcessPoolExecutor

CTRL = ("/HP", "/Tank", "/Ctl", "/Energy")
U = ("HP01", "HP02")
# input of a control program -> value far outside its range
SENS = {"T_Bi": 150, "T_Bo": 150, "T_Ci": 150, "T_Co": 150, "P_El": 1e6, "M_C": 1e6, "T1": 150, "T2": 150, "T3": 150, "T4": 150,
        "B1": 150, "B2": 150, "B3": 150, "B4": 150, "D1": 150, "D2": 150, "T_Out": 150, "T_Sup": 150, "HP01_TCi": 150,
        "HP02_TCi": 150, "T_In": 150, "P_PV": 1e6, "P_Base": 1e6, "Q_Peak": 1e6, "P_Imm": 1e6, "HP01_P_El": 1e6, "HP02_P_El": 1e6}
# 0 is a real value of these: nothing can tell it from a reading that is gone, unless the status goes with it
REAL_ZERO = {"T_Out", "P_El", "M_C", "P_PV", "Q_Peak", "P_Imm", "HP01_P_El", "HP02_P_El", "T_Bi", "T_Bo"}

OKOF = {"T_Out": "Ok_Out"}
# without one of these the unit stops as if faulted: such a run is held against the one with the lead faulted
UNIT_LOST = lambda short: short.startswith("Units/") and short.endswith(("T_Bo", "T_Co"))


def inputs(t):
    """[(program path, input name, block id, (source instance, block id))] of the sensors of the control programs in Main."""
    out = []
    for path, ins in t.b.b.inst.items():
        if "/Main/" in path and path.endswith(CTRL) and not path.endswith("/Sim"):
            name = {i: s.split("/")[-1] for s, i in ins.code.by_name.items() if i in ins.code.inputs and s.startswith("Inputs/")}
            out += [(path, name[d], d, (src, sid)) for d, src, sid in ins.links
                    if name.get(d) in SENS or name.get(d, "").startswith("Ok_")]
    return out


def jobs():
    t = T.T("S")
    inp, out, seen = inputs(t), [], set()
    for path, n, _d, (src, sid) in inp:
        short = f"{path.split('/Main/')[1]}.{n}"
        out.append((short, "gone"))
        if n in SENS and n in REAL_ZERO and any(q[0] == path and q[1] == OKOF.get(n, "Ok_" + n) for q in inp):
            out.append((short, "both"))
        if n in SENS and (src.path, sid) not in seen:                  # the source: every program that reads it gets it
            seen.add((src.path, sid))
            out += [(short, k) for k in ("nan", "far") + (() if n in REAL_ZERO else ("zero",))]
    return [(s, k, b) for s, k in out for b in "ab" if not PICK or any(p in s for p in PICK)]


def one(job):
    short, kind, state, good = job
    t = T.T("S"); t.log = lambda s: None
    t.stage(tout=-10, energy=True)
    t.set({f"{T.PRICE}/Set/Test": 1})
    M, C, E = T.MOD, T.CTL, T.EN
    keys = [M("Bldg/T_Sup"), M("Bldg/T_In"), M("Sensors/D1"), C("Curve/T_Curve"), E("Guard/Exc_Hour"), f"{T.SITE}/PV/P_Base",
            M("TankA/Q_Peak"), M("TankB/P_Imm"), f"{T.SITE}/PV/P_PV", *[T.SIM(u, "Model/P_El") for u in U],
            *[T.HP(u, "Seq/Comp") for u in U]]
    rows = t.trace(3600, keys)
    path, n = short.rsplit(".", 1)
    hit = next((x for x in inputs(t) if x[0].endswith("/Main/" + path) and x[1] == n), None)
    lead = U[int(t.b.get(C("Stage/Lead"))) - 1]
    down = {"a": set(), "b": {lead}, "c": set(U)}[state]
    t.set({T.SIM(u, "Set/Fault"): 1 for u in down})
    if UNIT_LOST(short):
        down = down | {path.split("/")[1]}
    bad = {"nan": math.nan, "far": SENS.get(n), }.get(kind, 0.0)
    hurt = [] if hit is None else [(x[0], x[2]) for x in inputs(t) if (x[3] == hit[3] and x[1] in SENS if kind in ("nan", "far", "zero") else (x[0], x[2]) == (hit[0], hit[2])
                                                or kind == "both" and x[:2] == (hit[0], OKOF.get(n, "Ok_" + n)))]
    was = {}
    for p, d in hurt:                                       # the binding delivers the bad value from here on
        ins = t.b.b.inst[p]
        was[p] = was.get(p, ins.links); ins.links = [q for q in ins.links if q[0] != d]
        ins.ext[d] = bad
    t0 = rows[-1]["tp"]
    rows += t.trace(3 * 3600, keys)
    for p, links in was.items():
        t.b.b.inst[p].links = links
    t1 = rows[-1]["tp"]
    rows += t.trace(2 * 3600, keys)
    why = []
    late = [r for r in rows if r["tp"] >= t0 + 3600]
    gap = [(r["tp"], r[keys[0]] - r[keys[3]]) for r in late]                      # a curve that is not a number counts as low
    deep, long, a = min(x if math.isfinite(x) else -99 for _t, x in gap), 0.0, None
    for tp, x in gap:
        a = None if x >= -2 else tp if a is None else a
        long = max(long, 0 if a is None else (tp - a) / 60)
    if hit is None:
        return deep, long
    ref = good["abc"[len(down)]]
    if deep < min(-5, ref[0] - 1) or long > max(15, ref[1] + 5): why.append(f"supply {deep:.2f} K, {long:.0f} min below -2 K")
    x = min(r[keys[1]] for r in rows)
    if not x >= 20.5: why.append(f"T_in {x:.2f}")
    x = min(r[keys[2]] for r in rows)
    if not x >= 50: why.append(f"D1 {x:.1f}")
    kwh = {}
    for a, b in zip(rows, rows[1:]):
        net = b[keys[5]] + b[keys[6]] + b[keys[7]] - b[keys[8]] + b[keys[9]] + b[keys[10]]
        h = kwh.setdefault(int(b["tp"] // 3600), [0.0, False])
        h[0] += max(0.0, net) * (b["tp"] - a["tp"]) / 3600
        h[1] |= not b[keys[4]] < 0.5 and b["tp"] % 3600 >= 20
    over = [f"{6 + h}:{e:.1f}" for h, (e, x) in kwh.items() if e > 50.3 and not x]          # 0.3: the hour's edge is a cycle late
    if over: why.append("hour " + " ".join(over))
    if UNIT_LOST(short):
        c = keys[11 + U.index(path.split("/")[1])]
        on = sum(b["tp"] - a["tp"] for a, b in zip(rows, rows[1:]) if t0 + 80 < b["tp"] <= t1 and b[c] >= 0.5)
        if on: why.append(f"unit ran {on / 60:.0f} min without it")
    left = [f"{p.split('/', 3)[-1]}/{s}" for p, i in t.b.b.inst.items() for s, k in i.code.by_name.items()
            if k in i.code.public and not math.isfinite(i.v[k])]
    if left: why.append(f"{len(left)} signals not a number afterwards ({left[0]})")
    return why


# ---- scenes ------------------------------------------------------------------------------------------------------------
M, C, E, H = T.MOD, T.CTL, T.EN, T.HP
WX = f"{T.SITE}/Weather"
T1, TIN, SUP, CUR, DM, PK, D1 = (M("TankA/T1"), M("Bldg/T_In"), M("Bldg/T_Sup"), C("Curve/T_Curve"), C("Peak/DM"), C("Peak/Peak_N"),
                                 M("Sensors/D1"))
KEYS = [T1, TIN, SUP, CUR, DM, PK, D1, H("HP01", "Seq/Comp"), H("HP02", "Seq/Comp"), C("Stage/Lag")]


def scene(tout, hours=2.0, **k):
    t = T.T("S"); t.log = lambda s: None
    t.stage(tout=tout, **k); t.trace(hours * 3600, KEYS)
    return t


def lose(t, prog, *names, value=math.nan):
    """The inputs of one program get this value from here on."""
    ins = t.b.b.inst[f"{SRV}/{T.F}/Main/{prog}"]
    for n in names:
        d = ins.code.by_name["Inputs/" + n]
        ins.links = [q for q in ins.links if q[0] != d]; ins.ext[d] = value


def fail(t, *names):
    t.set({M(f"Set/{n}_Fail"): 1 for n in names if n != "T_Sup"})
    if "T_Sup" in names:
        lose(t, "Ctl", "T_Sup")


def restart(t):
    """The control programs start again as after a restart of the server: all but backup values gone, inputs 0 in the first cycle.
    The plant goes on."""
    done = 0
    for p, i in t.b.b.inst.items():
        if "/Main/" in p and p.endswith(CTRL) and not p.endswith("/Sim"):
            before = repr(i.st); text = open(os.path.join(T.HERE, AUT[p.split("/")[-1]]), encoding="latin-1").read()
            kept = {int(b) for b, f in re.findall(r"^#(\d+) .*?\[-?\d+,-?\d+,-?\d+,(\d+)\]", text, re.M) if int(f) & 4}
            old, i.st = i.st, i.code.new_state()
            i.st["p"] = dict(old["p"])
            for k in "dh":
                i.st[k].update({b: x for b, x in old[k].items() if b in kept})
            i.v = [0.0] * len(i.v)
            done += repr(i.st) != before
    assert done == 6, f"restart: the memories of {done} of 6 control programs changed"


AUT = {"HP": "HP.aut", "Tank": "Tank.aut", "Ctl": "Ctl.aut", "Energy": "Energy.aut"}


def supply_steady(tout):
    def f():
        t = scene(tout, energy=True); t.set({f"{T.PRICE}/Set/Test": 1}); t.trace(3600, KEYS)
        lose(t, "Ctl", "T_Sup")
        Y = C("Mix/Mix_Y")
        rows = t.trace(12 * 3600, KEYS + [Y])
        step = [abs(b[Y] - a[Y]) for a, b in zip(rows, rows[1:])]
        x, off = sum(step) / len(step), max(abs(q[SUP] - q[CUR]) for q in rows[len(rows) // 12:] if q[T1] > q[CUR] + 0.5)
        return x <= 0.3 and off <= 3, f"valve moves {x:.2f} % per cycle on average (at most 0.3), supply at most {off:.1f} K off the curve (3)"
    return f


def d1_meter():
    t = scene(-10, energy=True); fail(t, "D1")
    keys = KEYS + [E("Read/Bad")]
    x = sum(q[keys[-1]] >= 0.5 for q in t.trace(30 * 3600, keys))
    return x == 0, f"power reading called bad in {x} cycles of 30 h (0 wanted: the heater's own thermostat switches it)"


def unit_stop(u, name):
    """The protection itself: the unit has its demand all the time, so only the lost sensor can stop it."""
    def f():
        t = scene(-10, energy=True)
        on, dem = H(u, "Seq/Comp"), C(f"Stage/Dem_{u}")
        r = t.trace(3600, KEYS + [on, dem], stop=lambda q: q[on] >= 0.5 and q[dem] >= 0.5)[-1]
        lose(t, f"Units/{u}/HP", name)
        rows = t.trace(1800, KEYS + [on, dem])
        off = next((q["tp"] - r["tp"] for q in rows if q[on] < 0.5), None)
        had = r[on] >= 0.5 and all(q[dem] >= 0.5 for q in rows if off is None or q["tp"] - r["tp"] < off)
        return had and off is not None and off <= 90 and rows[-1][on] < 0.5, (f"unit stopped after {off} s (at most 90), demand there until "
                                                                              f"then: {'yes' if had else 'NO'}")
    return f


ALARM = [(f"Tanks/{k}/Tank", f"T{i}", f"Alarms/Sensor{i}") for k, n in (("TankA", 4), ("TankB", 2)) for i in range(1, n + 1)] + \
        [("Units/HP01/HP", n, "Alarms/Sensor") for n in ("T_Bi", "T_Bo", "T_Ci", "T_Co")] + \
        [("Ctl", "T_Out", "Alarms/Sensor_Out"), ("Ctl", "T_Sup", "Alarms/Sensor_Sup")] + \
        [("Energy", n, "Alarms/Meter") for n in ("P_Base", "P_PV", "Q_Peak", "P_Imm", "HP01_P_El", "HP02_P_El")]


def alarm(prog, name, al, value):
    def f():
        t = scene(-10, energy=True)
        al_ = f"{T.F}/Main/{prog}/{al}"
        ins = t.b.b.inst[f"{SRV}/{T.F}/Main/{prog}"]
        before, links = t.b.get(al_), ins.links
        lose(t, prog, name, value=value)
        t.trace(100, KEYS); on = t.b.get(al_)
        ins.links = links
        t.trace(300, KEYS); after = t.b.get(al_)
        return (before, on, after) == (0, 1, 0), f"alarm before {before:.0f}, 100 s after the loss {on:.0f}, 5 min after the return {after:.0f} (0, 1, 0)"
    return f


def supply_restart():
    t = scene(-10); lose(t, "Ctl", "T_Sup"); restart(t)
    x = min(q[TIN] for q in t.trace(24 * 3600, KEYS))
    return x >= 20.5, f"T_in at the lowest {x:.2f} degC in 24 h (at least 20.5)"


def supply_summer():
    t = scene(20, 6); lose(t, "Ctl", "T_Sup")
    t.set({f"{WX}/Ovr": 5, f"{WX}/Ovr_Rate": 2})
    x = min(q[TIN] for q in t.trace(36 * 3600, KEYS))
    return x >= 20.5, f"T_in at the lowest {x:.2f} degC in 36 h (at least 20.5)"


def hot(tout, units, names, top):
    def f():
        def run(names):
            t = scene(tout); fail(t, *names); t.set({T.SIM(u, "Set/Fault"): 1 for u in units})
            rows = t.trace(12 * 3600, KEYS)
            return max(q[T1] for q in rows), min(q[TIN] for q in rows)
        (x, y), (x0, y0) = run(names), run(())
        return x <= top and y >= min(20.5, y0 - 0.1), (f"top of tank A at most {x:.1f} degC (allowed {top}), T_in at the lowest "
                                                       f"{y:.2f} degC; with good sensors {x0:.1f} and {y0:.2f}")
    return f


def no_peak(tout, names):
    def f():
        t = scene(tout); fail(t, *names)
        rows = t.trace(12 * 3600, KEYS)
        x, y = max(q[PK] for q in rows), min(q[TIN] for q in rows)
        return x == 0 and y >= 20.5, f"both units healthy: {x:.0f} peak stages (0 wanted), top at most {max(q[T1] for q in rows):.1f} degC, T_in {y:.2f}"
    return f


def summer_dm():
    t = scene(20); fail(t, "B1"); a = min(q[DM] for q in t.trace(6 * 3600, KEYS))
    t.set({M("Set/B1_Fail"): 0, f"{WX}/Ovr": -5})
    x = max(q[PK] for q in t.trace(6 * 3600, KEYS))
    return a > -60 and x == 0, f"degree-minutes at the lowest {a:.0f} (above -60), then at -5 degC {x:.0f} peak stages (0 wanted)"


def restart_lag():
    bad, n_done, skipped = [], 0, []
    for tout in (0, 5, -5):
        for h in (2, 2.5, 3, 3.5):
            t = scene(tout, h)
            if t.b.get(C("Stage/Lag")):
                skipped.append(f"{tout} degC after {h} h"); continue
            n = t.b.get(C("Stage/Lag_N")); restart(t); n_done += 1
            t.trace(60, KEYS)
            if t.b.get(C("Stage/Lag_N")) != n:
                bad.append(f"{tout} degC after {h} h")
    return n_done > 0 and not bad, (f"restarted at {n_done} moments, lag called in the first minute after it: " + (", ".join(bad) or "never")
                                    + "; not restarted, the second unit was already called: " + (", ".join(skipped) or "none"))


def meter(prog_in, value):
    def f():
        t = T.T("S"); t.log = lambda s: None
        t.stage(base=16 * 3600, tout=-10, energy=True, tank_a=(45, 38), tank_b=57)
        t.set({f"{T.PRICE}/Set/Test": 1})
        P = [f"{T.SITE}/PV/P_Base", M("TankA/Q_Peak"), M("TankB/P_Imm"), T.SIM("HP01", "Model/P_El"), T.SIM("HP02", "Model/P_El")]
        keys = P + [E("Guard/Exc_Hour"), f"{T.SITE}/PV/P_PV"]
        t.trace(1800, keys)
        lose(t, "Energy", prog_in, value=value)
        t.set({f"{WX}/Ovr": -16})
        rows, kwh = t.trace(7.5 * 3600, keys), {}
        for a, b in zip(rows, rows[1:]):
            h = kwh.setdefault(int(b["tp"] // 3600), [0.0, False])
            h[0] += max(0.0, sum(b[k] for k in P) - b[keys[-1]]) * (b["tp"] - a["tp"]) / 3600
            h[1] |= b[keys[5]] >= 0.5 and b["tp"] % 3600 >= 20
        over = [e for e, x in kwh.values() if e > 50.3 and not x]
        return not over, f"{len(over)} hours over 50 kWh without an exception; highest hour {max(e for e, _x in kwh.values()):.1f} kWh"
    return f


def spf(name):
    def f():
        t = scene(-8, 6); a = t.b.get(H("HP01", "Count/SPF"))
        lose(t, "Units/HP01/HP", name); t.trace(12 * 3600, KEYS)
        x = t.b.get(H("HP01", "Count/SPF"))
        return abs(x - a) < 0.4, f"SPF {a:.2f} before, {x:.2f} after 12 h with the bad reading (within 0.4)"
    return f


U2 = ("HP01", "HP02")
ALL_A = ("B1", "B2", "B3", "B4")
SCENES = [*[(f"{u} loses {n}, demand stays", unit_stop(u, n)) for u in U2 for n in ("T_Bo", "T_Co")],
          *[(f"alarm of {p}.{n}, {'not a number' if v != v else 'far out'}", alarm(p, n, a, v)) for p, n, a in ALARM for v in (math.nan, 1e6)],
          ("supply sensor bad, controller restarted, -10 degC", supply_restart),
          ("supply sensor bad in summer, then 2 K/h down to +5 degC", supply_summer),
          *[(f"supply sensor bad, price day, {t:+d} degC", supply_steady(t)) for t in (0, 5, 10, 14)],
          ("D1 bad, immersion reading", d1_meter),
          ("B1 and supply sensor bad, one unit faulted, -10 degC", hot(-10, U2[:1], ("B1", "T_Sup"), 65)),
          *[(f"both units faulted, B1 bad, {t:+d} degC", hot(t, U2, ("B1",), 65)) for t in (-10, 0, 5, 8)],
          ("one unit faulted, B1 bad, -10 degC", hot(-10, U2[:1], ("B1",), 65)),
          *[(f"both units faulted, B1..B4 bad, {t:+d} degC", hot(t, U2, ALL_A, 65)) for t in (-10, 5)],
          *[(f"B1..B4 bad, {t:+d} degC", no_peak(t, ALL_A)) for t in (0, 5, 12)],
          ("B1 bad for 6 h in summer, repaired, then -5 degC", summer_dm),
          ("controller restarted, all sensors good", restart_lag),
          *[(f"evening of test 16, reading {n} {'not a number' if v != v else 'gone (0)'} from 16:30", meter(n, v))
            for n in ("Q_Peak", "HP01_P_El", "HP02_P_El", "P_Imm") for v in (math.nan, 0.0)],
          *[(f"COP sums, {n} of HP01 bad", spf(n)) for n in ("P_El", "M_C", "T_Ci")]]


def play(k):
    return SCENES[k][1]()


if __name__ == "__main__":
    J = jobs()
    with ProcessPoolExecutor() as ex:
        good = dict(zip("abc", ex.map(one, [("none.none", "good", b, None) for b in "abc"])))
        R = list(ex.map(one, [(*j, good) for j in J], chunksize=2))
        Z = [(n, *x) for (n, _f), x in zip(SCENES, ex.map(play, range(len(SCENES))))] if not PICK or "scenes" in PICK else []
    known = [bool(w) and j[1] == "gone" and any(q[0] == j[0] and q[1] == "both" for q in J) for j, w in zip(J, R)]
    out = [f"bench: Offline (autsim.py, not EBO), code {T.COMMIT}",
           f"good sensors: supply at the lowest {good['a'][0]:.2f} K, {good['a'][1]:.0f} min below -2 K (a, both units); "
           f"{good['b'][0]:.2f} K, {good['b'][1]:.0f} min (b, lead faulted); "
           f"{good['c'][0]:.2f} K, {good['c'][1]:.0f} min (both faulted)", ""]
    for j, w, k in zip(J, R, known):
        out.append(f"{'KNOWN' if k else 'FAIL ' if w else 'PASS '} {j[0]:28s} {j[1]:5s} {j[2]}  {'; '.join(w)}")
    if Z:
        out += ["", "scenes"] + [f"{'PASS ' if ok else 'FAIL '} {a}: {b}" for a, ok, b in Z]
    m = sum(known); n = sum(map(bool, R)) - m; z = sum(not x[1] for x in Z)
    out += ["", f"{len(J)} cases, {len({j[0] for j in J})} inputs: {len(J) - n - m} passed, {n} failed, {m} known limits",
            f"{len(Z)} scenes: {len(Z) - z} passed, {z} failed", f"sensors: {'FAILED' if n or z else 'PASSED'}"]
    print("\n".join(out))
    if not PICK:
        open(os.path.join(T.HERE, "results", "offline", "sensors.txt"), "w").write("\n".join(out) + "\n")
    sys.exit(bool(n or z))
