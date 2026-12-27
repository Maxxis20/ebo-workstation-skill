#!/usr/bin/env python3
"""wrong_supply.py - one wrong supply temperature and the heating valve TV1, with the plant model answering, offline.

    python3 wrong_supply.py [Sub.aut]      table on the screen (kept in results/offline/wrong-supply.txt)

Sub.aut and SubSim.aut in ../heatpump/autsim.py, an offline interpreter: NOT EBO, nothing here ran on a server. Outdoor -5 degC, settled.
Then the supply sensor reads ONE value for 1 or 2 cycles of 1 s. Beside it an undisturbed twin. "reset": HL_Reset for 2 s, 60 s after it, if the
high limit has latched. "restart": the program starts with empty memories and the wrong value falls on second 60; its twin restarts too.
Second table: how long a reading above the limit must stand until the limit trips.
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "heatpump"))
from autsim import Code, Instance                             # noqa: E402
CLK = dict.fromkeys(("HOUR", "MINUTE", "SECOND", "WDAY", "DATE", "MONTH"), 1.0); CLK["TCYC"] = 1.0
C = Code(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "Sub.aut")); S = Code(os.path.join(HERE, "SubSim.aut"))
PC, PS = ({x.name[i].split("/")[-1]: i for i in x.inputs} for x in (C, S))
TO_SIM = dict(TV1="TV1/TV1_Cmd", TV2="DHW/TV2_Cmd", P1="TV1/P1_Cmd", P2="DHW/P2_Cmd")
TO_CTL = {k: "Model/" + k for k in "TS TR TRP TDHW Main_M DHW_M R_AN R_AS R_BN R_BS R_CN R_CS".split()}


def run(value, n, event, after=3600, warm=30000):
    c, s, out = Instance(C, "ctl"), Instance(S, "sim"), []

    def inputs(x, pins, d):
        for k, v in d.items():
            x.ext[pins[k]] = float(v)
    ctl_in = dict(OT=-5, Hour=12, WDay=2, Day_Num=1, Month_Num=1, Hour_Num=1, Warp=1)
    inputs(c, PC, ctl_in); inputs(s, PS, dict(Warp=1, T_A11=21, F_A11=2, H_A11=1))
    trips = 0
    for k in range(-warm, after):
        if event == "restart" and k == -60:
            c = Instance(C, "ctl"); inputs(c, PC, ctl_in)
        inputs(c, PC, {a: s.get(b) for a, b in TO_CTL.items()})
        if 0 <= k < n:
            c.ext[PC["TS"]] = float(value)
        if event == "reset":
            c.set("TV1/HL_Reset", 1.0 if trips and 60 <= k < 62 else 0.0)
        C.step(c.v, c.st, c.ext, CLK)
        inputs(s, PS, {a: c.get(b) for a, b in TO_SIM.items()})
        S.step(s.v, s.st, s.ext, CLK)
        if k >= 0:
            trips = trips or c.get("TV1/HL_Trip")
            out.append((c.get("TV1/TV1_Cmd"), s.get("Model/TS_True"), c.get("TV1/HL_Trip")))
    return out


def trip_after(value):
    for n in range(1, 31):
        if any(r[2] for r in run(value, n, "", 40, 3000)):
            return n


if __name__ == "__main__":
    print("One wrong supply temperature, beside an undisturbed twin. Offline interpreter with the plant model, not EBO.")
    print("event    reads  cycles  latched  before %  valve off %, low .. high   > 1 % for s  > 10 % for s  supply off K, low .. high")
    for event in ("", "reset", "restart"):
        twin = run(0, 0, event)
        for value in (0, 20, 60, 70, 74, 90, 119):
            for n in (1, 2):
                r = run(value, n, event); d = [a[0] - b[0] for a, b in zip(r, twin)]; t = [a[1] - b[1] for a, b in zip(r, twin)]
                print(f"{event or '-':7s}  {value:5d}  {n:6d}  {'yes' if any(x[2] for x in r) else 'no ':7s}  {twin[0][0]:8.1f}  {min(d):+8.1f} .. {max(d):+6.1f}        "
                      f"{sum(abs(x) > 1 for x in d):11d}  {sum(abs(x) > 10 for x in d):12d}  {min(t):+8.1f} .. {max(t):+5.1f}", flush=True)
    print("\ncycles of 1 s a reading above 75 degC must stand to trip:", {v: trip_after(v) for v in (76, 90, 119, 121, 150)}, "(None: not within 30)")
