#!/usr/bin/env python3
"""trace_holes.py - does a raw trace of the test harness have a hole?

    python3 trace_holes.py trace.txt [more ...]       every hole of each file, and how many samples were lost for good

The harness publishes every point every ROUND_S seconds (make_iot.py). A read of the trace gives the newest value, and the reads are up to
OBS_S apart. So a point that is silent for more than ROUND_S + OBS_S has a hole: in that time a test can have missed a state, or judged an
old value. One lost sample (20 s) is allowed, two are not. A hole can hide a fault as well as make one: a test with a hole in the time it
judges is neither passed nor failed (test.py: NOT JUDGED).

Two causes, both seen: the server sends late and in a bunch when it is busy (the samples come, but the newest value was old meanwhile),
and samples are lost for good (the server's scheduled backup locked it for 112 s, and 80 s of samples never came). `lost` counts the second kind: after
a late bunch the count of samples catches up with the clock, after a loss it never does.
A line of the trace: topic, value, time of arrival (ISO, whole seconds), tab between.
"""
import datetime, sys

ROUND_S, OBS_S = 10, 15
LIMIT_S = ROUND_S + OBS_S


def stamp(text):
    return datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%S%z").timestamp()


def verdict(bench, start, end):
    """What a test writes about its trace: (True, line) without a hole in the time it judged, else (False, line)."""
    try:
        found = bench.trace_holes(start, end)
    except Exception as e:                       # noqa: BLE001
        return False, f"NOT JUDGED  the trace could not be checked for holes: {e!r}"
    if found:
        return False, "NOT JUDGED  hole in the trace " + ", ".join(f"from {clock(a)} to {clock(b)} ({b - a:.0f} s, {n} points)" for a, b, n in found)
    return True, f"trace without a hole from {start[11:19]} to {end[11:19]} (no point silent for more than {LIMIT_S} s)"


def read(lines):
    """{topic: [arrival in s, ...]}"""
    at, known = {}, {}
    for line in lines:
        p = line.rstrip("\r\n").split("\t")
        if len(p) != 3:
            continue
        if p[2] not in known:
            try:
                known[p[2]] = stamp(p[2])
            except ValueError:
                continue
        at.setdefault(p[0], []).append(known[p[2]])
    return at


def holes(at, start=None, end=None, limit=LIMIT_S):
    """[(from, to, number of points)] with every silence longer than limit that touches start..end; silences that overlap are one hole.
    The time from the last sample to `end` counts too, and so does a point that has no sample before `start`."""
    found = []
    for k, t in at.items():
        t = sorted(t)
        if start is not None and t[0] > start:
            t = [start] + t
        if end is not None and t[-1] < end:
            t = t + [end]
        found += [(a, b, k) for a, b in zip(t, t[1:]) if b - a > limit and (start is None or b > start) and (end is None or a < end)]
    out = []
    for a, b, k in sorted(found):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(b, out[-1][1]), out[-1][2] | {k})
        else:
            out.append((a, b, {k}))
    return [(a, b, len(k)) for a, b, k in out]


def lost(t):
    """Samples of one point that never came: how far the count stays behind the clock for good."""
    t = sorted(t)
    behind = [(x - t[0]) / ROUND_S - i for i, x in enumerate(t)]
    return max(0, round(min(behind[-3:]) - min(behind)))


def clock(t):
    return datetime.datetime.fromtimestamp(t).strftime("%H:%M:%S")


if __name__ == "__main__":
    for f in sys.argv[1:]:
        enc = "utf-16" if open(f, "rb").read(2) == b"\xff\xfe" else "utf-8"
        at = read(open(f, encoding=enc, errors="replace"))
        if not at:
            print(f"{f}: no line with an arrival time"); continue
        n = sorted(lost(t) for t in at.values())
        print(f"{f}: {len(at)} points, {clock(min(t[0] for t in at.values()))} to {clock(max(t[-1] for t in at.values()))}, "
              f"lost per point {n[0]} to {n[-1]}")
        for a, b, k in holes(at):
            print(f"    hole {clock(a)} to {clock(b)}, {b - a:.0f} s, {k} points")
