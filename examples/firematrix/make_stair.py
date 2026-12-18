#!/usr/bin/env python3
"""make_stair.py - stretch: stair pressurisation, ONE program type per stair and its plant model (stairs.json).

    Stair.aut      control: while its fan is commanded (the stair fan's Effect, Out/Cmd) a PI on the fan speed holds
                   the stair at 45 Pa across the closed doors; a door contact steps the speed +40 % at once, ahead of
                   the PI, and the PI is held while the door is open (no wind-up: when the door closes the PI goes
                   on from where it was, without the 80 Pa a wound-up 100 % would give); above 60 Pa (door force)
                   the speed is cut by 2 % per Pa over. Alarms: overpressure (> 60 Pa for 5 s), pressure low
                   (< 30 Pa for 60 s with the doors closed).
    StairSim.aut   model: p = 80 Pa x (speed / 100)^2, / 8 with a door open, first order 3 s, only while the fan's
                   run feedback is on; test input Test/Door_Open (the door contact of the bench).
    stair_io.json  public signals.

Copies: Stairs/<id>/Stair and Stairs/<id>/Sim, one per entry of stairs.json (instances.json, clone.py).
"""
import json, os
from firelib import P, HERE, load, public

ST = load("stairs.json"); SET, MOD = ST["set"], ST["model"]


def stair():
    s = P("STAIR_PRESS")
    I, S, C, A = "Inputs", "Set", "Ctrl", "Alarms"
    run, dp, door = s.bi("Run", I), s.ri("DP", I, "Pa"), s.bi("Door", I)
    sp, mx = s.pvr("SP", SET["sp_pa"], S, "Pa"), s.pvr("P_Max", SET["max_pa"], S, "Pa")
    step, start = s.pvr("Door_Step", SET["door_step_pct"], S, "%"), s.pvr("Start", SET["start_pct"], S, "%")
    g, ti, og = s.pvr("Gain", SET["gain"], S), s.pvr("Ti", SET["ti_s"], S, "s"), s.pvr("Over_Gain", SET["over_gain"], S)
    lo = s.pvr("Low_Alarm", SET["alarm_low_pa"], S, "Pa")
    # velocity PI in expressions (an EBO PIDA wants TSg from its own output; skill findings): it starts from its
    # own value of the cycle before, holds while a door is open, and sits at Start while the fan is off
    err = s.xr("B-A", {"A": dp, "B": sp}, "", C, public=False)
    eprev = s.blk("DELR", "", [0], module=C, public=False)
    s.p.wire(err, eprev)
    last = s.blk("DELR", "", [SET["start_pct"]], module=C, public=False)
    q = s.xr("P+G*(E-F)+G*D*E/(T>D?T:D)", {"P": last, "G": g, "E": err, "F": eprev, "D": s.tcyc(C), "T": ti},
             "", C, public=False)
    pid = s.xr("r?(u?P:(Q>100?100:(Q<0?0:Q))):B", {"r": run, "u": door, "P": last, "Q": q, "B": start}, "PI", C, "%")
    s.p.wire(pid, last)
    over = s.xr("A>B?C*(A-B):0", {"A": dp, "B": mx, "C": og}, "Over_Cut", C, "%")
    raw = s.xr("s?A+(t?B:0)-C:0", {"A": pid, "B": step, "C": over, "s": run, "t": door}, "", C, public=False)
    s.xr("A>100?100:(A<0?0:A)", {"A": raw}, "Speed", C, "%")
    s.xb("s&t", {"s": run, "t": door}, "Door_Step_On", C)
    hi = s.on_delay(s.xb("A>B", {"A": dp, "B": mx}, "", A, public=False), SET["over_alarm_s"], "Over", A)
    low = s.on_delay(s.xb("s&!t&A<B", {"s": run, "t": door, "A": dp, "B": lo}, "", A, public=False), SET["alarm_s"],
                     "Low", A)
    s.p.alarm("Overpressure", hi, "Stair overpressure: door force too high", priority=2, module=A)
    s.p.alarm("Pressure_Low", low, "Stair pressurisation low with the doors closed", priority=2, module=A)
    return s


def sim():
    m = P("STAIR_SIM")
    I, S, T, M = "Inputs", "Set", "Test", "Model"
    spd, fb = m.ri("Speed", I, "%"), m.ri("Fan_Fb", I)
    pf, dv, tau = m.pvr("P_Full", MOD["p_full_pa"], S, "Pa"), m.pvr("Door_Div", MOD["door_div"], S), m.pvr("Tau", MOD["tau_s"], S, "s")
    door = m.pvb("Door_Open", 0, T)
    tgt = m.xr("A>0.5?C*B*B/10000/(u?D:1):0", {"A": fb, "B": spd, "C": pf, "D": dv, "u": door}, "P_Target", M, "Pa")
    prev = m.blk("DELR", "", [0], module=M, public=False)
    p = m.xr("B+(A-B)*C/(D>C?D:C)", {"A": tgt, "B": prev, "C": m.tcyc(M), "D": tau}, "DP", M, "Pa")
    m.p.wire(p, prev)
    m.xb("u", {"u": door}, "Door", M)
    return m


def build(out=HERE):
    progs = {"Stair": stair(), "StairSim": sim()}
    for n, p in progs.items():
        p.save(os.path.join(out, n + ".aut"))
    return progs


if __name__ == "__main__":
    progs = build()
    json.dump({n: public(p) for n, p in progs.items()}, open(os.path.join(HERE, "stair_io.json"), "w"), indent=0)
    for n, p in progs.items():
        st = p.p.stats()
        print(f"{n}.aut: {st['blocks']} blocks, {st['public']} public, modules {', '.join(st['modules'])}")
