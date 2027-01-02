#!/usr/bin/env python3
"""fan_start.py - how the extract fan comes up after a restart, a stop and a sensor fault, judged from its first second, offline.

    python3 fan_start.py [folder with Fan.aut]      table on the screen (kept in results/offline/fan-start.txt)

Fan.aut and the fan model in ../heatpump/autsim.py, an offline interpreter: NOT EBO. loop_check.py judges a restart on its last 10 minutes only;
this test judges every second of the 30 minutes that follow. Beside it a plain PI law on the same model, u = G*e + I clamped to 20..100 %, I not integrated
further into a limit. It loses its memory together with the program and starts from the same output (I = output - G*e), so it is no step either.
"off" = program - plain law, lowest .. highest. A case fails when the fan is more than 1 % off for more than 5 s, or more than 2 % once, on either side,
or the duct pressure more than 2 Pa off.

The program waits for three good readings in a row after a restart and a sensor fault, a law in a book does not. So there are two tables: the plain law begins at once
(what the wait costs, every second of it) and the plain law begins on the third reading too, from the same output (whether the loop itself is right). The second one
says nothing about the cost of the wait: read both.
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "heatpump"))
from autsim import Code, Instance                             # noqa: E402
CLK = dict.fromkeys(("HOUR", "MINUTE", "SECOND", "WDAY", "DATE", "MONTH"), 1.0); CLK["TCYC"] = 1.0
G, TI, LO, HI = 0.2, 20, 20, 100
MODE = {70: 1, 120: 2, 160: 3}                                 # set value, Pa -> Mode_Ovr


def run(C, S, sp, event, plain, after=1800, wait=0):
    """-> [(fan command, duct pressure)] from the event's end on"""
    pc, ps = ({x.name[i].split("/")[-1]: i for i in x.inputs} for x in (C, S))

    def new():
        x = Instance(C, "Fan")
        x.ext[pc["Hour"]], x.ext[pc["Warp"]] = 12.0, 1.0
        x.set("Set/Mode_Ovr", MODE[sp])
        return x
    c, s, out, I, u = new(), Instance(S, "FanSim"), [], None, 0.0
    for k in range(-1800, after):
        p = s.get("Model/P")
        if k == 0 and event == "restart":
            c, I, u = new(), None, 0.0
        if event == "stopped 5 min":
            c.set("Set/Mode_Ovr", 4 if -300 <= k < 0 else MODE[sp])
        c.ext[pc["P"]] = -100.0 if event == "sensor lost 5 min" and -300 <= k < 0 else p
        C.step(c.v, c.st, c.ext, CLK)
        cmd, on = c.get("Ctrl/Speed_Cmd"), c.get("Ctrl/Run_Cmd")
        if plain and k >= (wait if event != "stopped 5 min" else 0):
            e = c.get("Ctrl/SP_Act") - p
            if I is None:
                I = min(max(u, LO), HI) - G * e                 # start: from the output there is, at least the minimum
            else:
                J = I + G * e / TI
                I = I if (J > I and G * e + I >= HI) or (J < I and G * e + I <= LO) else J
            cmd = min(max(G * e + I, LO), HI)
        else:
            u = cmd
        s.ext[ps["Speed"]], s.ext[ps["Run"]] = cmd, on
        S.step(s.v, s.st, s.ext, CLK)
        if k >= 0:
            out.append((cmd, s.get("Model/P")))
    return out


if __name__ == "__main__":
    C = Code(os.path.join(sys.argv[1] if len(sys.argv) > 1 else HERE, "Fan.aut")); S = Code(os.path.join(HERE, "FanSim.aut"))
    print("The extract fan after a restart, a stop and a sensor fault, every second of the 30 min after it. Offline interpreter with the fan model, not EBO.\n")
    for wait, head in ((0, "The plain law begins at once"), (2, "The plain law begins on the third reading, as the program does")):
        print(head + "\nset value  event               fan off %            > 1 % s   pressure off Pa      lowest Pa, program / plain   verdict")
        fails = n = 0
        for sp in MODE:
            for ev in ("restart", "stopped 5 min", "sensor lost 5 min"):
                a, b = run(C, S, sp, ev, 0), run(C, S, sp, ev, 1, wait=wait)
                d, q = [x[0] - y[0] for x, y in zip(a, b)], [x[1] - y[1] for x, y in zip(a, b)]
                far = sum(abs(x) > 1 for x in d)
                bad = far > 5 or max(map(abs, d)) > 2 or max(map(abs, q)) > 2
                fails += bad; n += 1
                print(f"{sp:6d} Pa  {ev:18s} {min(d):+6.1f} .. {max(d):+5.1f}    {far:7d}   {min(q):+6.1f} .. {max(q):+5.1f}      {min(x[1] for x in a):6.1f} / {min(x[1] for x in b):6.1f}"
                      f"              {'FAIL' if bad else 'pass'}")
        print(f"{fails} of {n} cases fail\n")
