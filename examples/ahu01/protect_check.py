#!/usr/bin/env python3
"""protect_check.py - when do the protections of AHU01 trip: not-a-number, short wrong readings, a reading that dithers across its limit. Offline.

    python3 protect_check.py [older AHU01.aut]      tables on the screen (kept in results/protect-offline.txt); with an older program both side by side

The whole program with its plant model AHU01-SIM.aut in ../heatpump/autsim.py, an offline interpreter: NOT EBO. The nested blocks are laid flat, PIDP is
taken as a PIDA and the DELAY block passes in the cycle AFTER its time, as measured on the server (results/twin-server.txt: 5 cycles do not
latch, the 6th does). The unit runs, 0 degC outside; then one input is replaced. "Trips in cycle n": n-th cycle of 1 s from the first one replaced.
"""
import copy, json, math, os, random, statistics, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "heatpump"))
import autsim                                                 # noqa: E402
NAN = float("nan")
B = "/Server 1/AHU01/"
OUT = ["TV1_Ctrl", "TV2_Ctrl", "TF01_Ctrl", "PF01_Ctrl", "SC3_Ctrl"]
LIMIT = {"TE1": ("Inputs/Freeze_SP", 6, -1), "TE2": ("Alarms/Supply_Fire_Temp", 50, +1), "TE7": ("Alarms/Exhaust_Fire_Temp", 50, +1)}


def _delay(s, i, x, on, off, dt):                             # as the server: the time since the change, 0 in its first cycle
    y, t = s["h"].get(i, (0.0, -dt))
    x = 1.0 if x != 0 else 0.0
    t = t + dt if x != y else -dt
    if x != y and t >= (on if x else off):
        y, t = x, -dt
    s["h"][i] = (y, t)
    return y


autsim._delay = _delay


class Unit:
    def __init__(self, aut):
        self.b = autsim.Bench(1.0)
        self.a, self.s = self.b.add(B + "AHU", aut), self.b.add(B + "SIM", os.path.join(HERE, "AHU01-SIM.aut"))
        pairs = json.load(open(os.path.join(HERE, "binds.json")))
        self.b.bind("/Server 1", [p for p in pairs if p[0].split("/")[1] in ("AHU", "SIM") and "/Schedules/" not in p[2]])
        self.pin = {self.a.code.name[i].split("/")[-1]: i for i in self.a.code.inputs}
        self.links = self.a.links
        self.a.ext[self.pin["Time_Schedule"]] = 1.0
        self.s.set("TEST/OT_Manual", 0)
        for k in range(3600):
            self.cycle({"Reset_DI": 1.0} if 100 <= k < 102 else {})
        assert self.trip() is False and self.get("Operation/Run") == 1

    get = lambda self, n: self.a.get(n)
    trip = lambda self: self.get("Alarms/Critical_Alarm") != 0
    out = lambda self: [self.get("Outputs/" + n) for n in OUT]

    def cycle(self, wrong=None):
        wrong = wrong or {}
        ids = {self.pin[k] for k in wrong}
        self.a.links = [x for x in self.links if x[0] not in ids]
        for k, v in wrong.items():
            self.a.ext[self.pin[k]] = float(v)
        self.b.step()

    def save(self):
        return [(copy.deepcopy(x.st), list(x.v), dict(x.ext)) for x in (self.a, self.s)]

    def load(self, kept):
        for x, (st, v, ext) in zip((self.a, self.s), kept):
            x.st, x.v, x.ext = copy.deepcopy(st), list(v), dict(ext)


def pulses(u, kept, name, value, pattern):
    """pattern: string of 1 (wrong) and 0 (good), one per cycle -> cycle in which the unit trips, or None"""
    u.load(kept)
    for n, c in enumerate(pattern + "0" * 20, 1):
        u.cycle({name: value} if c == "1" else {})
        if u.trip():
            return n
    return None


