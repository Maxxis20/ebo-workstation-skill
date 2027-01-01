#!/usr/bin/env python3
"""loop_events.py - real events on the two valve loops of Room.aut beside two plain PI laws, offline.

    python3 loop_events.py [Room.aut]     table on the screen (kept in results/loop-events.txt), about 1 minute

Both loops in automatic, set values 21 and 24 degC, rooms with a time constant of 300 s to 24 h. Beside the program its twin: the
same room under two plain laws, u = G*e + I, I within 0..100 and not raised at 100 %, no release rule, no opening rate, no changeover wait;
a heating valve open more than 0.5 % shuts the cooling valve, as in the program. The twin starts from the same place.
Events: `sun` 4 h of 1000 W on a heated room (outdoor 0 degC); `change` 4 h of 3000 W, heating to cooling and back;
`fault` 30 min of a dead temperature sensor (the twin sees the true value); `restart` all memories of the program lost (the twin keeps its own).
Checked in every case: never both valves open; a valve never opens faster than 2 % per s (a fault position excepted); a shut valve opens only
when the other one has been shut for the whole wait (120 s here, the default of Room/Set/Change_Wait); in the last hour of 24 h the valve swings no more than 2 % further than the twin's.
"Warm" and "cold" are the largest differences program - twin of the room temperature, each with its sign.
Program and model run in ../heatpump/autsim.py, an offline interpreter: NOT EBO, nothing here ran on a server.
"""
import sys
import slow_room as S
from slow_room import Instance, CLK, pins, GAIN, TI

EVENTS = {"sun": (0, 1000.0, 14400), "change": (0, 3000.0, 14400), "fault": (0, 0.0, 1800), "restart": (0, 0.0, 1)}   # outdoor, W, s
AFTER = 86400


def run(code, sim, event, plain, load, wait=None):
    """`wait`: written to Room/Set/Change_Wait (s); None leaves the program's own"""
    outdoor, watt, dur = EVENTS[event]
    pc, ps = pins(code), pins(sim)
    c, m = Instance(code, "Room"), Instance(sim, "Sim")
    for k, v in dict(PIR=1, Sched=1, AHU_Run=1, T_Sup=18, P_Duct=80).items():
        c.ext[pc[k]] = float(v)
    for k, v in dict(T_Sup=18, P_Duct=80, RH_Base=30, CO2_Out=420, OT=outdoor).items():
        m.ext[ps[k]] = float(v)
    if wait is not None:
        c.set("Set/Change_Wait", wait)
    hv, cv, ih, ic, out = 0.0, 0.0, load, 0.0, []
    for k in range(-14400, dur + AFTER):
        now = 0 <= k < dur
        for n in ("T", "RH", "CO2", "Flow", "Damper"):
            c.ext[pc[n]] = m.get("Model/" + n)
        if event == "fault" and now:
            c.ext[pc["T"]] = -40.0
        m.set("Test/Gain_W", watt if now else 0.0)
        if event == "restart" and k == 0 and not plain:
            old, c = c, Instance(code, "Room"); c.ext.update(old.ext)
            if wait is not None:
                c.set("Set/Change_Wait", wait)                 # an operator value: kept over a restart
        by_hand = k < -10800
        if plain and not by_hand:                              # the airflow the program asks for follows the twin's valves
            c.set("Set/HV_Man", hv); c.set("Set/CV_Man", cv)
        else:
            c.set("Set/HV_Man", load if by_hand else -1.0); c.set("Set/CV_Man", -1.0)
        code.step(c.v, c.st, c.ext, CLK)
        if plain and not by_hand:
            t = m.get("Model/T"); eh, ec = 21 - t, t - 24
            if not (eh > 0 and GAIN * eh + ih >= 100):
                ih = min(max(ih + GAIN * eh / TI, 0), 100)
            if not (ec > 0 and GAIN * ec + ic >= 100):
                ic = min(max(ic + GAIN * ec / TI, 0), 100)
            hv = min(max(GAIN * eh + ih, 0), 100)
            cv = 0.0 if hv > 0.5 else min(max(GAIN * ec + ic, 0), 100)
        else:
            hv, cv = c.get("Ctrl/HV_Cmd"), c.get("Ctrl/CV_Cmd")
        m.ext[ps["HV"]], m.ext[ps["CV"]], m.ext[ps["VAV_SP"]] = hv, cv, c.get(S.VAV)
        sim.step(m.v, m.st, m.ext, CLK)
        if k >= -1:
            out.append((hv, cv, m.get("Model/T_Room")))
    return out


def judge(p, q, event, wait=120):
    bad, dur = [], EVENTS[event][2]
    if any(a[0] > 0.5 and a[1] > 0.5 for a in p):
        bad.append("both open")
    last = [-999, -999]
    for i in range(1, len(p)):
        for s in (0, 1):
            step, faulty = p[i][s] - p[i - 1][s], event == "fault" and i <= dur + 1
            if step > 2.01 and not (faulty and s == 0):
                bad.append(f"opens by {step:.1f} %")
            if p[i - 1][s] <= 0.5 < p[i][s] and i - last[1 - s] < wait and not faulty:
                bad.append(f"changeover after {i - last[1 - s]} s")
            if p[i][s] > 0.5:
                last[s] = i
    for s in (0, 1):
        sw = [max(a[s] for a in o[-3600:]) - min(a[s] for a in o[-3600:]) for o in (p, q)]
        if sw[0] > sw[1] + 2:
            bad.append(f"swings {sw[0]:.0f} %, twin {sw[1]:.0f} %")
    return sorted(set(bad))


def one(a):
    aut, tau, event = a
    code, sim = S.Code(aut), S.model(tau)
    p, q = (run(code, sim, event, pl, 42.0) for pl in (0, 1))
    d = [x[2] - y[2] for x, y in zip(p, q)]
    return tau, event, max(d), min(d), [(min(a[2] for a in o), max(a[2] for a in o)) for o in (p, q)], judge(p, q, event)


if __name__ == "__main__":
    import os
    from multiprocessing import Pool
    aut = sys.argv[1] if len(sys.argv) > 1 else os.path.join(S.HERE, "Room.aut")
    print("Real events on both valve loops beside a twin under the plain law. Offline interpreter with the plant model, not EBO.")
    print("time constant s  event     warm K  cold K   room degC program   twin             verdict")
    n = 0
    with Pool() as pool:
        for tau, ev, hi, lo, (a, b), bad in pool.imap(one, [(aut, t, e) for t in (300, 900, 1800, 3600, 86400) for e in EVENTS]):
            n += bool(bad)
            print(f"{tau:15d}  {ev:8s}  {hi:+5.2f}   {lo:+5.2f}   {a[0]:5.2f} .. {a[1]:5.2f}   {b[0]:5.2f} .. {b[1]:5.2f}   "
                  f"{'FAIL: ' + '; '.join(bad[:4]) if bad else 'pass'}", flush=True)
    print(f"{n} cases fail")
