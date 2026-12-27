#!/usr/bin/env python3
"""wrong_state.py - what ONE wrong sample of a sensor or of a pump fault contact does to the two loops, offline.

    python3 wrong_state.py [DH-ex2.aut]      table on the screen (kept in wrong-state.txt)

Runs DH-ex2.aut and the plant model DH-ex2-SIM.aut in ../heatpump/autsim.py, an offline interpreter: NOT EBO, and
nothing here ran on a server. Two pairs run side by side at -5 degC outdoors and 6 l/min tapping. When both have
settled, one input of one pair is wrong for 1, 2 or 10 cycles of 1 s: a temperature out of range (-50 or 150 degC),
or the fault contact of P2. The table gives the largest difference from the undisturbed pair.
Two things of the block PIDA are not known and matter here: does it still take the measured value into its memory while
it is forced to 0 % (mode 3)? Both answers are run, "yes" and "no". Its dead zone of 0.5 K is left out.
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
for d in ("../heatpump", "../../examples/heatpump"):
    sys.path.append(os.path.join(HERE, d))
import autsim                                                 # noqa: E402

_full = autsim._pida


def _kept(s, i, mv, sp, mode, *rest):
    """PIDA that keeps the error of the last cycle in mode 1 while it is forced"""
    old = s["pid"].get(i)
    y = _full(s, i, mv, sp, mode, *rest)
    if int(mode) != 1 and old is not None:
        s["pid"][i] = old
    return y


CLK = dict.fromkeys(("HOUR", "MINUTE", "SECOND", "WDAY", "DATE", "MONTH"), 0.0); CLK["TCYC"] = 1.0
TO_CTL = {"TE1_IN": "TE1", "TE2A_IN": "TE2A", "TE2B_IN": "TE2B", "P1_FLT_IN": "P1_TRIP", "P2_FLT_IN": "P2_TRIP"}
TO_SIM = {"TV1_IN": "TV1", "TV2_IN": "TV2", "P1_IN": "P1_RUN", "P2_IN": "P2_RUN"}


class Pair:
    def __init__(self, ctl, sim):
        self.c, self.s = autsim.Instance(ctl, "ctl"), autsim.Instance(sim, "sim")
        self.pins = [{x.name[i].split("/")[-1]: i for i in x.inputs} for x in (ctl, sim)]
        self.sig = [{n.split("/")[-1]: n for n in x.by_name} for x in (ctl, sim)]

    def get(self, which, name):
        return (self.c, self.s)[which].get(self.sig[which][name])

    def cycle(self, wrong=None):
        for pin, src in TO_CTL.items():
            self.c.ext[self.pins[0][pin]] = self.get(1, src)
        for pin, v in (wrong or {}).items():
            self.c.ext[self.pins[0][pin]] = float(v)
        self.c.code.step(self.c.v, self.c.st, self.c.ext, CLK)
        for pin, src in TO_SIM.items():
            self.s.ext[self.pins[1][pin]] = self.get(0, src)
        self.s.code.step(self.s.v, self.s.st, self.s.ext, CLK)


CASES = [("TE1", "TE1_IN", v, "TV1", "TE1") for v in (-50, 150)] + \
        [("TE2A", "TE2A_IN", v, "TV2", "TE2A") for v in (-50, 150)] + [("P2 fault contact", "P2_FLT_IN", 1, "TV2", "TE2A")]


def run(ctl, sim, pin, value, calls, valve, temp, settle=9000, after=1800):
    a, b = Pair(ctl, sim), Pair(ctl, sim)
    for _ in range(settle):
        a.cycle(); b.cycle()
    v0, t0 = b.get(0, valve), b.get(1, temp)
    lo = hi = tdev = 0.0; far = last = 0
    for n in range(calls + after):
        a.cycle({pin: value} if n < calls else None); b.cycle()
        d = a.get(0, valve) - b.get(0, valve)
        lo, hi = min(lo, d), max(hi, d)
        tdev = max(tdev, abs(a.get(1, temp) - b.get(1, temp)))
        if abs(d) > 1:
            far += 1; last = n + 1
    return v0, t0, lo, hi, far, last, tdev


if __name__ == "__main__":
    aut = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "DH-ex2.aut")
    print("One input wrong for a few cycles, beside an undisturbed twin. Offline interpreter, not EBO.")
    print("wrong input       value  cycles  PIDA takes MV  valve before  valve off by (low, high)  > 1 % for  last at  temperature off")
    print("                                 while forced             %                         %          s        s                K")
    for memory, law in (("yes", _full), ("no", _kept)):
        autsim._pida = law
        ctl, sim = autsim.Code(aut), autsim.Code(os.path.join(HERE, "DH-ex2-SIM.aut"))
        for name, pin, value, valve, temp in CASES:
            for calls in (1, 2, 10):
                v0, _t0, lo, hi, far, last, tdev = run(ctl, sim, pin, value, calls, valve, temp)
                print(f"{name:16s}  {value:5d}  {calls:6d}  {memory:13s}  {v0:12.1f}  {lo:14.1f}  {hi:8.1f}  {far:9d}  {last:7d}  {tdev:15.1f}")
