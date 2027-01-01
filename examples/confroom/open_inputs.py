#!/usr/bin/env python3
"""open_inputs.py - which program inputs no binding feeds, and what a value written there does. Offline (../heatpump/autsim.py), NOT EBO.

    python3 open_inputs.py        table on the screen (kept in results/open-inputs.txt)

An input without a binding would keep the last value written to it (not tried on a server). 1. Every input of Room.aut, RoomSim.aut and Floor.aut, in all rooms, against the list
of make_binds.py. 2. A room runs 2 h through heating, dead band and cooling, twice: open inputs at 0, and at 1 for the whole time. Every signal that differs is
named; the two valve commands and the airflow set value must not. Each part has a check of its own: one binding taken away must be found, and a 1 on an input
that does act (`T_St`) must move a valve."""
import json, os, re, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "heatpump"))
from autsim import Code, Instance                                # noqa: E402
from wrong_value import INPUTS                                   # noqa: E402

cfg = json.load(open(os.path.join(HERE, "floor.json")))
FL, ROOMS = cfg["cfg"]["floor"], cfg["rooms"]
BINDS = [tuple(x) for x in json.loads(subprocess.run([sys.executable, os.path.join(HERE, "make_binds.py")], capture_output=True, text=True, check=True).stdout)]
CODE = {n: Code(os.path.join(HERE, f"{n}.aut")) for n in ("Room", "RoomSim", "Floor")}
MUST = ("Ctrl/HV_Cmd", "Ctrl/CV_Cmd", "Air/VAV_Cmd")


def open_inputs(binds):
    fed = {f"{o}/{p}" for o, p, _ in binds}
    where = [("Room", f"{FL}/{r}/Room") for r in ROOMS] + [("RoomSim", f"{FL}/{r}/Sim") for r in ROOMS] + [("Floor", f"{FL}/Floor")]
    every = [(prog, base, CODE[prog].name[i]) for prog, base in where for i in CODE[prog].inputs]
    return len(every), [f"{b}/{n}" for _, b, n in every if f"{b}/{n}" not in fed]


def run(written):
    room = Instance(CODE["Room"], "Room"); c = CODE["Room"]
    clk = dict.fromkeys(("HOUR", "MINUTE", "SECOND", "WDAY", "DATE", "MONTH"), 0.0); clk["TCYC"] = 1.0
    pin = {c.name[i].split("/")[-1]: i for i in c.inputs}
    for n, v in {**INPUTS, **written}.items():
        room.ext[pin[n]] = float(v)
    names = [n for n in c.name if n and "/" in n and not n.startswith("Inputs/")] if isinstance(c.name, list) else \
            [n for n in c.name.values() if n and "/" in n and not n.startswith("Inputs/")]
    out = []
    for t in range(7200):
        room.ext[pin["T"]] = 19.5 + 6.0 * t / 7200                # below the heating set value (21) to above the cooling set value (24)
        c.step(room.v, room.st, room.ext, clk)
        out.append({n: room.get(n) for n in names} if t % 10 == 0 else None)
    return [x for x in out if x]


def differ(a, b):
    return sorted({n for x, y in zip(a, b) for n in x if x[n] != y[n]})


if __name__ == "__main__":
    bad = 0

    def row(ok, text):
        global bad
        bad += not ok; print(f"{'pass' if ok else 'FAIL'}  {text}")
    n, op = open_inputs(BINDS)
    kinds = sorted({re.sub(rf"^{FL}/[^/]+/", "", x) for x in op})
    print(f"{n} inputs of {2 * len(ROOMS) + 1} programs, {len(op)} without a binding: {', '.join(kinds)} ({len(op) // max(1, len(kinds))} of each)")
    row(kinds == ["Room/Inputs/CV_Fault", "Room/Inputs/HV_Fault"], "only the two valve faults are open (bindings `none` in floor.json)")
    cut = next(x for x in BINDS if x[:2] == (f"{FL}/{ROOMS[0]}/Room/Inputs", "Flow"))
    row(open_inputs([x for x in BINDS if x != cut])[1].count(f"{FL}/{ROOMS[0]}/Room/Inputs/Flow") == 1, "check: a binding taken away is found")
    base = run({})
    row(max(x[MUST[0]] for x in base) > 5 and max(x[MUST[1]] for x in base) > 5, f"check: both valves are used in the 2 h (highest {max(x[MUST[0]] for x in base):.0f} and {max(x[MUST[1]] for x in base):.0f} %)")
    for name in ("HV_Fault", "CV_Fault"):
        d = differ(base, run({name: 1}))
        row(d and not set(d) & set(MUST), f"{name} = 1 for 2 h: valves and airflow set value unchanged; changed: {', '.join(d) or 'nothing'}")
    d = differ(base, run({"T_St": 1}))
    row(bool(set(d) & set(MUST)), f"check: T_St = 1 does move {', '.join(sorted(set(d) & set(MUST))) or 'nothing'}")
    print("fail", bad)
