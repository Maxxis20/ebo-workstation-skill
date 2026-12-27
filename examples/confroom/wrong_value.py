#!/usr/bin/env python3
"""wrong_value.py - what a wrong temperature INSIDE the sensor range does to the two valve loops of Room.aut, offline.

    python3 wrong_value.py [Room.aut]      table on the screen (kept in results/wrong-value.txt)

Runs the program file itself in ../heatpump/autsim.py, an offline interpreter: NOT EBO, and nothing here ran on a
server. The loop is first brought to 15 or 50 % with the room at its set value. Then the program reads a value that is
wrong by 1..10 K for 1, 2 or 10 cycles of 1 s, and after that the set value again. The room temperature is held: the
room does not answer the valve, so the numbers show what the controller keeps, not how warm a room gets. Beside it the
plain law on the same readings: u = P + I, clamped 0..100, no integration further into a limit.
The spike test of test.py writes -40 degC, out of range, which the program holds: it cannot show this.
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "heatpump"))
from autsim import Code, Instance                             # noqa: E402

GAIN, TI = 20.0, 300.0                                        # the defaults of Room/Set/Gain and Ti
INPUTS = dict(RH=35, CO2=500, Flow=38, Damper=40, T_Sup=18, P_Duct=80, PIR=1, Sched=1, AHU_Run=1)
SIDES = {"heating": ("Ctrl/HV_Cmd", 21.0, 1), "cooling": ("Ctrl/CV_Cmd", 24.0, -1)}      # signal, set value (mode 1), sign
WRONG, CALLS, LOADS = (1, 2, 3, 5, 10, -1, -2, -3, -5, -10), (1, 2, 10), (15, 50)


def case(code, side, load, wrong, calls, after=600):
    """-> valve before, valve `after` seconds after the last wrong reading, the plain law then"""
    sig, sp, s = SIDES[side]
    room = Instance(code, "Room")
    clk = dict.fromkeys(("HOUR", "MINUTE", "SECOND", "WDAY", "DATE", "MONTH"), 0.0); clk["TCYC"] = 1.0
    pin = {code.name[i].split("/")[-1]: i for i in code.inputs}
    for n, v in INPUTS.items():
        room.ext[pin[n]] = float(v)

    def cycle(t):
        room.ext[pin["T"]] = t
        code.step(room.v, room.st, room.ext, clk)
        return room.get(sig)
    for _ in range(200):                                      # past the start hold and the guard's timers
        cycle(sp)
    for _ in range(5000):                                     # 1 K off: the P part is 20 %, the rest is the integral
        if cycle(sp - s) >= load + GAIN:
            break
    else:
        raise SystemExit(f"{side}: {load} % not reached")
    for _ in range(5):
        before = cycle(sp)
    integral = before

    def plain(t):
        nonlocal integral
        e = s * (sp - t); u = GAIN * e + integral + GAIN * e / TI
        if 0 <= u <= 100 or (u > 100 and e < 0) or (u < 0 and e > 0):
            integral += GAIN * e / TI
        return min(max(GAIN * e + integral, 0), 100)
    for t in [sp + wrong] * calls + [sp] * after:
        got, law = cycle(t), plain(t)
    return before, got, law


if __name__ == "__main__":
    aut = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "Room.aut")
    code = Code(aut); far = total = 0
    print("Valve 600 s after a wrong temperature reading, room held at the set value. Offline interpreter, not EBO.")
    print("side     wrong by  cycles  before %  after %  plain law %")
    for side in SIDES:
        for load in LOADS:
            for wrong in WRONG:
                for calls in CALLS:
                    b, got, law = case(code, side, load, wrong, calls)
                    total += 1; off = abs(got - law) > 1; far += off
                    print(f"{side}  {wrong:+5d} K  {calls:6d}  {b:8.1f}  {got:7.1f}  {law:11.1f}{'   <-' if off else ''}")
    print(f"{far} of {total} cases more than 1 % from the plain law")
