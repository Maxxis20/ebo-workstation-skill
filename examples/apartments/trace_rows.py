"""trace_rows.py - the test trace as rounds: every sample, in order, with its own time. Used by benchlib.py.

The harness (make_iot.py) publishes every data group as a whole every ROUND_S seconds, one group per MQTT client, topic `<group>/<path>`, payload
`<value>|<stamp>`; the stamp is the server's own clock when it made the round (@(TimeNowUnix)). The server sometimes sends late: nothing for 26 to
45 s, then every sample at once. A reader of the newest value is blind in that time. Here nothing is judged by its arrival: a late sample
is a row like any other, only read later. A sample that never comes is a hole. More than LIMIT_S without a complete round of a group in the time a
test judges, and the test is NOT JUDGED, neither passed nor failed: a hole can hide a fault as well as make one.

    Rounds   a trace with stamps
    placed() a trace without them (topic, value, arrival): the time of a sample is its place in the row, one per ROUND_S. Late from lost: after a late
             bunch the count of samples catches up with the clock, after a loss it stays behind for good. Which ones of a bunch are lost is
             not known: the stall is taken as one gap, and every later sample is moved by what was lost.
"""
import datetime, os, time

ROUND_S, LIMIT_S = 10, 25


def number(v):
    v = v.strip()
    low = v.lower()
    if low in ("true", "false"):
        return 1.0 if low == "true" else 0.0
    return float(v.replace(",", "."))


def clock(t):
    return datetime.datetime.fromtimestamp(t).strftime("%H:%M:%S")


def gaps(times, start, end, limit=LIMIT_S):
    """[(from, to)] longer than limit that touch start..end; the time before the first and after the last sample counts."""
    t = [x for x in sorted(times)]
    before = [x for x in t if x <= start][-1:] or [start]
    after = [x for x in t if x >= end][:1] or [end]
    t = before + [x for x in t if start < x < end] + after
    return [(a, b) for a, b in zip(t, t[1:]) if b - a > limit]


class Ask:
    """Calls into the EBO machine, every one with a number of its own that the answer must begin with. An answer without it belongs to another call and is
    refused: with a read of the trace file it would bring old rounds again and pass over the new ones (a hole in part of the groups)."""

    def __init__(self, call):
        self.call, self.n, self.refused, self.seen = call, 0, 0, []

    def __call__(self, ps, tries=1):
        """The answer, or "" when none with the right number came. tries > 1 only for questions: a command could be done twice."""
        for _ in range(tries):
            self.n += 1
            tag = f"#{os.getpid()}.{self.n}#"
            out = self.call(f"'{tag}'; {ps}").lstrip()
            if out.startswith(tag):
                return out[len(tag):].lstrip("\r\n")
            if out:
                self.refused += 1; self.seen.append((clock(time.time()), tag, out[:60].split("\n")[0].strip(), len(out)))
        return ""

    def report(self):
        """The answers refused since the last report: each stands once, in the record of the test it fell into."""
        seen, self.seen = self.seen, []
        return "".join(f"\n          answer of another call refused at {t}: asked {tag}, got {head!r} ({n} characters)" for t, tag, head, n in seen)


