#!/usr/bin/env python3
"""judge.py <trace.txt> - the AHU01 server test: did N (this program), O (the older one) stop, after how many cycles, and how far was N from the
undisturbed copy U. Counts start at the first wrong cycle the driver sent and hold the way to the program and back."""
import re, sys
from events import EVENTS, END


def hole(times, a, b, limit=25):
    """The first stretch longer than limit s of the program's own clock without a row that touches a..b, or None. A row comes every 10 s: one lost
    row is allowed, two are not. A hole can hide a fault as well as make one, so such a window is not judged. A late row is no hole here."""
    t = sorted(times)
    return next(((x, y) for x, y in zip([a] + t, t + [b]) if y - x > limit and y > a and x < b), None)


KEY = ["Drv/Out/Time"] + [f"Drv/Out/First_{n}_{k}" for k in "NO" for n in ("Crit", "Run", "Fan")]
rows, cur = [], {}
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    m = re.match(r".*?HT/(\S+) (\S+)\s*$", line)
    if m:
        if m[1] in cur:                                      # the next round has begun (some values come before Time)
            rows.append(cur); cur = {}
        v = m[2].lower(); cur[m[1]] = {"true": 1.0, "false": 0.0}[v] if v in ("true", "false") else float(m[2])
rows.append(cur); n0 = len(rows); full = max(map(len, rows)); rows = [r for r in rows if len(r) == full]
T = lambda r: r[KEY[0]]
print(f"{n0} rounds, {n0 - len(rows)} incomplete and dropped, driver time {T(rows[0]):.0f} to {T(rows[-1]):.0f} s of {END}")
print("cycles to: critical alarm / Run off / fan command off (- = did not happen); TV1 and supply air: N minus U, lowest .. highest, 15 to 235 s after the event")
print(f"{'wrong value, cycles':44s} {'N':>14s} {'O':>14s}  {'ran before N/O':14s} {'TV1 N-U %':>16s} {'TE2 N-U K':>16s}  expected of N   verdict")
bad = 0
for a, text, want in EVENTS:
    before = [r for r in rows if a - 100 <= T(r) < a]; w = [r for r in rows if a + 2 <= T(r) < a + 235]    # the counts stand until the next event
    if not before or len(w) < 3:
        print(f"{text:44s} no rows"); bad += 1; continue
    h = hole(map(T, rows), a - 100, a + (850 if want == "as U" else 235))
    if h:
        print(f"{text:44s} NOT JUDGED: hole in the trace from {h[0]:.0f} to {h[1]:.0f} s"); bad += 1; continue
    f = lambda k: [w[-1][f"Drv/Out/First_{n}_{k}"] for n in ("Crit", "Run", "Fan")]
    s = lambda k: " / ".join("-" if x == 0 else f"{x:.0f}" for x in f(k))
    d = lambda p, q="N": [r[f"{q}/{p}"] - r[f"U/{p}"] for r in w if T(r) >= a + 15]
    ran = [before[-1][f"{k}/AHU/Operation/Run"] for k in "NO"]
    v, tt = d("AHU/Outputs/TV1_Ctrl"), d("SIM/PLANT/TE2"); c = f("N")
    if want == "as U":
        w2 = [r for r in rows if a + 60 <= T(r) < a + 850]
        ph = [w2[-1][f"Drv/Out/Pre_{k}"] for k in "NOU"]
        ok = (ph[0] > 0) == (ph[2] > 0); extra = f"pre-heat pulse cycles N / O / U {ph[0]:.0f} / {ph[1]:.0f} / {ph[2]:.0f}"
    else:
        extra = ""
        ok = {"nothing": c == [0, 0, 0], "trip": min(c) > 0, "at once": min(c) > 0, "stop": c[0] == 0 and min(c[1:]) > 0, "": True}[want]
        if want == "nothing" and (" = 150 " in text or "HN_" in text or "schedule" in text):    # a wrong value in range reaches the controllers: shown, not judged
            off = max(abs(r["N/AHU/Outputs/TV1_Ctrl"] - r["U/AHU/Outputs/TV1_Ctrl"]) for r in before)
            if off > 2:                                      # N still swings from an earlier event (the loop needs far longer than the 4 min between two): the valve says nothing about this one
                extra = f"valve not judged: N was up to {off:.0f} % away from U before the event"
            else:
                ok = ok and max(map(abs, v)) <= 2
    ok = ok and ran[0] == 1; bad += not ok
    print(f"{text:44s} {s('N'):>14s} {s('O'):>14s}  {ran[0]:.0f} / {ran[1]:.0f}{'':9s} {min(v):+6.1f} .. {max(v):+6.1f} {min(tt):+6.1f} .. {max(tt):+6.1f}  {want or 'recorded':14s}  {'pass' if ok else 'FAIL'}  {extra}")
print(f"{bad} of {len(EVENTS)} fail or are not judged")
