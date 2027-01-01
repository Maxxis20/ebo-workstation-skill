#!/usr/bin/env python3
"""trace_rows_test.py - the trace reader on traces made here: what must be seen, what must be refused, what must pass. No server needed.
Beside it the reader of the newest value at arrival, which the tests used before: what it misses."""
import sys
import trace_rows as R

T0 = 1_700_000_000
A, S, B = "X/Alarm", "X/Stim", "Y/Other"
GROUPS = {"g1": [A, S, "X/T"], "g2": [B, "X/T"]}
bad = 0


def row(what, got, want):
    global bad
    bad += got != want
    print(f"{'pass' if got == want else 'FAIL'}  {what}: {got}" + ("" if got == want else f", expected {want}"))


def send(n=40, drop=(), late=(), alarm=(), stim=(), point_missing=(), again=(), end_late=None):
    """[(arrival, group, stamp, {point: value})]. late: (first, last) of the rounds that come with the one after `last`."""
    out = []
    for i in range(n):
        for g, off in (("g1", 0), ("g2", 4)):
            if i in drop:
                continue
            st = T0 + 10 * i + off
            j = late[1] + 1 if late and late[0] <= i <= late[1] else i
            v = {A: float(i in alarm), S: float(i in stim), "X/T": 10.0 * i} if g == "g1" else {B: float(i), "X/T": 10.0 * i}
            if g == "g1" and i in point_missing:
                v.pop(S)
            out.append((T0 + 10 * j + off + 1, g, st, v))
        if i in again:
            out.append((T0 + 10 * i + 6, "g1", T0 + 10 * (i - 6), {A: 1.0, S: 0.0, "X/T": 0.0}))
    return sorted(out, key=lambda m: (m[0], m[2]))


def stamped(msgs):
    r = R.Rounds(GROUPS)
    for _a, g, st, v in msgs:
        for p, x in v.items():
            r.feed(f"{g}/{p}", f"{x}|{st}")
    return r


def place(msgs, g="g1"):
    m = [(a, v) for a, gg, _st, v in msgs if gg == g]
    t, lost = R.placed([a for a, _ in m])
    return [(x, v) for x, (_, v) in zip(t, m)], lost


def newest(msgs, point, every=10):
    """What the old bench saw: the newest value at each look."""
    out = []
    for t in range(T0 + 5, T0 + 400, every):
        have = [v[point] for a, _g, _st, v in msgs if a <= t and point in v]
        out.append(have[-1] if have else None)
    return out


J = (T0 + 100, T0 + 350)                                                # the judged time
judge = lambda r, cond: ("PASS" if cond(r.rows([A, S, B], *J)) else "FAIL") if R.verdict(r, *J)[0] else "NOT JUDGED"
quiet = lambda rows: all(v[A] == 0 for _, v in rows)

m = send(); r = stamped(m)
row("M1 every sample there: rows", len(r.rows([A, S, B], *J)), 25)
row("M1 verdict", judge(r, quiet), "PASS")
m = send(late=(20, 24), alarm=(21, 22)); r = stamped(m)
row("M2 alarm inside a late bunch: times seen", [int(t - T0) for t, v in r.rows([A, S, B], *J) if v[A]], [210, 220])
row("M2 verdict", judge(r, quiet), "FAIL")
row("M2 the reader of the newest value sees it", any(newest(m, A)), False)
row("M3 late bunch without an alarm", judge(stamped(send(late=(20, 24))), quiet), "PASS")
m = send(drop=(20,)); r = stamped(m)
row("M4 one round lost", judge(r, quiet), "PASS")
row("M4 every later row keeps its time", all(v["X/T"] == t - T0 for t, v in r.rows([A, S, "X/T"], *J)), True)
p, lost = place(m)
row("M4 by place: lost", lost, 1)
row("M4 by place: times are the true ones", all(abs(t - T0 - 1 - v["X/T"]) < 1 for t, v in p), True)
r = stamped(send(drop=(20, 21)))
row("M5 two rounds lost", judge(r, quiet), "NOT JUDGED")
row("M5 the gap", [(int(a - T0), int(b - T0)) for a, b, _ in r.holes(*J)], [(190, 224)])
m = send(late=(18, 23), drop=(20,)); r = stamped(m)
row("M6 one lost inside a late bunch", judge(r, quiet), "PASS")
p, lost = place(m); t = [x for x, _ in p]
row("M6 by place: lost, longest gap", (lost, max(b - a for a, b in zip(t, t[1:]))), (1, 20))
m = send(late=(18, 23), drop=(20, 21)); r = stamped(m)
row("M7 two lost inside a late bunch", judge(r, quiet), "NOT JUDGED")
p, lost = place(m); t = [x for x, _ in p]
row("M7 by place: lost, gaps over the limit", (lost, len(R.gaps(t, *J))), (2, 1))
r = stamped(send(again=(25,)))
row("M8 an old round sent again: verdict, counted", (judge(r, quiet), r.back), ("PASS", 1))
r = stamped(send(point_missing=(20, 21, 22)))
row("M9 one point missing in three rounds: verdict, counted", (judge(r, quiet), r.short), ("NOT JUDGED", 3))
m = send(n=36, late=(30, 34)); early = stamped([x for x in m if x[0] < T0 + 345])
row("M10 the last rounds are on their way: reached the end", early.reached(J[1]), False)
row("M10 after the wait", judge(stamped(m), quiet), "PASS")
row("M11 they never come", judge(early, quiet), "NOT JUDGED")


def since_seen(r):
    rows = r.rows([A, S, B], T0)
    s = next(t for t, v in rows if v[S])
    return next(t for t, v in rows if v[A]) - s


meant = T0 + 105                                                       # the test meant to write here; a stall made it write late
m = send(stim=range(15, 40), alarm=range(21, 40)); r = stamped(m)
row("M12 alarm 60 s after the program saw the stimulus", since_seen(r), 60)
row("M12 from the moment the test meant", next(t for t, v in r.rows([A], T0) if v[A]) - meant, 105)
m = send(stim=range(15, 40), alarm=range(17, 40)); r = stamped(m)
row("M13 alarm after 20 s, limit 50 to 70 s", "PASS" if 50 <= since_seen(r) <= 70 else "FAIL", "FAIL")
row("M13 from the moment the test meant", "PASS" if 50 <= next(t for t, v in r.rows([A], T0) if v[A]) - meant <= 70 else "FAIL", "PASS")
print(f"{bad} fail")
sys.exit(bool(bad))