class Rounds:
    def __init__(self, groups):
        """groups: {group: [points]}; a point may stand in several groups (a clock in each of them)."""
        self.groups = {g: set(p) for g, p in groups.items()}
        self.where = {}
        for g, pts in groups.items():
            for p in pts:
                self.where.setdefault(p, g)
        self.batches = {g: [] for g in groups}           # group -> [(stamp, {point: value})], complete rounds only
        self.open = {g: (None, {}) for g in groups}
        self.short = self.back = 0                       # rounds with a point missing; rounds older than the one before (sent again)

    def feed(self, topic, payload):
        g, _, point = topic.partition("/")
        if g not in self.groups or point not in self.groups[g]:
            return
        try:
            v, st = payload.rsplit("|", 1)
            v, st = number(v), float(st)
        except ValueError:
            return
        st0, have = self.open[g]
        if st0 is not None and (point in have or abs(st - st0) > ROUND_S / 2):     # the next round has begun: a point is missing
            self.short += 1; st0, have = None, {}
        if st0 is None:
            st0, have = st, {}
        have[point] = v; self.open[g] = (st0, have)
        if len(have) == len(self.groups[g]):
            self.open[g] = (None, {})
            b = self.batches[g]
            if b and st0 <= b[-1][0]:
                self.back += 1
            else:
                b.append((st0, have))

    def reached(self, st, groups=None):
        """Every group has a round made at st or later."""
        return all(self.batches[g] and self.batches[g][-1][0] >= st for g in groups or self.groups)

    def newest(self, points=None):
        """{point: value} of the newest round of each group."""
        out = {}
        for g, b in self.batches.items():
            if b:
                out.update(b[-1][1])
        return out if points is None else {p: self.batches[self.where[p]][-1][1][p] for p in points}

    def rows(self, points, after, upto=None):
        """[(stamp, {point: value})]: one row per round of the group that holds most of the points, later than `after`. The other groups are made at
        other seconds of the ten: their round nearest in time. A round that lies more than one lost round away gives no row (holes() says so)."""
        gs = {}
        for p in points:
            gs.setdefault(self.where[p], []).append(p)
        lead = max(gs, key=lambda g: len(gs[g]))
        gs = {lead: [p for p in points if p in self.groups[lead]]}      # a clock that stands in every group: the leading group's own
        for p in points:
            if p not in self.groups[lead]:
                gs.setdefault(self.where[p], []).append(p)
        at = {g: 0 for g in gs}
        out = []
        for st, v in self.batches[lead]:
            if st <= after or (upto is not None and st > upto):
                continue
            row = {p: v[p] for p in gs[lead]}
            for g, ps in gs.items():
                if g == lead:
                    continue
                b = self.batches[g]; i = at[g]
                while i + 1 < len(b) and abs(b[i + 1][0] - st) <= abs(b[i][0] - st):
                    i += 1
                at[g] = i
                if not b or abs(b[i][0] - st) > 1.5 * ROUND_S:
                    row = None; break
                row.update({p: b[i][1][p] for p in ps})
            if row is not None:
                out.append((st, row))
        return out

    def holes(self, start, end):
        """[(from, to, groups)] over all groups; holes that overlap are one."""
        found = sorted((a, b, g) for g, bs in self.batches.items() for a, b in gaps([st for st, _ in bs], start, end))
        out = []
        for a, b, g in found:
            if out and a <= out[-1][1]:
                out[-1] = (out[-1][0], max(b, out[-1][1]), out[-1][2] | {g})
            else:
                out.append((a, b, {g}))
        return [(a, b, len(g)) for a, b, g in out]


def verdict(rounds, start, end):
    """(True, line) when every group is whole from start to end, else (False, line): the test is NOT JUDGED."""
    h = rounds.holes(start, end)
    if h:
        return False, "NOT JUDGED  hole in the trace " + ", ".join(f"from {clock(a)} to {clock(b)} ({b - a:.0f} s, {n} of {len(rounds.groups)} groups)" for a, b, n in h)
    return True, (f"trace whole from {clock(start)} to {clock(end)}: no group more than {LIMIT_S} s without a complete round "
                  f"(incomplete rounds {rounds.short}, sent again {rounds.back}, whole test)")


def placed(arrivals):
    """[time] for the arrivals of ONE point in the order they came, and the number of samples lost for good."""
    if not arrivals:
        return [], 0
    a0 = arrivals[0]
    behind = [a - a0 - ROUND_S * i for i, a in enumerate(arrivals)]
    for i in range(len(behind) - 2, -1, -1):                   # what is made up later was only late
        behind[i] = min(behind[i], behind[i + 1])
    n = [max(0, round(x / ROUND_S)) for x in behind]
    for i in range(1, len(n)):
        n[i] = max(n[i], n[i - 1])
    return [a0 + ROUND_S * (i + k) for i, k in enumerate(n)], n[-1]
