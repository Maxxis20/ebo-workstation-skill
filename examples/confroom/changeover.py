#!/usr/bin/env python3
"""changeover.py - what the wait between heating and cooling costs and what it buys, and how a loop leaves the fault position. Offline.

    python3 changeover.py [name=older Room.aut ...]      three tables on the screen (kept in results/changeover.txt), some minutes

This program with several values of its Room/Set/Change_Wait side by side, beside older programs if given (a column of that name for each), in rooms
of several time constants. The program counts a wait below 30 s as 120 s; for the columns "no wait" and "15 s" that check is taken out of the text.
1. A real change: 4 h of 3000 W on a heated room, then without again (loop_events.py, `change`): largest difference of the room to the plain law without a wait.
2. A wrong reading: heating settled at 0 degC outdoors, the sensor reads 10 K too much for a while: how far does the cooling valve open, how far is the room off.
3. A sensor fault in a cold room that gets warm meanwhile: from the good reading on, 1 K above the set value and held there, how long until the heating valve is shut.
Program and model run in ../heatpump/autsim.py, an offline interpreter: NOT EBO, nothing here ran on a server.
"""
import re, sys
import loop_events as E
import slow_room as S
from slow_room import Code, Instance, CLK, pins

WAITS = (0, 15, 30, 60, 90, 120)
LENGTHS = (2, 10, 20, 30, 45, 60, 90, 110, 115, 120, 130, 180, 300)


def unguarded(aut):
    """The program without its check of the wait: whatever is written is used"""
    text = open(aut, encoding="latin-1", newline="").read()
    text, n = re.subn(r"\{\(A>=30\)&\(A<=120\)\?A:120\}", "{A}", text)
    if n != 1:
        raise SystemExit("the check of Change_Wait was not found")
    with S.tempfile.TemporaryDirectory() as d:
        f = S.os.path.join(d, "Room.aut")
        with open(f, "w", encoding="latin-1", newline="") as h:
            h.write(text)
        return Code(f)


def load(col):
    """column (file, wait) -> program; a wait of None: the program as it is (it may not know Change_Wait)"""
    aut, wait = col
    return unguarded(aut) if wait is not None and wait < 30 else Code(aut)


def start(code, sim, outdoor=0, wait=None):
    pc, ps = pins(code), pins(sim)
    c, m = Instance(code, "Room"), Instance(sim, "Sim")
    if wait is not None:
        c.set("Set/Change_Wait", wait)
    for k, v in dict(PIR=1, Sched=1, AHU_Run=1, T_Sup=18, P_Duct=80).items():
        c.ext[pc[k]] = float(v)
    for k, v in dict(T_Sup=18, P_Duct=80, RH_Base=30, CO2_Out=420, OT=outdoor).items():
        m.ext[ps[k]] = float(v)

    def cycle(t=None):
        """One second; t(true reading) -> what the program reads"""
        for n in ("T", "RH", "CO2", "Flow", "Damper"):
            c.ext[pc[n]] = m.get("Model/" + n)
        if t is not None:
            c.ext[pc["T"]] = t(m.get("Model/T"))
        code.step(c.v, c.st, c.ext, CLK)
        m.ext[ps["HV"]], m.ext[ps["CV"]], m.ext[ps["VAV_SP"]] = c.get("Ctrl/HV_Cmd"), c.get("Ctrl/CV_Cmd"), c.get(S.VAV)
        sim.step(m.v, m.st, m.ext, CLK)
        return c.get("Ctrl/HV_Cmd"), c.get("Ctrl/CV_Cmd"), m.get("Model/T_Room")
    cycle.model = m
    return c, cycle


def real_change(a):
    col, tau = a
    code, sim = load(col), S.model(tau)
    p, q = (E.run(code, sim, "change", pl, 42.0, col[1]) for pl in (0, 1))
    d = [x[2] - y[2] for x, y in zip(p, q)]
    both = any(x[0] > 0.5 and x[1] > 0.5 for x in p)
    return max(d), min(d), both


def wrong(a):
    col, tau, n = a
    code, sim = load(col), S.model(tau)
    rows = []
    for k in (n, 0):
        _c, cycle = start(code, sim, 0, col[1])
        for _ in range(14400):
            cycle()
        rows.append([cycle((lambda t: t + 10) if i < k else None) for i in range(3600)])
    a, b = rows
    d = [x[2] - y[2] for x, y in zip(a, b)]
    return max(x[1] for x in a), min(d), max(d)


def leaves_fault(col):
    code, sim = load(col), S.model(300)
    c, cycle = start(code, sim, -30, col[1])
    for _ in range(600):                                       # a cold room: the heating loop is asked for much
        cycle(lambda t: 18.0)
    for _ in range(900):
        cycle(lambda t: -40.0)
    at = c.get("Ctrl/HV_Cmd")
    for n in range(1, 7200):
        if cycle(lambda t: 22.0)[0] <= 0.5:
            return at, n
    return at, None


if __name__ == "__main__":
    from multiprocessing import Pool
    this = S.os.path.join(S.HERE, "Room.aut")
    progs = [(n, (f, None)) for n, f in (a.split("=", 1) for a in sys.argv[1:])] + [(f"{w} s" if w else "no wait", (this, w)) for w in WAITS]
    taus = (300, 600, 900, 1800)
    head = "".join(f"{n:>20s}" for n, _f in progs)
    print("The wait between heating and cooling. Offline interpreter with the plant model, not EBO.\n")
    print("1. A real change, 3000 W on and off: room off the plain law without a wait, warmer / colder, K\nroom time constant " + head)
    with Pool() as pool:
        r = pool.map(real_change, [(f, t) for t in taus for _n, f in progs], chunksize=1)
        for i, t in enumerate(taus):
            print(f"{t:16d} s " + "".join(f"{f'{h:+.2f} / {lo:+.2f}' + (' BOTH' if b else ''):>20s}" for h, lo, b in r[i * len(progs):(i + 1) * len(progs)]))
        for t in taus:
            print(f"\n2. The sensor reads 10 K too much, {t} s room: cooling valve opens to %, room off without the wrong reading, K\nfor " + " " * 15 + head)
            w = pool.map(wrong, [(f, t, n) for n in LENGTHS for _n, f in progs], chunksize=1)
            for i, n in enumerate(LENGTHS):
                print(f"{n:16d} s " + "".join(f"{f'{c:.0f} %  {min(lo, -h if h > -lo else lo):+.2f}':>20s}" for c, lo, h in w[i * len(progs):(i + 1) * len(progs)]))
        print("\n3. After a sensor fault of 15 min, the first good reading 1 K above the set value and held: heating valve from .. to 0 in s\n" + " " * 19 + head)
        print(" " * 19 + "".join(f"{f'{a:.0f} %  {n} s':>20s}" for a, n in pool.map(leaves_fault, [f for _n, f in progs])))
