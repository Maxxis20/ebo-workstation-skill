#!/usr/bin/env python3
"""make_tank.py - the TANK type: one Function Block program for a stratified tank of up to 4 layers (copies:
Tank A with 4 layers B1..B4, Tank B with 2 layers D1, D2; Set/N = layers in use, the rest ignored).

Per layer: the temperature passed on, sensor fault (not inside 2..110 degC, bad status from the I/O point, or a
step above 5 K per plant minute, shown for 120 s), OK flag. The range is written as "not inside": a value that is not a
number fails it too, and a binding that is gone (it reads 0) is below 2. Energy above 20 degC in kWh over the valid layers
(scaled up to all N layers), charge state in % of the tank at T_Full. Alarm per sensor.
"""
import json, os
from hplib import P, HERE, public, num


def tank():
    t = P("TANK")
    I, S, L = "Inputs", "Set", "Layers"
    t.use_warp(t.ri("Warp", I), I)
    temps = [t.ri(f"T{i}", I, "degC") for i in range(1, 5)]
    bad = [t.bi(f"St{i}", I) for i in range(1, 5)]                   # 1 = the I/O point reports a bad status
    n = t.pvi("N", 4, S)
    mass, tfull = t.pvr("M_Layer", 1000, S, "kg"), t.pvr("T_Full", 55, S, "degC")
    lo, hi = t.pvr("T_Lo", 2, S, "degC"), t.pvr("T_Hi", 110, S, "degC")
    smax, shold = t.pvr("Step_Max", 5, S, "K"), t.pvr("Step_Hold", 120, S, "s")
    ready = t.on_delay(t.xb("A>=0", {"A": n}, "", L, public=False), 30, "Ready", L)   # 30 plant s after a start
    oks, vals = [], []
    for i in range(1, 5):
        T = temps[i - 1]
        prev = t.prev(T, 0, L)
        jump = t.xb("s&ABS(A-B)>C*D/60+0.5", {"A": T, "B": prev, "C": smax, "D": t.dt, "s": ready}, "", L, public=False)
        held = t.since(jump, "", L, public=False)
        fault = t.xb(f"A>={i}&!(!s&B>=C&B<=D&E>=F)", {"A": n, "B": T, "C": lo, "D": hi, "E": held, "F": shold, "s": bad[i - 1]},
                     f"Fault{i}", L)
        ok = t.xb(f"A>={i}&!s", {"A": n, "s": fault}, f"Ok{i}", L)
        oks.append(ok)
        vals.append(t.xr("s?(A-20)*B*4.19/3600:0", {"A": T, "B": mass, "s": ok}, "", L, public=False))
        t.p.alarm(f"Sensor{i}", fault, f"Tank sensor {i} fault (range, status or step): substitute in use",
                  priority=2, module="Alarms")
    E = "Energy"
    nv = t.xr("(p?1:0)+(q?1:0)+(r?1:0)+(s?1:0)", dict(zip("pqrs", oks)), "N_Valid", E)
    t.xr("A-B", {"A": n, "B": nv}, "N_Fault", E)
    raw = t.tree(vals, "+", E)
    e = t.xr("B>0?A*C/B:0", {"A": raw, "B": nv, "C": n}, "E_kWh", E, "kWh")
    t.xr("B>0?A/(B*C*4.19*(D-20)/3600)*100:0", {"A": e, "B": n, "C": mass, "D": tfull}, "Charge_Pct", E, "%")
    return t


def build(out=HERE):
    progs = {"Tank": tank()}
    for nme, p in progs.items():
        p.save(os.path.join(out, nme + ".aut"))
    return progs


if __name__ == "__main__":
    progs = build()
    json.dump({n: public(p) for n, p in progs.items()}, open(os.path.join(HERE, "tank_io.json"), "w"), indent=0)
    for n, p in progs.items():
        st = p.p.stats()
        print(f"{n}.aut: {st['blocks']} blocks, {st['public']} public, modules {', '.join(st['modules'])}")
