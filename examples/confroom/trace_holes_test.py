#!/usr/bin/env python3
"""trace_holes_test.py - the hole check against traces made here: what it must refuse, beside what it must let pass. No server needed."""
import datetime, sys
import trace_holes as H

T0 = 1_700_000_000
iso = lambda t: datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000")
bad = 0


def trace(drop=(), late=(), n=60):
    """Two points, a sample every 10 s. drop: numbers that never come. late: (first, last): these come together with the one after `last`."""
    out = []
    for k in "AB":
        for i in range(n):
            if i in drop and k == "A":
                continue
            j = late[1] + 1 if late and late[0] <= i <= late[1] else i
            out.append(f"Server 1/X/{k}\t{i}\t{iso(T0 + 10 * j)}\n")
    return H.read(out)


def row(what, got, want):
    global bad
    bad += got != want
    print(f"{'pass' if got == want else 'FAIL'}  {what}: {got}" + ("" if got == want else f", expected {want}"))


win = (T0 + 100, T0 + 500)
seen = lambda at, w=win: [(int(a - T0), int(b - T0), n) for a, b, n in H.holes(at, *w)]
row("every sample there", seen(trace()), [])
row("one sample lost, 20 s", seen(trace(drop=(20,))), [])
row("two samples lost, 30 s", seen(trace(drop=(20, 21))), [(190, 220, 1)])
row("seven samples lost, 80 s", seen(trace(drop=range(20, 27))), [(190, 270, 1)])
row("four samples late, both points", seen(trace(late=(20, 23))), [(190, 240, 2)])
row("the same hole before the judged time", seen(trace(drop=range(2, 8))), [])
row("the same hole after the judged time", seen(trace(drop=range(52, 58))), [])
row("a hole across the start of it", seen(trace(drop=range(6, 12))), [(50, 120, 1)])
row("a hole across the end of it", seen(trace(drop=range(48, 54))), [(470, 540, 1)])
row("one point stops, the others go on", seen(trace(drop=range(40, 60))), [(390, 500, 1)])
row("the trace ends before the judged time does", seen(trace(n=40)), [(390, 500, 2)])
row("lost for good, after a late bunch", max(H.lost(t) for t in trace(late=(20, 23)).values()), 0)
row("lost for good, after a loss of seven", max(H.lost(t) for t in trace(drop=range(20, 27)).values()), 7)


class Bench:
    def __init__(self, at):
        self.at = at

    def trace_holes(self, a, b):
        if self.at is None:
            raise RuntimeError("the trace could not be packed")
        return H.holes(self.at, H.stamp(a), H.stamp(b))


for what, at, want in (("whole trace", trace(), True), ("hole", trace(drop=(20, 21)), False), ("trace that cannot be read", None, False)):
    ok, line = H.verdict(Bench(at), iso(win[0]), iso(win[1]))
    row(f"verdict, {what}", ok, want); print("      " + line)
print(f"{bad} fail")
sys.exit(bool(bad))
