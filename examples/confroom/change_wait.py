#!/usr/bin/env python3
"""change_wait.py - the operator value Change_Wait of Room.aut: a spoiled value, and each wait in use from both sides. Offline.

    python3 change_wait.py       table on the screen (kept in results/change-wait.txt), about 1 minute

A. Written by a client: values inside 30 .. 120 s are used, everything else counts as 120 s. The same with the check taken out of the program: there the
   cases must fail, or the test would prove nothing. "Cooling opens" = 3000 W on a heated 300 s room, does the cooling valve open within an hour;
   "stays shut" = the sensor reads 10 K too much for 25 s, the cooling valve stays shut.
B. Each wait in use, in a room it is meant for: a wrong reading 5 s shorter than the wait leaves the cooling valve shut, one 60 s longer opens it (so the
   test can see it at all); a real change stays within the stated distance to the plain law without a wait.
Program and model run in ../heatpump/autsim.py, an offline interpreter: NOT EBO, nothing here ran on a server.
"""
import changeover as C
import loop_events as E
import slow_room as S
from slow_room import Code

AUT = S.os.path.join(S.HERE, "Room.aut")
NAN, INF = float("nan"), float("inf")
SPOILED = ((-1, 120), (0, 120), (1, 120), (29, 120), (30, 30), (60, 60), (120, 120), (121, 120), (1e9, 120), (INF, 120), (-INF, 120), (NAN, 120))
# time constant of the room, wait, stated limit warmer / colder in K for 3000 W on and off
IN_USE = ((300, 30, 1.4, 0.95), (600, 60, 0.6, 0.5), (900, 90, 0.55, 0.4), (1800, 120, 0.15, 0.1))


def cooling(code, wait, watt, wrong, seconds):
    """largest cooling valve command after two hours of heating"""
    c, cycle = C.start(code, SIM, 0, wait)
    for _ in range(7200):
        cycle()
    cycle.model.set("Test/Gain_W", float(watt))
    return max(cycle((lambda t: t + 10) if i < wrong else None)[1] for i in range(seconds)), c


def spoiled(a):
    guarded, wait, want = a
    code = Code(AUT) if guarded else C.unguarded(AUT)
    opens, c = cooling(code, wait, 3000, 0, 3600)
    shut, _ = cooling(code, wait, 0, 25, 600)
    used = c.get("Ctrl/Wait_Used")
    return used, opens, shut, used == want and opens > 5 and shut <= 0.5


def in_use(a):
    tau, wait, warm, cold = a
    short, long_ = (C.wrong(((AUT, wait), tau, n))[0] for n in (wait - 5, wait + 60))
    hi, lo, both = C.real_change(((AUT, wait), tau))
    return short, long_, hi, lo, short <= 0.5 and long_ > 5 and hi <= warm and lo >= -cold and not both


SIM = S.model(300)

if __name__ == "__main__":
    from multiprocessing import Pool
    print("The operator value Change_Wait. Offline interpreter with the plant model, not EBO.\n")
    with Pool() as pool:
        n = 0
        for guarded in (1, 0):
            print("A. " + ("This program" if guarded else "The same without its check: cases that fail here are what the check is for"))
            print("   written s     used s   cooling opens to %   25 s wrong: opens to %   verdict")
            rows = pool.map(spoiled, [(guarded, w, u) for w, u in SPOILED], chunksize=1)
            for (w, _u), (used, o, s, ok) in zip(SPOILED, rows):
                n += guarded and not ok
                print(f"{w:12g} {used:10g} {o:20.1f} {s:24.1f}   {'pass' if ok else 'FAIL'}")
            bad = sum(not r[3] for r in rows)
            print(f"   {bad} of {len(rows)} cases fail\n")
        n += bad == 0                                            # a test that cannot fail
        print("B. Each wait in use\nroom s  wait s  wrong for wait - 5 s: opens to %  for wait + 60 s: opens to %  3000 W on/off, off the plain law K   allowed K       verdict")
        for (tau, wait, warm, cold), (a, b, hi, lo, ok) in zip(IN_USE, pool.map(in_use, IN_USE, chunksize=1)):
            n += not ok
            print(f"{tau:6d} {wait:7d} {a:33.1f} {b:27.1f} {f'{hi:+.2f} / {lo:+.2f}':>38s}   +{warm:.2f} / -{cold:.2f}   {'pass' if ok else 'FAIL'}")
    print(f"\n{n} cases fail" + (" (the version without the check is meant to fail)" if not n else ""))