def nan_case(u, kept, name, n, after=300):
    u.load(kept)
    bad = False
    for k in range(n + after):
        u.cycle({name: NAN} if k < n else {})
        bad = bad or any(map(math.isnan, u.out()))
    return bad, any(map(math.isnan, u.out())), u.trip()


def dither(u, kept, name, rate, amp, seed):
    """The true value moves across its limit at `rate` K/s; seconds from the true crossing to the trip"""
    _p, lim, sign = LIMIT[name]
    r = random.Random(seed); lead = int((amp + 0.2) / rate)
    u.load(kept)
    for k in range(-lead, 2000):
        u.cycle({name: lim + sign * rate * k + r.uniform(-amp, amp)})
        if u.trip():
            return k
    return None


if __name__ == "__main__":
    files = [("this program", os.path.join(HERE, "AHU01.aut"))] + [("older one", f) for f in sys.argv[1:2]]
    units = [(n, Unit(f)) for n, f in files]
    kept = [u.save() for _n, u in units]
    fails, total = [0] * len(units), 0

    def row(text, vals, oks):
        global total
        total += 1
        for i, ok in enumerate(oks):
            fails[i] += not ok
        print(f"{text:28s}" + "".join(f"{v:>26s}  {'pass' if ok else 'FAIL'}" for v, ok in zip(vals, oks)))
    print("AHU01, protections and not-a-number. Offline interpreter with the plant model, not EBO.\n")
    print("1. A temperature reads not-a-number: do the five outputs stay numbers, does the unit stop?")
    print(f"{'':28s}" + "".join(f"{n:>26s}      " for n, _u in units))
    for name in ("TE1", "TE2", "TE3", "TE4", "TE5", "TE6", "TE7", "TE8", "TE00", "TE10_1", "TE10_2", "TE10_3"):
        for n in (1, 3, 30):
            v = [nan_case(u, k, name, n) for (_n, u), k in zip(units, kept)]
            want = name in LIMIT and n > 5
            row(f"{name} for {n} cycles", [("outputs lost for good" if a[1] else "outputs lost" if a[0] else "outputs right") + (", stops" if a[2] else "")
                                           for a in v], [not a[0] and a[2] == want for a in v])
    print("\n2. Wrong readings (1) and good ones (0), one per cycle: trips in cycle")
    pat = [("1" * n, None if n < 6 else 6) for n in (1, 2, 3, 4, 5, 6, 10)] + [("1110111", 7), ("10" * 10, 11), ("10000" * 8, 26), ("1000000" * 20, None), ("1" * 3 + "0" * 10 + "1" * 3, None)]
    for name, value in (("TE1", 5), ("TE2", 5), ("TE2", 60), ("TE7", 60), ("HN_Pres_In", 1), ("HN_Temp_In", 1)):
        for p, want in pat:
            v = [pulses(u, k, name, value, p) for (_n, u), k in zip(units, kept)]
            text = p if len(p) <= 17 else p[:14] + "..."
            row(f"{name} = {value}: {text}", ["no" if x is None else str(x) for x in v], [(x is None) == (want is None) and (want is None or abs(x - want) <= 1) for x in v])
    print("\n3. The true value crosses its limit slowly, the reading dithers around it by +-a: seconds from the true crossing to the trip")
    print("   (- = before it), median and latest of 41 runs. Allowed: at most 5 s after the reading has left the band for good (a / rate + 6).")
    for name in LIMIT:
        for rate in (0.01, 0.05):
            for amp in (0.0, 0.1, 0.3):
                v = [[dither(u, k, name, rate, amp, s) for s in range(41 if amp else 1)] for (_n, u), k in zip(units, kept)]
                # by half dither the reading is past its limit every second time: five such seconds come within about 10
                ok = [max(x) <= amp / rate + 6 and statistics.median(x) <= 6 for x in v]
                row(f"{name} {rate} K/s, a = {amp} K", [f"{statistics.median(x):+.0f} / {max(x):+.0f} s" for x in v], ok)
    print("\n" + "; ".join(f"{n}: {f} of {total} cases fail" for (n, _u), f in zip(units, fails)))
