#!/usr/bin/env python3
"""slow_room.py - the valve loops of Room.aut in rooms slower than the example's model, beside the plain PI law, offline.

    python3 slow_room.py        two tables on the screen (kept in results/slow-room.txt), about 1 minute

The room model has a time constant of 300 s. Here that one number of RoomSim.aut is set to 300 to 7200 s, everything else as it is (sensor
dither, 60 s valve lag). Beside the program the plain law with the same gain and Ti: u = P + I, clamped 0..100, no
integration further into a limit, no release rule, integral kept through hand operation and restart. In the plain run the
program gets the plain law's valve as its manual value, because the airflow it asks for depends on its valve.
A: nothing happens for 24 h after a cold start; what valve and room do in the last 4 h. One case also after 72 h.
B: heating from a settled loop, then 100 % by hand, an hour of standby (set value 2 K lower) or a restart (every memory of
the program at its start value). "Cold by" is the largest shortfall in the 4 h after it.
Program and model run in ../heatpump/autsim.py, an offline interpreter: NOT EBO, nothing here ran on a server.
"""
import os, re, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "heatpump"))
from autsim import Code, Instance                             # noqa: E402

GAIN, TI = 20.0, 300.0                                        # the defaults of Room/Set/Gain and Ti
CLK = dict.fromkeys(("HOUR", "MINUTE", "SECOND", "WDAY", "DATE", "MONTH"), 1.0); CLK["TCYC"] = 1.0
SIDES = {"heating": ("HV", 21.0, 1, 5, 0), "cooling": ("CV", 24.0, -1, 24, 1000)}  # valve, set value, sign, outdoor, heat W
C = Code(os.path.join(HERE, "Room.aut"))
VAV = next(n for n in C.by_name if n.split("/")[-1] == "VAV_Cmd")


def pins(code):
    return {code.name[i].split("/")[-1]: i for i in code.inputs}


def model(tau):
    """RoomSim.aut with another time constant of the room temperature: the lag just before the signal T_Room"""
    text = open(os.path.join(HERE, "RoomSim.aut"), encoding="latin-1", newline="").read()
    text, n = re.subn(r'(\(A-B\)\*C/)300(\}\r?\n#\d+ "Model\\T_Room")', lambda m: f"{m[1]}{tau}{m[2]}", text)
    if n != 1:
        raise SystemExit("the lag of T_Room was not found in RoomSim.aut")
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "RoomSim.aut")
        with open(f, "w", encoding="latin-1", newline="") as h:
            h.write(text)
        return Code(f)


def run(S, side, plain, warm, event=None, dur=0, load=None, after=14400):
    """`warm` s of warm-up (from `load`: by hand at that value, the last 1800 s in auto), the event, then `after` s kept"""
    valve, sp, s, outdoor, heat = SIDES[side]
    pc, ps = pins(C), pins(S)
    c, m, out, before = Instance(C, "Room"), Instance(S, "Sim"), [], None
    for k, v in dict(PIR=1, Sched=1, AHU_Run=1, T_Sup=18, P_Duct=80).items():
        c.ext[pc[k]] = float(v)
    for k, v in dict(T_Sup=18, P_Duct=80, RH_Base=30, CO2_Out=420, OT=outdoor).items():
        m.ext[ps[k]] = float(v)
    m.set("Test/Gain_W", float(heat))
    integral, y = load or 0.0, 0.0
    for k in range(-warm - dur, after):
        for n in ("T", "RH", "CO2", "Flow", "Damper"):
            c.ext[pc[n]] = m.get("Model/" + n)
        now = -dur <= k < 0
        man = load if load is not None and k < -dur - 1800 else 100.0 if event == "hand" and now else -1.0
        standby = event == "standby" and now
        c.set(f"Set/{valve}_Man", man); c.set("Set/Mode_Ovr", 2.0 if standby else 0.0)
        if k == 0 and event == "restart":
            old, c = c, Instance(C, "Room"); c.ext.update(old.ext)
        if plain and man < 0:            # the program follows the plain law's valve: the airflow it asks for depends on it
            c.set(f"Set/{valve}_Man", y)
        C.step(c.v, c.st, c.ext, CLK)
        y, t = c.get(f"Ctrl/{valve}_Cmd"), m.get("Model/T")
        if plain and man < 0:
            e = s * (sp - (2 * s if standby else 0) - t); u = GAIN * e + integral
            if 0 <= u <= 100 or (u > 100 and e < 0) or (u < 0 and e > 0):
                integral += GAIN * e / TI
            y = min(max(GAIN * e + integral, 0.0), 100.0)
        if k == -dur - 1:
            before = y
        m.ext[ps["HV"]] = y if valve == "HV" else c.get("Ctrl/HV_Cmd")
        m.ext[ps["CV"]] = y if valve == "CV" else 0.0
        m.ext[ps["VAV_SP"]] = c.get(VAV)
        S.step(m.v, m.st, m.ext, CLK)
        if k >= 0:
            out.append((y, m.get("Model/T_Room")))
    return before, out


if __name__ == "__main__":
    print("Valve loops in rooms of other speed. Offline interpreter with the plant model, not EBO.")
    print("A. No event, cold start: last 4 h of 24 h")
    print("side     time constant s  law      valve %          room degC")
    for side in SIDES:
        for tau in (300, 900, 1800, 3600, 7200):
            S = model(tau)
            for plain in (0, 1):
                o = run(S, side, plain, 72000)[1]
                v, t = [x[0] for x in o], [x[1] for x in o]
                print(f"{side}  {tau:15d}  {'plain  ' if plain else 'program'}  {min(v):5.1f} .. {max(v):5.1f}   "
                      f"{min(t):6.2f} .. {max(t):6.2f}", flush=True)
    o = run(model(1800), "heating", 0, 244800)[1]
    v, t = [x[0] for x in o], [x[1] for x in o]
    print(f"heating             1800  program  {min(v):5.1f} .. {max(v):5.1f}   {min(t):6.2f} .. {max(t):6.2f}   last 4 h of 72 h")
    print("B. Heating, set value 21 degC, from a settled loop, the 4 h after the event")
    print("time constant s  event         before %  valve > 10 % off the plain law, s  shut s  cold by K, program / plain")
    for tau in (300, 1800, 3600):
        S = model(tau); o = run(S, "heating", 1, 72000)[1]
        load = sum(x[0] for x in o[-3600:]) / 3600
        for name, event, dur in (("none", None, 0), ("hand 60 s", "hand", 60), ("hand 180 s", "hand", 180),
                                 ("hand 600 s", "hand", 600), ("standby 1 h", "standby", 3600), ("restart", "restart", 0)):
            (before, a), (_, b) = (run(S, "heating", p, 30000, event, dur, load) for p in (0, 1))
            off = sum(abs(x[0] - y[0]) > 10 for x, y in zip(a, b))
            print(f"{tau:15d}  {name:12s}  {before:8.1f}  {off:34d}  {sum(x[0] < 0.5 for x in a):6d}  "
                  f"{21 - min(x[1] for x in a):17.2f} / {21 - min(x[1] for x in b):.2f}", flush=True)
