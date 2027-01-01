#!/usr/bin/env python3
"""test.py [--live] [--apt A11] [--short | --full] [--live-like] [test ...] - scripted tests of the apartment block.

Default bench: OFFLINE (autsim.py runs the generated .aut files, bound by make_binds.py; a fresh bench per test).
--live: the programs on the EBO server through the MQTT harness (benchlib.Live; deploy.sh first).
--live-sim: the live bench's own code on a made-up server (no EBO): stalls and losses by STALL=<s>/<every s>, LOSE=<from s>/<s>.
--live-like: offline, but observed only every APT_LIVE_RES (15) cycles like the live bench: proves that the tests'
             timing (fine warp near every judged delay, stimulus read back before the clock starts) holds there.
--short: the long hold delays shortened through their operator values (SHORT_DELAYS; default with --live, --full
         keeps the task's values); every window is computed from the delay in force, the task's values are
         written back at the end of each test and read back.
Each test sets its own starting state (base(): EVERY operator value and test input of the programs to its generator
default, the clock, the warp), drives the plant model, judges pass / fail on simulated time (Site/Clock/Sim_S) with
lower AND upper bounds on every delay, restores what it changed and reads the restore back.
Results: results/<offline|live>/<test>.txt, every run's verdicts appended to
results/<bench>/summary.txt (a running log).

Tests (the task in PROMPT.md, its pass limits table):
  S1 (one apartment + substation): clock stale window cold humid leaks meter curve retn summer dhw
  S2/S3 (all apartments):          bldg_mean shift_rate guard solar bldg_leaks billing disinf monthly agg_fault
  S4 (fans):                       vent
  `s1`, `s2`, `s4`, `all` run the sets. After a --live run the site is left in normal operation (Warp 1,
  Real_Clock 1, read back).
"""
import json, math, os, random, sys, time
from benchlib import Offline, CFG, SIM_S

SIM = "--live-sim" in sys.argv                 # the live code on a made-up server (benchlib.LiveSim): proves the test logic, not the server
LIVE = "--live" in sys.argv or SIM
LIVE_LIKE = "--live-like" in sys.argv
SHORT = "--short" in sys.argv or (LIVE and "--full" not in sys.argv)
APT = sys.argv[sys.argv.index("--apt") + 1] if "--apt" in sys.argv else CFG["apartments"][0]["id"]
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results",
                   "live-sim" if SIM else "live" if LIVE else ("offline-livelike" if LIVE_LIKE else "offline") + ("-short" if SHORT and not LIVE else ""))
os.makedirs(OUT, exist_ok=True)
APTS = CFG["apartments"]
H, D = 3600.0, 86400.0
# hold delays the bench may shorten (operator values; the logic is the same, the task's values are proven offline
# with --full and are what restore() writes back and reads back)
SHORT_DELAYS = {"Apt/Set/Missing_Time": 7200, "Apt/Set/Cold_Delay": 3600, "Apt/Set/Warm_Delay": 3600,
                "Apt/Set/RH_Peak_Delay": 7200, "Apt/Set/Flat_Time": 3600, "Substation/Sub/TV1/TRP_Delay": 1800}


class T:
    """One test: its bench, log lines, checks, a result file."""

    def __init__(self, name, apts=None, fans=False):
        self.name, self.lines, self.ok, self.t0 = name, [], True, time.time()
        if LIVE:
            from benchlib import Live, LiveSim
            self.b = LiveSim(apts or [a for a in APTS if a["id"] == APT], log=self.log) if SIM else Live(log=self.log)
        else:
            self.b = Offline(apts or [a for a in APTS if a["id"] == APT], fans=fans, log=self.log, live_like=LIVE_LIKE)
        self.w0 = None
        self.hit = self.t_stim = 0.0                       # Sim_S of the last event awaited; of the last write, as the program had it
        self.void = []                                     # why this run cannot be judged (a stimulus a stall made too long)
        self.j0, self.j1 = (self.b.stamp() if LIVE else None), None      # the time this test judges: base() and restore() narrow it

    def log(self, s):
        line = f"{time.time() - self.t0:7.1f}s  {s}"
        print(line, flush=True); self.lines.append(line)

    def check(self, cond, what):
        self.log(("PASS  " if cond else "FAIL  ") + what)
        self.ok &= bool(cond)
        return bool(cond)

    def save(self):
        res = "PASSED" if self.ok else "FAILED"
        if LIVE:
            whole, line = self.b.verdict(self.j0, self.j1 or self.b.stamp())
            self.log(line)
            res = res if whole and not self.void else "NOT JUDGED"     # a hole can hide a fault as well as make one
            self.ok &= whole and not self.void
        if not LIVE:                                                   # one cycle = one real second on EBO
            self.lines.append(f"cycles {self.b.b.t} (= {self.b.b.t / 60:.0f} min real time on the server)")
        self.lines.append(f"{self.name}: {res}")
        open(os.path.join(OUT, f"{self.name}.txt"), "w").write("\n".join(self.lines) + "\n")
        print(f"== {self.name}: {res}", flush=True)
        return self.ok

    # --- helpers --------------------------------------------------------------------------------------------
    def set(self, v):
        """Write and wait until every value reads back. t_stim: the simulated time at which the program had it, live from the first round of the
        trace that shows it (the write reached the program at most one round before), never from when this test meant to send it: a stalled
        server lets a test read late and write late."""
        bad = self.b.set_confirm(v)
        self.t_stim = self.b.seen                          # it can have had it up to b.seen_span earlier: near() allows that at its lower limit
        self.log((f"set {v}" if len(v) < 6 else f"set {len(v)} values") + (f"  NOT READ BACK {bad}" if bad else ""))
        if bad:
            self.check(False, f"written values did not arrive: {list(bad)[:5]}")

    def run(self, s):
        self.b.run(s)

    def lasted(self, since, most, what):
        """The stimulus given at `since` ends with the write just made: longer than `most` (a stall held the test up) and the run cannot be judged."""
        n = self.t_stim - since
        self.log(f"{what} lasted {fmt(n)} in the program")
        if n > most:
            self.void.append(what); self.log(f"NOT JUDGED  {what} lasted {fmt(n)}, more than {fmt(most)}: the test wrote late")

    def until(self, cond, max_s, keys, every=None):
        """Run until cond(snap) (or max_s simulated seconds). Returns (elapsed sim s or None, rows); hit: Sim_S of the row that met cond."""
        rows = self.b.run(max_s, every=every, keys=keys, stop=cond)
        hit = next(((t, s) for t, s in rows if cond(s)), None)
        if hit:
            self.hit = self.b.run_t0 + hit[0]
        return (hit[0] if hit else None), rows

    def window(self, el, lo, hi, what):
        """el (sim s from the stimulus) must lie in [lo, hi]: the lower bound proves the delay is there."""
        self.check(el is not None and lo <= el <= hi,
                   f"{what}: after {fmt(el)} (allowed {fmt(lo)} .. {fmt(hi)})")

    def pick(self, res_max):
        """The highest warp (not above the present one) at which one observation is at most res_max sim seconds."""
        return next((w for w in (300, 120, 60, 30, 20, 10, 5, 4, 2, 1)
                     if w <= self.b.warp and w * self.b.obs <= res_max), 1)

    def fine(self, res_max):
        """Lower the warp (before a stimulus whose timing is judged) to pick(res_max); coarse() puts it back."""
        self.w0 = self.w0 or self.b.warp
        w = self.pick(res_max)
        if w != self.b.warp:
            self.b.set_warp(w)

    def coarse(self):
        if self.w0 and self.w0 != self.b.warp:
            self.b.set_warp(self.w0)
        self.w0 = None

    def near(self, cond, lo, hi, keys, what, res_max=None, fast=None, from_write=False, since=None):
        """Wait for cond, expected lo..hi simulated seconds after an event, judged at a resolution that fits the window:
        at the present warp (or `fast`) up to lo minus three observations (cond must stay false there), then at a
        lower warp (one observation <= res_max, default a third of the window) until cond or hi plus two
        observations. The window check allows one observation late. Warp put back. Returns (elapsed, rows).
        The event: from_write: the last write, from when the program had it (t_stim); since: a Sim_S, e.g. self.hit, the event awaited
        before; neither: now, for a window worked out from a value just read."""
        self.b.mark()
        s0 = since if since is not None else self.t_stim if from_write else self.b.sim_s()
        w_in, rows = self.b.warp, []

        def go(up_to, every_keys=keys):
            """Rows until cond or up_to after the event; (elapsed or None). First the rounds a held-up change of the warp passed over."""
            for at, x in self.b.missed(every_keys):
                rows.append((at - s0, x))
                if cond(x):
                    self.hit = at
                    return at - s0
            here = max(self.b.sim_s() - s0, 0) if not rows else rows[-1][0]
            el, new = self.until(cond, max(up_to - here, 0), every_keys)
            off = self.b.run_t0 - s0
            rows.extend((off + tt, x) for tt, x in new)
            return None if el is None else off + el

        if fast and fast > w_in:
            self.b.set_warp(fast)
        pre = lo - 3 * self.b.res
        el = go(pre) if pre > (rows[-1][0] if rows else self.b.sim_s() - s0) else None
        if el is None:
            wf = self.pick(res_max or max(1.0, (hi - lo) / 3))
            if wf != self.b.warp:
                self.b.set_warp(wf)
            slack = self.b.res
            el = go(hi + 2 * slack)
        else:
            slack = 0
        if self.b.warp != w_in:
            self.b.set_warp(w_in)
        # true somewhere between the row before and this one: when a stall held the lower warp up and that span reaches back into the window, the run
        # says neither yes nor no. Too early is too early at any span
        span = rows[-1][0] - rows[-2][0] if el is not None and len(rows) > 1 else 0
        if el is not None and el > hi + slack and el - span <= hi:
            self.void.append(what); self.log(f"NOT JUDGED  {what}: between {fmt(el - span)} and {fmt(el)}: the test looked too coarsely (its lower warp came late)")
        else:
            self.window(el, lo - (self.b.seen_span if from_write else 0), hi + slack, what)
        return el, rows


def fmt(s):
    if s is None:
        return "never"
    return f"{s / H:.2f} h" if s >= 2 * H else f"{s / 60:.1f} min"


# --- known start, restore ---------------------------------------------------------------------------------------
_DEF = {}


def defaults(apts):
    """Every operator value and test input of the programs to its generator default (a test sets
    its own stage, whatever an operator or an earlier test left). Not: the clock settings (Warp, Set_*, Real_Clock,
    WDay_Ofs: a calibration of the server), the per-apartment model values (Sim/Apt/*, from apartments.json)."""
    key = tuple(apts)
    if key in _DEF:
        return _DEF[key]
    import make_apt, make_substation, make_building
    ents = [a for a in APTS if a["id"] in apts]
    progs = [("Site", make_substation.site()), ("Substation/Sub", make_substation.substation()),
             ("Substation/SubSim", make_substation.subsim(ents)), ("Bldg", make_building.building(ents))]
    v = {}
    for path, prog in progs:
        for b in prog.p.all_blocks():
            if b.typ in ("PVR", "PVB") and b.name:
                n = b.full_name.replace("\\", "/")
                if path == "Site" and n.startswith("Clock/"):
                    continue
                v[f"{path}/{n}"] = float(b.params[0])
    ap, sm = make_apt.apt(), make_apt.sim()
    for a in apts:
        for prog, sub in ((ap, "Apt"), (sm, "Sim")):
            for b in prog.p.all_blocks():
                n = b.full_name.replace("\\", "/")
                if b.typ in ("PVR", "PVB") and b.name and not (sub == "Sim" and n.startswith("Apt/")):
                    v[f"Apts/{a}/{sub}/{n}"] = float(b.params[0])
    _DEF[key] = v
    return v


def delays(apts):
    """The shortened hold delays (--short), for these apartments."""
    if not SHORT:
        return {}
    out = {}
    for k, val in SHORT_DELAYS.items():
        if k.startswith("Apt/"):
            out.update({f"Apts/{a}/{k}": val for a in apts})
        else:
            out[k] = val
    return out


def dly(k, a=APT):
    """The delay in force: shortened (--short) or the task's."""
    full = f"Apts/{a}/{k}" if k.startswith("Apt/") else k
    if SHORT and k in SHORT_DELAYS:
        return float(SHORT_DELAYS[k])
    return defaults([a])[full]


def base(t, apts, warp=60, hour=12.0, wday=1, mday=1, month=1, settle=2 * H, extra=None):
    v = dict(defaults(apts)); v.update(delays(apts))
    v.update(extra or {})
    t.b.set_warp(warp)
    t.set(v)
    t.b.set_clock(hour, wday, mday, month)
    t.run(settle)
    if SHORT:
        t.log(f"short delays in force: {SHORT_DELAYS}")
    if LIVE:
        t.j0 = t.b.stamp()


def restore(t, apts):
    if LIVE:
        t.j1 = t.b.stamp()
    v = defaults(apts)
    t.b.set_confirm(v); t.run(2 * t.b.warp)
    keys = t.b.traced(list(v)) if LIVE else list(v)
    s = t.b.snap(keys)
    bad = {k: s[k] for k in keys if not isinstance(s[k], float) or abs(s[k] - v[k]) > 1e-4}
    blind = len(v) - len(keys)
    t.check(not bad, f"restore read back ({len(keys)} operator values and test inputs at the task's / generator "
            f"defaults" + (f"; {blind} more written twice, not traced" if blind else "") + ")" +
            (f": differ {bad}" if bad else ""))


def A(a, x):
    return f"Apts/{a}/{x}"


# =================================================================================================================
# S1 - one apartment and the substation
# =================================================================================================================
CK = "Site/Clock/"


def t_clock(t, a=APT):
    """(A6) local time with DST from the server's clock, the weekday right across a month's first day
    and midnight, 31 December -> 1 January, a leap day; a daylight saving jump or a clock set is never a new day.
    Offline the clock blocks are driven with Europe/Helsinki local time; live the server's own clock is compared with
    the Windows clock of the server machine (and the weekday numbering of the WDAY block found: WDay_Ofs)."""
    base(t, [a], settle=60)
    k = [CK + x for x in ("Hour", "WDay", "MDay", "Month", "Day_Num", "Month_Num", "Hour_Num")]
    if LIVE:
        return live_clock(t, k)
    from datetime import datetime, timedelta, timezone
    from zoneinfo import ZoneInfo
    tz, b = ZoneInfo("Europe/Helsinki"), t.b
    b.set_warp(1)

    def walk(utc, n):                     # the clock blocks give UTC (as EBO's do); the program makes local time
        rows = []
        for i in range(n):
            u = utc + timedelta(seconds=i); lt = u.astimezone(tz)
            b.b.clk.update(HOUR=u.hour, MINUTE=u.minute, SECOND=u.second, WDAY=u.isoweekday(), DATE=u.day,
                           MONTH=u.month)
            b.b.step()
            rows.append((lt, b.snap(k)))
        return rows

    t.set({CK + "Real_Clock": 1})
    U = lambda *x: datetime(*x, tzinfo=timezone.utc)
    for what, utc, d_day, d_mon, want in (
            ("last Sunday of March 02:59:50 -> 04:00:10 (DST on)", U(2027, 3, 28, 0, 59, 50), 0, 0, (4.0, 7, 28, 3)),
            ("last Sunday of October 03:59:50 -> 03:00:10 (DST off)", U(2027, 10, 31, 0, 59, 50), 0, 0, (3.0, 7, 31, 10)),
            ("Sunday 28 Feb 23:59:50 -> Monday 1 March", U(2027, 2, 28, 21, 59, 50), 1, 1, (0.0, 1, 1, 3)),
            ("31 December 23:59:50 -> Friday 1 January", U(2026, 12, 31, 21, 59, 50), 1, 1, (0.0, 5, 1, 1)),
            ("leap year: 28 Feb 2028 23:59:50 -> Tuesday 29 Feb", U(2028, 2, 28, 21, 59, 50), 1, 0, (0.0, 2, 29, 2)),
            ("UTC midnight under local 29 Feb 01:59:50 -> 02:00:10: no new day", U(2028, 2, 28, 23, 59, 50), 0, 0,
             (2.0, 2, 29, 2))):
        y0 = (utc - timedelta(seconds=30)).astimezone(tz).year         # the year counter, as an operator sets it
        t.set({CK + "Set_Year": y0, CK + "Set_Now": 1}); b.b.step(); t.set({CK + "Set_Now": 0}); b.b.step()
        walk(utc - timedelta(seconds=30), 25)                          # arrive (the date may change here)
        rows = walk(utc, 20)
        s0, s1 = rows[0][1], rows[-1][1]
        got = (s1[k[0]], s1[k[1]], s1[k[2]], s1[k[3]])
        t.check(abs(got[0] - want[0]) < 0.01 and got[1:] == want[1:] and s1[k[4]] - s0[k[4]] == d_day and
                s1[k[5]] - s0[k[5]] == d_mon,
                f"{what}: hour {got[0]:.3f} weekday {got[1]:.0f} date {got[2]:.0f}.{got[3]:.0f} (want "
                f"{want[0]}, {want[1]}, {want[2]}.{want[3]}), new days {s1[k[4]] - s0[k[4]]:.0f} (want {d_day}), "
                f"new months {s1[k[5]] - s0[k[5]]:.0f} (want {d_mon})")
        if "December" in what:
            t.check(b.get(CK + "Year") == y0 + 1, f"New Year: year {b.get(CK + 'Year'):.0f} (want {y0 + 1})")
    # simulated clock: a set to the same date is no new day; a set to another date is one
    t.set({CK + "Real_Clock": 0})
    b.set_clock(10.0, 3, 5, 1); n0 = b.get(k[4])
    b.set_clock(15.0, 3, 5, 1)
    t.check(b.get(k[4]) == n0 and abs(b.get(k[0]) - 15) < 0.01, "simulated clock set to another hour of the same "
            "date: no new day")
    b.set_clock(15.0, 4, 6, 1)
    t.check(b.get(k[4]) == n0 + 1, "simulated clock set to the next date: one new day")
    restore(t, [a])


def live_clock(t, k):
    """Live: Real_Clock 1, Warp 1 -> the Site clock must show the server machine's local time (DST from Windows)."""
    t.b.set_warp(1)
    t.set({CK + "Real_Clock": 1})
    t.run(5)
    out = t.b.sh("$d = Get-Date; \"$($d.Hour) $($d.Minute) $([int]$d.DayOfWeek) $($d.Day) $($d.Month)\"")
    s = t.b.snap(k)
    try:
        hh, mi, dow, day, mon = (int(x) for x in out.split()[-5:])
    except ValueError:
        return t.check(False, f"no time from Windows: {out!r}")
    iso = 7 if dow == 0 else dow
    t.log(f"Windows {hh:02d}:{mi:02d} weekday {iso} {day}.{mon}; Site hour {s[k[0]]:.3f} weekday {s[k[1]]} "
          f"{s[k[2]]:.0f}.{s[k[3]]:.0f}")
    t.check(abs(s[k[0]] - (hh + mi / 60)) < 3 / 60 or abs(s[k[0]] - (hh + mi / 60)) > 23.9,
            "Site hour = the server's local time (DST included)")
    t.check(s[k[2]] == day and s[k[3]] == mon, "Site date = the server's")
    if not t.check(s[k[1]] == iso, "Site weekday = the server's (1 Monday .. 7 Sunday)"):
        ofs = t.b.get(CK + "WDay_Ofs")
        t.log(f"set Site/Clock/WDay_Ofs to {(ofs + iso - s[k[1]] + 3) % 7 - 3:.0f} (now {ofs}) and run `clock` again")
    t.set({CK + "Real_Clock": 0})
    restore(t, [APT])


# Age and the flag come from different trace rounds live: the age read beside a fresh flag can be up to one
# observation old (seen: missing at age 118.4 min for 120). The program's own consistency is the
# 'exactly while' check below; offline the skew is 0.
SKEW = 1.0 if LIVE else 0.0


def t_stale(t, a=APT):
    """(1) reports stop -> stale at 45 min, missing at 6 h, value excluded, alarm only at missing."""
    base(t, [a])
    stale_t, miss_t = dly("Apt/Set/Stale_Time", a), dly("Apt/Set/Missing_Time", a)
    k = [A(a, x) for x in ("Apt/Sensor/Age", "Apt/Sensor/Stale", "Apt/Sensor/Missing", "Apt/Sensor/T_Valid",
                           "Apt/Bldg/T_Use", "Apt/Bldg/Any_Alarm", "Apt/Inputs/T")] + ["Bldg/Agg/N_Valid"]
    s = t.b.snap(k)
    t.check(s[k[3]] == 1 and s[k[4]] > 0 and s[k[7]] == 1, f"start: valid, T_Use {s[k[4]]:.2f}, N_Valid {s[k[7]]}")
    t.set({A(a, "Sim/Test/Drop"): 1})
    age0 = t.b.get(k[0])                                               # the last report was age0 ago
    el, rows = t.near(lambda s: s[k[1]] == 1, stale_t - age0 - 600, stale_t - age0 + 60, k, "stale after the stop",
                      res_max=60)
    st_age = rows[-1][1][k[0]] if el is not None else None
    t.check(st_age is not None and stale_t - SKEW * t.b.res <= st_age <= stale_t + 60 + t.b.res,
            f"stale seen at age {fmt(st_age)} (limit {fmt(stale_t)})")
    rows += t.b.missed(k)                                              # made while the change of the warp was on its way
    a1 = t.b.get(k[0])
    el, r2 = t.near(lambda s: s[k[2]] == 1, miss_t - a1 - 600, miss_t - a1 + 60, k, "missing after the stop",
                    res_max=60)
    rows += r2
    m_age = r2[-1][1][k[0]] if el is not None else None
    t.check(m_age is not None and miss_t - SKEW * t.b.res <= m_age <= miss_t + 60 + t.b.res,
            f"missing seen at age {fmt(m_age)} (limit {fmt(miss_t)})")
    marg = 2 * 60 * t.b.obs                                            # skew between two traced values (live)
    t.check(all((r[k[1]] == 1) == (r[k[0]] > stale_t) for _, r in rows if abs(r[k[0]] - stale_t) > marg),
            "Stale exactly while age > Stale_Time (every sample away from the edge)")
    t.check(all((r[k[2]] == 1) == (r[k[0]] > miss_t) for _, r in rows if abs(r[k[0]] - miss_t) > marg),
            "Missing exactly while age > Missing_Time")
    sl = [r for _, r in rows if r[k[1]] == 1 and r[k[2]] == 0]
    t.check(sl and all(r[k[3]] == 0 and r[k[4]] == -99 for r in sl) and all(r[k[7]] == 0 for r in sl[2:]),
            "while stale: T_Valid 0, T_Use -99 (excluded); building N_Valid 0 (one binding cycle later)")
    t.check(sl and all(r[k[5]] == 0 for r in sl), f"no alarm while only stale ({len(sl)} samples)")
    held = {round(r[k[6]], 3) for r in sl}
    t.check(len(held) == 1, f"value held for display while stale: {held}")
    t.run(2 * t.b.res)
    t.check(t.b.get(k[2]) == 1 and t.b.get(k[5]) == 1, "missing -> Any_Alarm (sensor silent)")
    t.set({A(a, "Sim/Test/Drop"): 0})
    el, _ = t.until(lambda s: s[k[1]] == 0 and s[k[3]] == 1, 30 * 60, k)
    t.window(el, 0, 11 * 60 + t.b.res, "reports back -> valid again")
    restore(t, [a])


def t_window(t, a=APT):
    """(2) a 2 K drop in 10 min -> window flag on, off after 60 min."""
    base(t, [a], settle=3 * H)
    k = [A(a, x) for x in ("Apt/Sensor/Window", "Apt/Inputs/T", "Apt/Bldg/T_Use", "Sim/Model/T")]
    t0 = t.b.get(A(a, "Sim/Model/T"))
    t.fine(60)
    t.set({A(a, "Sim/Test/T_Force"): round(t0 - 2.0, 2)})          # the next report reads 2 K lower
    t.near(lambda s: s[k[0]] == 1, 0, 20 * 60, k, "window flag after a 2 K drop", res_max=60, from_write=True)
    flag = t.hit
    seen = SKEW * t.b.res          # the flag came on up to one observation before it was seen (live 58.7 min)
    t.check(t.b.get(k[2]) == -99, "window open: T_Use -99 (left out of the building temperature)")
    t.near(lambda s: s[k[0]] == 0, 59 * 60 - seen, 61 * 60, k, "window flag off (held 60 min)", res_max=60, since=flag)
    t.coarse()
    t.set({A(a, "Sim/Test/T_Force"): -99})
    t.run(30 * 60)
    t.check(t.b.get(k[0]) == 0, "temperature back up: no new window flag")
    restore(t, [a])


def t_cold(t, a=APT):
    """(3) 19.5 degC -> too cold after 6 h, not at 5 h 50 min; only in the heating season. Too warm the same way."""
    base(t, [a])
    for what, val, lim, flag in (("too cold", 19.5, "Apt/Set/Cold_Delay", "Too_Cold"),
                                 ("too warm", 25.5, "Apt/Set/Warm_Delay", "Too_Warm")):
        dl = dly(lim, a)
        k = [A(a, "Apt/Comfort/" + flag), A(a, "Apt/Bldg/Any_Alarm"), A(a, "Apt/Inputs/T")]
        t.fine(120)                                                         # the report's moment to 2 min
        t.set({A(a, "Sim/Test/T_Force"): val})
        t.until(lambda s: abs(s[k[2]] - val) < 0.2, 11 * 60, k)            # the first report at the value
        t.check(abs(t.b.get(k[2]) - val) < 0.2, f"sensor reads {t.b.get(k[2]):.2f}")
        el, rows = t.near(lambda s: s[k[0]] == 1, dl - 10 * 60, dl + 2 * 60, k,
                          f"{what} alarm ({fmt(dl)} delay; none at {fmt(dl - 600)})", res_max=120, since=t.hit)
        t.coarse()
        t.check(rows and rows[-1][1][k[1]] == 1, "Any_Alarm follows")
        t.set({A(a, "Sim/Test/T_Force"): -99}); t.run(30 * 60)
        t.check(t.b.get(k[0]) == 0, f"{what}: back to normal, alarm cleared")
    # outside the heating season: no comfort alarm
    dl = dly("Apt/Set/Cold_Delay", a)
    t.set({"Substation/Sub/TV1/Heat_Enable": 0, A(a, "Sim/Test/T_Force"): 19.5})
    el, _ = t.until(lambda s: s[A(a, "Apt/Comfort/Too_Cold")] == 1, dl + H, [A(a, "Apt/Comfort/Too_Cold")])
    t.check(el is None, f"heating off: 19.5 degC for {fmt(dl + H)} gives no too-cold alarm")
    restore(t, [a])


def t_humid(t, a=APT):
    """(4) 65 %RH for 7 days -> humidity alarm; a 2 h shower peak at 85 %RH -> none; 80 % for 24 h -> peak alarm.
    The moisture excess (indoor - outdoor absolute humidity, 7-day mean > 4 g/m3) comes with the 65 % week."""
    base(t, [a], hour=23.9, settle=10 * 60)
    k = [A(a, x) for x in ("Apt/Comfort/RH_Mean_High", "Apt/Comfort/RH_Peak_High", "Apt/Comfort/Humid_High",
                           "Apt/Comfort/RH_7d", "Apt/Comfort/RH_7d_Full", "Apt/Comfort/Moist_Excess",
                           "Apt/Comfort/AH_7d")]
    t.set({A(a, "Apt/Set/History_Reset"): 1}); t.run(2 * t.b.warp)
    t.set({A(a, "Apt/Set/History_Reset"): 0})
    # the shower peak first: 2 h, but 20 min under the peak delay in force (short mode: the delay IS 2 h, and live a
    # write lands before it is seen, so a 2 h peak tripped the 2 h alarm)
    shower = min(2 * H, dly("Apt/Set/RH_Peak_Delay", a) - 20 * 60)
    t.fine(100)         # the shower ends with a write: at warp 60 it landed 27 min late and the 2 h peak delay ran out
    t.set({A(a, "Sim/Test/RH_Force"): 85}); wet = t.t_stim
    rows = t.b.run(shower, keys=k)
    t.check(all(s[k[2]] == 0 and s[k[5]] == 0 for _, s in rows), f"{fmt(shower)} at 85 %RH: no humidity or moisture alarm")
    t.set({A(a, "Sim/Test/RH_Force"): 65}); held = t.b.missed(k)
    t.lasted(wet, dly("Apt/Set/RH_Peak_Delay", a) - 5 * 60, "the shower")
    rows = t.b.run(20 * 60, keys=k)                                     # the last report of the shower holds up to 10 min
    t.check(all(s[k[2]] == 0 for _, s in held + rows), "none until its end and in the 20 min after it")
    t.coarse()
    due = (24 - t.b.get("Site/Clock/Hour")) * H + 6 * D               # the 7th midnight: the 7th daily mean
    el, rows = t.near(lambda s: s[k[0]] == 1, due - 30 * 60, due + H, k, "7-day mean above 60 %RH (at the 7th "
                      "midnight)", res_max=20 * 60, fast=300)
    t.check(all(s[k[0]] == 0 for tt, s in rows if tt < due - H), "no mean alarm before 7 full days")
    t.check(t.b.get(k[1]) == 0, "65 % is below the 75 % peak limit: no peak alarm")
    t.check(t.b.get(k[5]) == 1, f"moisture excess with the 7-day mean: {t.b.get(k[6]):.1f} g/m3 (limit 4)")
    dl = dly("Apt/Set/RH_Peak_Delay", a)
    t.fine(240)
    t.set({A(a, "Sim/Test/RH_Force"): 80})
    t.near(lambda s: s[k[1]] == 1, dl - 10 * 60, dl + 12 * 60, k, f"80 %RH -> peak alarm after {fmt(dl)}", res_max=240, from_write=True)
    t.coarse()
    restore(t, [a])
    t.set({A(a, "Apt/Set/History_Reset"): 1}); t.run(2 * t.b.warp); t.set({A(a, "Apt/Set/History_Reset"): 0})


def t_leaks(t, a=APT):
    """(5) running toilet 6 l/h within 3 h 15 min; burst 25 l/min within 6 min; a normal day: no alarm in 48 h;
    drip 3 l/h found by the night rule only; wet sensor at once."""
    k = [A(a, "Apt/Leak/" + x) for x in ("Leak_Running", "Leak_Burst", "Leak_Night", "Leak_Type", "Leak_Lost",
                                         "Leak_Since")] + [A(a, "Apt/Leak/Leak_Wet_On"), A(a, "Apt/Bldg/Leak"),
                                                           A(a, "Apt/Bldg/W_Day")]
    base(t, [a], hour=0.0, settle=10 * 60)
    since0 = t.b.get(k[5])
    rows = t.b.run(48 * H, keys=k)
    t.check(all(s[k[3]] == 0 for _, s in rows) and t.b.get(k[5]) == since0,
            f"normal use 48 h (showers, flushes, taps, dishwasher, laundry; {max(s[k[8]] for _, s in rows):.0f} l on "
            f"the busiest day): no leak alarm (none sampled, Leak_Since unchanged)")
    t.set({A(a, "Sim/Test/Leak"): 2})                                   # running toilet 6 l/h
    t.near(lambda s: s[k[0]] == 1, 2 * H + 45 * 60, 3 * H + 15 * 60, k, "running toilet 6 l/h detected", res_max=600, from_write=True)
    t.set({A(a, "Sim/Test/Leak"): 0}); t.run(H)
    t.check(t.b.get(k[0]) == 0, "running toilet stopped: alarm clears")
    t.fine(60)
    t.set({A(a, "Sim/Test/Use_Off"): 1})   # nobody else draws water: a 10 min shower in the count gave 32 l/min once, rightly counted
    t.set({A(a, "Sim/Test/Leak"): 3})                                   # burst 25 l/min
    t.near(lambda s: s[k[1]] == 1, 4 * 60, 6 * 60 + 60, k, "burst 25 l/min detected", res_max=60, from_write=True)
    # Leak_Lost counts from the detection, which is up to one observation before it is seen, and the 10 min run
    # overshoots by the read time (live 299 l "in 10 min"): judge the counting rate over the measured time
    # The litres at the start of the count belong to the time since the detection as the program had it (t.hit, one round sooner at most): a stall
    # can make the 60 s many minutes
    # The cycle of the detection itself still shows the litres since an older start (the stored start value comes one cycle later): start after it
    found = t.hit; t.run(60); s1 = t.b.snap([k[4], SIM_S]); most = 25 * (s1[SIM_S] - found + t.b.res + 60) / 60 + 5; t.run(20 * 60); s2 = t.b.snap([k[4], SIM_S])
    rate = (s2[k[4]] - s1[k[4]]) / max(1.0, s2[SIM_S] - s1[SIM_S]) * 60
    t.check(24 <= rate <= 26.5 and s1[k[4]] <= most,
            f"litres lost since detection counted: {s2[k[4]] - s1[k[4]]:.0f} l in "
            f"{(s2[SIM_S] - s1[SIM_S]) / 60:.1f} min = {rate:.1f} l/min (25), {s1[k[4]]:.0f} l at the start of the count (at most {most:.0f})")
    t.set({A(a, "Sim/Test/Leak"): 0, A(a, "Sim/Test/Use_Off"): 0}); t.run(H)
    since1 = t.b.get(k[5])
    t.set({A(a, "Sim/Test/Use_Lpm"): 15}); fill = t.t_stim; el, _ = t.until(lambda s: s[k[1]] == 1, 10 * 60, k)
    t.set({A(a, "Sim/Test/Use_Lpm"): 0}); held = t.b.missed(k)          # the rounds while the end of the fill was on its way
    t.lasted(fill, 25 * 60, "the bath fill")                            # 12 l/min for 30 min is a burst by the rule
    after = t.b.run(H, keys=k)
    t.check(el is None and all(s[k[1]] == 0 for _, s in held + after) and t.b.get(k[5]) == since1, "bath fill 15 l/min for 10 min: no burst alarm")
    t.set({A(a, "Sim/Test/Wet"): 1}); el, _ = t.until(lambda s: s[k[6]] == 1, 5 * 60, k)
    t.window(el, 0, 2 * t.b.res, "wet leak sensor: immediate (within two observations of the write)")
    t.set({A(a, "Sim/Test/Wet"): 0}); t.run(10 * 60)
    t.coarse()
    # drip: the night rule only, on the third night
    t.b.set_clock(6.0, 1, 2, 1)
    t.run(D)                                                           # one clean night: the night count is 0
    t.check(t.b.get(A(a, "Apt/Leak/Nights_Flow")) == 0, "night count 0 after a clean night")
    t.set({A(a, "Sim/Test/Leak"): 1})
    # due from the clock after the write: the 05:00 that ends the 3rd night (seen live: a write can land hours late)
    now = t.b.snap(["Site/Clock/Hour", SIM_S]); h0 = now["Site/Clock/Hour"]
    due = ((24 - h0) + 5) * H + 2 * D if h0 > 5 else (5 - h0) * H + 2 * D
    el, rows = t.near(lambda s: s[k[2]] == 1, due - H, due + H, k, "drip 3 l/h: night flow on the 3rd night "
                      "(05:00)", res_max=30 * 60, fast=120, since=now[SIM_S])
    t.check(all(s[k[0]] == 0 for _, s in rows), "drip never taken for a running toilet (gaps > 15 min)")
    restore(t, [a])


def t_meter(t, a=APT):
    """Water history survives a meter swap (offset on replacement); battery low; sensor fault on a flat line."""
    W_ = A(a, "Apt/Water/")
    base(t, [a], hour=6.0, settle=6 * H)
    k = [W_ + x for x in ("Cold_Total", "Hot_Total", "Cold_Day", "Cold_Swap", "Cold_Auto_Offset")]
    s0 = t.b.snap(k)
    t.check(s0[k[0]] > 20, f"cold meter running: {s0[k[0]]:.0f} l")
    # from the count before the swap on, every row: without s0 in the list a lost offset (141 -> 12 l) passed, the rows after it only rise
    t.set({A(a, "Sim/Test/Meter_Swap"): 1}); rows = t.b.run(t.b.warp, keys=k); t.set({A(a, "Sim/Test/Meter_Swap"): 0})
    rows += t.b.missed(k); rows += t.b.run(3 * H, keys=k)
    tot = [s0[k[0]]] + [r[k[0]] for _, r in rows]
    t.check(all(tot[i + 1] >= tot[i] for i in range(len(tot) - 1)), f"Cold_Total never falls across the swap "
            f"({s0[k[0]]:.0f} -> {tot[-1]:.0f} l)")
    t.check(rows[-1][1][k[4]] >= s0[k[0]] - 2, f"offset taken: {rows[-1][1][k[4]]:.0f} l")
    t.check(rows[-1][1][k[2]] >= s0[k[2]], f"day litres keep counting: {s0[k[2]]:.0f} -> {rows[-1][1][k[2]]:.0f} l")
    kb = [A(a, "Apt/Sensor/Batt_Low")]
    t.fine(120)              # slow down BEFORE the stimulus: a warp change at warp 60 costs ~10 simulated minutes
    t.set({A(a, "Sim/Test/Batt_Force"): 15})
    t.near(lambda s: s[kb[0]] == 1, 0, 11 * 60, kb, "battery 15 % (< 20): battery low at the next report", res_max=120, from_write=True)
    fl = dly("Apt/Set/Flat_Time", a)
    kf = [A(a, "Apt/Sensor/T_Flat")]
    # a clear step first, so the flat reference is a known report (with noise +-0.1 K and a band of 0.05 K, three or
    # four reports in a row can stay in the band: live the fault came 35 min early), then the sensor sticks there
    kt = [A(a, "Apt/Inputs/T")]
    tf = round(t.b.get(A(a, "Sim/Model/T")) + 0.5, 2)
    t.set({A(a, "Sim/Test/Batt_Force"): -1, A(a, "Sim/Test/T_Force"): tf})
    t.until(lambda s: abs(s[kt[0]] - tf) < 0.15, 11 * 60, kt); step = t.hit
    t.set({A(a, "Sim/Test/Stuck"): 1, A(a, "Sim/Test/T_Force"): -99})
    # lower bound 20 min early: the step report can be up to one observation before it was seen
    t.near(lambda s: s[kf[0]] == 1, fl - 20 * 60, fl + 20 * 60, kf, f"stuck value (reports go on): flat-line fault "
           f"after {fmt(fl)}", res_max=300, since=step)
    t.check(t.b.get(A(a, "Apt/Sensor/T_Valid")) == 0 and t.b.get(A(a, "Apt/Sensor/Stale")) == 0,
            "flat: value not used, though not stale")
    t.set({A(a, "Sim/Test/Stuck"): 0}); t.run(30 * 60)
    t.check(t.b.get(kf[0]) == 0, "value moves again: flat-line fault clears by itself")
    restore(t, [a])


CURVE = {-20: 59, 0: 41, 10: 30}


def per_s(rows, key, warp):
    """Largest change of `key` per real second between two samples (a sample per cycle offline, sparser live)."""
    return max((abs(rows[i + 1][1][key] - rows[i][1][key]) / max(1.0, (rows[i + 1][0] - rows[i][0]) / warp)
                for i in range(len(rows) - 1)), default=0.0)


def t_curve(t, a=APT):
    """(6) outdoor -20 / 0 / +10 -> supply 59 / 41 / 30 +-1 K; set value step settles within 10 min (real time);
    a 3 s spike of -40 degC moves the valve by at most 2 %, manual -> automatic without a step
    towards more heating; high limit 75 trips, latched, beats manual, bumpless after reset."""
    S = "Substation/Sub/TV1/"
    k = ["Substation/SubSim/Model/TS", S + "TS_SP", S + "TV1_Cmd", S + "HL_Trip", "Substation/Sub/Outdoor/OT_F",
         S + "TS_Bad", S + "TS_Good"]
    base(t, [a], extra={"Bldg/Comp/Comp_Enable": 0})
    w = t.b.warp
    for ot, want in CURVE.items():
        t.set({"Site/Env/OT_Set": ot})
        t.b.set_warp(300); t.run(14 * H); t.b.set_warp(w)               # outdoor filter tau 2 h (warped)
        t.run(5 * 60 * w)                                               # the supply loop follows in real time
        rows = t.b.run(10 * 60 * w, keys=k, every=w * 10)               # 10 real minutes
        sp_ok = all(abs(s[k[1]] - want) <= 1 for _, s in rows)
        ts_ok = all(abs(s[k[0]] - want) <= 1 for _, s in rows)
        t.check(sp_ok and ts_ok, f"outdoor {ot}: set value {rows[-1][1][k[1]]:.1f}, supply {rows[-1][1][k[0]]:.1f} "
                f"(want {want} +-1 for 10 min)")
    # loop speed in real time: +5 K step of the set value
    t.set({"Site/Env/OT_Set": 0}); t.b.set_warp(300); t.run(14 * H); t.b.set_warp(w)
    t.run(5 * 60 * w)                                                  # the supply loop settles in real time
    t.set({S + "Shift_Man": 5})
    rows = t.b.run(15 * 60 * w, keys=k, every=w)
    sp = rows[-1][1][k[1]]
    settle = next((tt for tt, s in rows if all(abs(x[k[0]] - sp) <= 1 for t2, x in rows if t2 >= tt)), None)
    settle = None if settle is None else settle + t.b.run_t0 - t.t_stim                      # from when the program had the step
    t.check(settle is not None and settle / w <= 600, f"+5 K step: supply within 1 K of {sp:.1f} after "
            f"{(settle or 0) / w:.0f} s real (limit 600 s); overshoot {max(s[k[0]] for _, s in rows) - sp:.1f} K")
    t.set({S + "Shift_Man": 0}); t.run(6 * 60 * w)                     # 6 real minutes: the loop settled
    # a 3 s spike of -40 degC on the supply sensor (made by the model, so its length does not depend on the bench)
    v0 = t.b.get(k[2])
    t.set({"Substation/SubSim/Test/TS_Spike": 3})
    rows = t.b.run(60 * w, keys=k, every=w)
    t.set({"Substation/SubSim/Test/TS_Spike": 0})
    dv = max(abs(s[k[2]] - v0) for _, s in rows)
    t.check(dv <= 2 and all(s[k[5]] == 0 for _, s in rows) and min(s[k[6]] for _, s in rows) > 0,
            f"3 s spike of -40 degC: valve moved {dv:.2f} % (<= 2), no sensor fault, the loop saw only good values "
            f"(lowest {min(s[k[6]] for _, s in rows):.1f})")
    # manual 60 % for 2 min (the supply runs hot), then automatic: no step towards more heating
    t.set({S + "TV1_Man": 60}); t.run(120 * w)
    t.set({S + "TV1_Man": -1})
    rows = t.b.run(120 * w, keys=k, every=w)
    ups = max((rows[i + 1][1][k[2]] - rows[i][1][k[2]]) for i in range(len(rows) - 1))
    t.check(rows[0][1][k[2]] <= 60.5 and ups <= 2 and rows[-1][1][k[2]] < 60,
            f"manual 60 % -> automatic: starts at {rows[0][1][k[2]]:.1f} %, largest rise {ups:.2f} % per sample, "
            f"closes towards the set value ({rows[-1][1][k[2]]:.1f} % after 2 min)")
    t.run(5 * 60 * w)
    # high limit, against manual
    t.set({"Substation/SubSim/Test/TS_Ofs": 40})                       # the sensor reads 40 K high: > 75
    el, _ = t.until(lambda s: s[k[3]] == 1, max(10, 4 * t.b.obs) * w, k)
    t.check(el is not None, "supply reading above 75: high limit trips")
    t.set({S + "TV1_Man": 60}); t.run(5 * w)
    t.check(t.b.get(k[2]) == 0 and t.b.get(S + "HL_Acting") == 1, "manual 60 % while tripped: valve command 0, "
            "HL_Acting shown")
    t.set({S + "TV1_Man": -1, "Substation/SubSim/Test/TS_Ofs": 0}); t.run(10 * w)
    t.check(t.b.get(k[3]) == 1 and t.b.get(k[2]) == 0, "reading normal again: still latched, valve 0")
    t.set({S + "HL_Reset": 1}); t.run(2 * w); t.set({S + "HL_Reset": 0})
    rows = t.b.run(30 * w, keys=k, every=w)
    st = per_s(rows, k[2], w)
    t.check(rows[-1][1][k[3]] == 0 and st <= 10, f"reset: released, no valve step above 10 % (largest {st:.1f} % "
            f"per second)")
    restore(t, [a])


def t_retn(t, a=APT):
    """Primary return supervision: > 45 degC for 1 h in the heating season -> alarm; not outside it."""
    S = "Substation/Sub/TV1/"
    k = [S + "TRP_High", "Substation/SubSim/Model/TRP", S + "Heat_On"]
    base(t, [a])
    dl = dly("Substation/Sub/TV1/TRP_Delay", a)
    trp = t.b.get(k[1])
    t.check(trp < 43, f"start: primary return {trp:.1f} degC, no alarm")
    t.fine(60)
    t.set({"Substation/SubSim/Test/TRP_Add": 50 - trp})
    t.near(lambda s: s[k[0]] == 1, dl - 2 * 60, dl + 2 * 60, k, f"primary return 50 degC: alarm after {fmt(dl)}",
           res_max=60, from_write=True)
    t.coarse()
    t.set({"Substation/Sub/TV1/Heat_Enable": 0}); t.run(10 * 60)
    t.check(t.b.get(k[0]) == 0 and t.b.get(k[2]) == 0, "heating off: no primary return alarm")
    el, _ = t.until(lambda s: s[k[0]] == 1, dl + H, k)
    t.check(el is None, f"heating off, return still 50 degC for {fmt(dl + H)}: no alarm")
    restore(t, [a])


def t_summer(t, a=APT):
    """(7) summer shut-off on the 24 h mean (> 17 on, < 15 off) and the Monday 10:00 exercise."""
    S = "Substation/Sub/"
    k = [S + "Outdoor/Summer", S + "TV1/Heat_On", S + "TV1/P1_Cmd", S + "TV1/TV1_Cmd", S + "TV1/Ex_Run",
         S + "Outdoor/OT_24h", "Site/Clock/Hour", "Site/Clock/WDay"]
    base(t, [a], hour=12.0, wday=3)
    t.b.set_warp(300)                                                  # the 24 h means: days, not seconds
    t.set({"Site/Env/OT_Set": 16}); rows = t.b.run(30 * H, keys=k, every=H)
    t.check(all(s[k[0]] == 0 for _, s in rows), f"24 h mean 16 (between 15 and 17): heating stays on")
    t.set({"Site/Env/OT_Set": 20})
    el, rows = t.until(lambda s: s[k[0]] == 1, 30 * H, k)
    t.window(el, 3 * H, 25 * H, f"24 h mean above 17 -> summer")
    t.run(H)
    s = t.b.snap(k)
    t.check(s[k[1]] == 0 and s[k[2]] == 0 and s[k[3]] == 0, "summer: heating off, pump off, valve shut")
    t.fine(60)            # slow down BEFORE the clock jump: at warp 60 the jump was 12+ min old when seen (live)
    t.b.set_clock(9.8, 1, 8, 1)                                        # Monday 09:48
    rows = t.b.run(30 * 60, keys=k)
    ex = [r for _, r in rows if r[k[4]] == 1]
    t.check(ex and min(r[k[6]] for r in ex) >= 10.0 and max(r[k[6]] for r in ex) <= 10.0 + 5 / 60 + 0.02,
            f"exercise from 10:00 for 5 min: {len(ex)} samples, hours {[round(r[k[6]], 3) for r in ex][:3]}..")
    t.check(ex and all(r[k[2]] == 1 for r in ex), "pump on during the exercise")
    t.check(any(r[k[3]] >= 99 for r in ex) and ex[-1][k[3]] == 0, "valve full stroke: open, then shut")
    t.check(rows[-1][1][k[2]] == 0, "after the exercise: pump off")
    t.coarse()
    t.fine(60)
    t.b.set_clock(9.8, 2, 9, 1)                                        # Tuesday: none
    rows = t.b.run(30 * 60, keys=k)
    t.check(all(r[k[4]] == 0 for _, r in rows), "no exercise on a Tuesday")
    t.coarse()
    t.b.set_warp(300)
    t.set({"Site/Env/OT_Set": 16}); rows = t.b.run(30 * H, keys=k, every=H)
    t.check(all(s[k[0]] == 1 for _, s in rows), "24 h mean 16: summer holds (hysteresis)")
    t.set({"Site/Env/OT_Set": 10})
    el, _ = t.until(lambda s: s[k[0]] == 0, 30 * H, k)
    t.window(el, H, 25 * H, "24 h mean below 15 -> heating back")
    restore(t, [a])


def t_dhw(t, a=APT):
    """(8) a riser return at 52 -> legionella alarm after 1 h (not at 50 min); disinfection passes with a log row;
    a stuck riser makes it fail after 2 h."""
    D_ = "Substation/Sub/DHW/"
    k = [D_ + x for x in ("Leg_Risk", "Leg_Risk_Hi", "R_Min", "Dis_Active", "Dis_Last_Result", "Dis_Count",
                          "Dis_Last_Start", "Dis_Last_End", "Dis_Last_Low", "Dis_State")] + ["Substation/SubSim/Model/TDHW"]
    base(t, [a], settle=6 * H)
    s = t.b.snap(k)
    t.check(s[k[2]] > 55 and s[k[0]] == 0, f"start: lowest return {s[k[2]]:.1f}, no alarm")
    t.fine(300)          # slow down BEFORE the stimulus: at warp 60 a write is seen ~10 simulated minutes late (live)
    t.set({"Substation/SubSim/Test/Loss_AN": 6})                       # 58 - 6 = 52 degC
    t.near(lambda s: s[k[0]] == 1, 50 * 60 + 300 * 2, H + 30 * 60, k,
           "riser A-N at 52: legionella alarm (1 h, return lag 5 min)", res_max=300, from_write=True)
    t.check(t.b.get(k[1]) == 0, "52 degC is above 50: no high-priority alarm")
    t.coarse()
    t.set({"Substation/SubSim/Test/Loss_AN": CFG["risers"]["A-N"]["loss_k"]}); t.run(H)
    t.check(t.b.get(k[0]) == 0, "riser back: alarm clears")
    t.fine(180)
    t.set({"Substation/SubSim/Test/Loss_AN": 10})                      # 48 degC
    t.near(lambda s: s[k[1]] == 1, 30 * 60, 45 * 60, k, "riser A-N at 48: high-priority legionella alarm (30 min)",
           res_max=180, from_write=True)
    t.coarse()
    t.set({"Substation/SubSim/Test/Loss_AN": CFG["risers"]["A-N"]["loss_k"]}); t.run(H)
    n0 = t.b.get(k[5])
    t.fine(120)          # a 30 min run is 30 s real at warp 60: slow down first, or no sample sees it running (live)
    t.set({D_ + "Dis_Start": 1}); t.run(2 * t.b.warp); t.set({D_ + "Dis_Start": 0})
    el, rows = t.until(lambda s: s[k[3]] == 0, 3 * H, k)
    t.run(2 * t.b.warp)  # the log rows are SHRs taken at the end: on EBO a sample shows one cycle later
    t.coarse()
    s = t.b.snap(k)
    dur = (s[k[7]] - s[k[6]]) * H                                      # from the program's own log row
    t.check(el is not None and 0 < dur < 2 * H and s[k[4]] == 1 and s[k[5]] == n0 + 1,
            f"disinfection passes in {fmt(dur)} (log row): result {s[k[4]]} (1 pass), count {s[k[5]]}")
    t.check(max(r[k[2]] for _, r in rows) > 60, f"every return above 60 (lowest return peak "
            f"{max(r[k[2]] for _, r in rows):.1f})")
    t.check(s[k[7]] > s[k[6]] and s[k[8]] > 60, f"log row: start {s[k[6]]:.2f} h, end {s[k[7]]:.2f} h, lowest "
            f"return {s[k[8]]:.1f}")
    t.check(any(r[k[9]] in (1, 2) for _, r in rows), "state shown as running while active (scald warning)")
    t.run(H)
    t.set({"Substation/SubSim/Test/Stuck_CS": 1})                      # loss doubled on C-S: 65 - 8 = 57
    t.fine(60)
    t.set({D_ + "Dis_Start": 1}); begun = t.t_stim; t.run(2 * t.b.warp); t.set({D_ + "Dis_Start": 0})
    t.near(lambda s: s[k[3]] == 0, 2 * H - 2 * 60 - 2 * t.b.res, 2 * H + 2 * 60, k,
           "stuck riser: disinfection ends at its 2 h limit", res_max=60, since=begun)
    t.run(2 * t.b.warp)
    t.coarse()
    t.check(t.b.get(k[4]) == 2, f"result fail (2): {t.b.get(k[4])}")
    restore(t, [a])


# =================================================================================================================
# S2 / S3 - all apartments on the model
# =================================================================================================================
ALL = [a["id"] for a in APTS]


def t_bldg_mean(t):
    """(9) one apartment with a window open and one stale sensor -> building temperature within 0.2 K of the
    mean of the others; the count shows 28 of 30."""
    base(t, ALL, settle=6 * H)
    w, st = ALL[3], ALL[17]
    t.set({A(st, "Sim/Test/Drop"): 1}); t.run(50 * 60)
    t.set({A(w, "Sim/Test/T_Force"): round(t.b.get(A(w, "Sim/Model/T")) - 2.5, 2)})
    t.run(25 * 60)
    s = t.b.snap(["Bldg/Agg/T_Bldg", "Bldg/Agg/N_Valid", A(w, "Apt/Sensor/Window"), A(st, "Apt/Sensor/Stale")])
    others = [t.b.get(A(x, "Apt/Inputs/T")) for x in ALL if x not in (w, st)]
    t.run(11 * 60)                                                     # T_Bldg is taken every 10 min
    tb = t.b.get("Bldg/Agg/T_Bldg")
    m = sum(others) / len(others)
    t.check(s[A(w, "Apt/Sensor/Window")] == 1 and s[A(st, "Apt/Sensor/Stale")] == 1, f"{w} window, {st} stale")
    t.check(s["Bldg/Agg/N_Valid"] == 28, f"valid apartments {s['Bldg/Agg/N_Valid']:.0f} of 30")
    t.check(abs(tb - m) <= 0.2, f"building {tb:.2f} vs mean of the 28 others {m:.2f}")
    restore(t, ALL)


def t_agg_fault(t):
    """(A1) a sensor fault of -40 degC never enters the aggregates; no valid apartment = no value."""
    base(t, ALL, settle=3 * H)
    bad = ALL[5]
    t.set({A(bad, "Sim/Test/T_Force"): -40}); t.run(25 * 60)
    vals = [t.b.get(A(x, "Apt/Inputs/T")) for x in ALL if x != bad]
    s = t.b.snap(["Bldg/Agg/T_Coldest", "Bldg/Agg/T_Warmest", "Bldg/Agg/N_Valid", "Bldg/Agg/T_Bldg"])
    t.check(s["Bldg/Agg/N_Valid"] == 29, f"count 29 of 30: {s['Bldg/Agg/N_Valid']}")
    t.check(abs(s["Bldg/Agg/T_Coldest"] - min(vals)) < 0.11 and abs(s["Bldg/Agg/T_Warmest"] - max(vals)) < 0.11,
            f"coldest {s['Bldg/Agg/T_Coldest']:.2f} / warmest {s['Bldg/Agg/T_Warmest']:.2f} = min {min(vals):.2f} / "
            f"max {max(vals):.2f} of the 29")
    t.check(abs(s["Bldg/Agg/T_Bldg"] - sum(vals) / len(vals)) < 0.2, f"building {s['Bldg/Agg/T_Bldg']:.2f}")
    t.check(t.b.get(A(bad, "Apt/Sensor/Sensor_Fault")) == 1, "sensor fault shown on the apartment")
    t.set({A(x, "Sim/Test/Drop"): 1 for x in ALL}); t.run(50 * 60)
    s = t.b.snap(["Bldg/Agg/T_Coldest", "Bldg/Agg/N_Valid", "Bldg/Comp/Comp_OK", "Bldg/Alarms/Few_Valid"])
    t.check(s["Bldg/Agg/N_Valid"] == 0 and s["Bldg/Agg/T_Coldest"] == -99, "no valid apartment: coldest -99 "
            "(no value), not 0")
    t.check(s["Bldg/Comp/Comp_OK"] == 0 and s["Bldg/Alarms/Few_Valid"] == 1, "below 60 % valid: no compensation, alarm")
    restore(t, ALL)


def t_shift_rate(t):
    """(10) all apartments too warm -> negative shift, never faster than 1 K/h, stops at -6."""
    base(t, ALL, settle=H)
    k = ["Bldg/Comp/Shift_Comp", "Bldg/Comp/Shift", "Bldg/Agg/T_Bldg"]
    t.set({A(x, "Sim/Test/T_Force"): 23.5 for x in ALL})               # 2 K above the 21.5 target: -6 K wanted
    rows = t.b.run(16 * H, keys=k, every=t.b.warp)
    sh = [(tt, s[k[0]]) for tt, s in rows]
    worst = max((sh[j][1] - sh[i][1]) / ((sh[j][0] - sh[i][0]) / H) * -1
                for i in range(len(sh)) for j in range(i + 1, min(len(sh), i + 45)) if sh[j][0] - sh[i][0] >= 1800)
    t.check(worst <= 1.0 + 1e-6, f"fastest fall {worst:.3f} K/h (limit 1)")
    t.check(abs(min(v for _, v in sh) + 6) < 0.01 and sh[-1][1] >= -6 - 1e-9, f"stops at -6: lowest {min(v for _, v in sh):.3f}")
    t.check(sh[0][1] > -0.5, f"started near 0 ({sh[0][1]:.2f})")
    restore(t, ALL)


def t_guard(t):
    """(11) interlock: three apartments at 19.5 -> the shift does not fall although the mean is 22."""
    base(t, ALL, settle=H)
    k = ["Bldg/Comp/Shift_Comp", "Bldg/Agg/Guard", "Bldg/Agg/N_Below", "Bldg/Agg/T_Bldg", "Bldg/Comp/Shift_Target"]
    cold = ALL[0:3]
    for c in (20.6, 20.0, 19.5):                                       # cool down in steps below the 1.5 K window drop
        t.set({A(x, "Sim/Test/T_Force"): (c if x in cold else 22.0) for x in ALL}); t.run(30 * 60)
    s0 = t.b.snap(k)
    rows = t.b.run(8 * H, keys=k, every=t.b.warp)
    t.check(all(s[k[1]] == 1 for _, s in rows[2:]), f"guard on: {rows[-1][1][k[2]]:.0f} apartments below 20")
    t.check(rows[-1][1][k[4]] < -0.5, f"compensation wants to fall: target {rows[-1][1][k[4]]:.2f} K, "
            f"building {rows[-1][1][k[3]]:.2f}")
    t.check(all(s[k[0]] >= s0[k[0]] - 1e-6 for _, s in rows), f"shift held at {s0[k[0]]:.3f} (lowest "
            f"{min(s[k[0]] for _, s in rows):.3f})")
    t.set({A(cold[0], "Sim/Test/T_Force"): 22.0}); t.run(4 * H)
    t.check(t.b.get(k[0]) < s0[k[0]] - 1, f"two cold left: guard off, shift falls to {t.b.get(k[0]):.2f}")
    restore(t, ALL)


def t_solar(t):
    """(12) sunny days -> south runs warm, the solar term lowers the supply, north stays >= 21."""
    base(t, ALL, hour=6.0, settle=2 * D)
    k = ["Bldg/Agg/T_Mean_N", "Bldg/Agg/T_Mean_S", "Bldg/Comp/Shift_Solar", "Bldg/Comp/Solar_dT", "Site/Clock/Hour",
         "Substation/Sub/TV1/TS_SP"]
    t.set({"Site/Env/Sunny": 1})
    rows = t.b.run(7 * D, keys=k, every=15 * 60)
    dmax = max(s[k[3]] for _, s in rows)
    sol = min(s[k[2]] for _, s in rows)
    t.log(f"south - north up to {dmax:.2f} K, solar term down to {sol:.2f} K")
    t.check(dmax > 1.0 and sol < -0.1, "south warmer by more than 1 K and the solar term acts")
    act = [s for _, s in rows if s[k[2]] < -0.05]
    t.check(all(s[k[0]] >= 20.9 for s in act), f"north mean while it acts >= 21 (lowest "
            f"{min([s[k[0]] for s in act] or [0]):.2f}, 0.1 K for the held-30-min condition)")
    restore(t, ALL)


def t_bldg_leaks(t):
    """(13) every leak type in a random apartment detected in time; 7 days of normal use in all 30: zero leak
    alarms; the building night minimum rises with a drip."""
    rnd = random.Random(7)
    base(t, ALL, hour=0.0, settle=10 * 60)
    rows = t.b.run(7 * D, keys=["Bldg/Agg/N_Leak", "Substation/Sub/Water/Night_Min"], every=10 * 60)
    t.check(all(s["Bldg/Agg/N_Leak"] == 0 for _, s in rows), "7 days, 30 apartments, normal use: no leak alarm")
    nm0 = t.b.get("Substation/Sub/Water/Night_Min")
    for leak, lim, name in ((2, 3 * H + 15 * 60, "running toilet"), (3, 6 * 60 + 60, "burst")):
        x = rnd.choice(ALL)
        t.set({A(x, "Sim/Test/Leak"): leak})
        el, _ = t.until(lambda s: s[A(x, "Apt/Bldg/Leak")] == 1, lim + H, [A(x, "Apt/Bldg/Leak"), "Bldg/Agg/N_Leak"])
        t.window(el, 0, lim, f"{name} in {x}")
        t.run(2 * t.b.warp)
        t.check(t.b.get("Bldg/Agg/N_Leak") == 1, "building count of leaks 1")
        t.set({A(x, "Sim/Test/Leak"): 0}); t.run(2 * H)
    x = rnd.choice(ALL)
    t.set({A(x, "Sim/Test/Wet"): 1}); t.run(2 * t.b.warp)
    t.check(t.b.get(A(x, "Apt/Bldg/Leak")) == 1, f"wet sensor in {x}")
    t.set({A(x, "Sim/Test/Wet"): 0})
    x = rnd.choice(ALL)
    t.b.set_clock(12.0, 3, 10, 1)
    t.set({A(x, "Sim/Test/Leak"): 1})
    el, rows = t.until(lambda s: s[A(x, "Apt/Leak/Leak_Night")] == 1, 4 * D,
                       [A(x, "Apt/Leak/Leak_Night"), "Substation/Sub/Water/Night_Min"], every=H)
    t.window(el, 2 * D + 15 * H, 2 * D + 18 * H, f"drip in {x}: night flow on the 3rd night")
    nm1 = t.b.get("Substation/Sub/Water/Night_Min")
    t.check(nm1 >= nm0 + 2.0, f"building night minimum {nm0:.1f} -> {nm1:.1f} l/h with a 3 l/h drip")
    restore(t, ALL)


def t_billing(t):
    """(14) a month: sum of the apartment meters vs the main meter within 5 % (common use, under-registration)."""
    base(t, ALL, warp=300, hour=0.2, mday=31, month=12, settle=H)
    t.b.set_clock(0.02, 1, 1, 1)                                       # 1 January: new month
    t.run(31 * D)
    t.run(2 * H)                                                       # into February
    main = t.b.get("Substation/Sub/Water/Main_Last_Month")
    apts = sum(t.b.get(A(x, "Apt/Water/Cold_Last_Month")) + t.b.get(A(x, "Apt/Water/Hot_Last_Month")) for x in ALL)
    diff = (main - apts) / main * 100 if main else 999
    t.check(main > 0 and 0 <= diff <= 5, f"January: main {main:.0f} l, apartments {apts:.0f} l, difference {diff:.2f} %")
    restore(t, ALL)


def t_disinf(t):
    """(16) disinfection runs Sunday 03:00, logged."""
    D_ = "Substation/Sub/DHW/"
    base(t, ALL[:1], hour=2.75, wday=7, mday=7, settle=60)
    k = [D_ + "Dis_Active", "Site/Clock/Hour", D_ + "Dis_Last_Start", D_ + "Dis_Last_Result", D_ + "Sim_Time_H"]
    el, rows = t.until(lambda s: s[k[0]] == 1, 2 * H, k)
    hr = t.b.get(k[1])
    t.check(el is not None and 3.0 <= hr <= 3.0 + 2 * t.b.warp / H, f"started at {hr:.3f} h on Sunday")
    t0 = t.b.get(k[4])
    t.until(lambda s: s[k[0]] == 0, 3 * H, k)
    t.run(2 * t.b.warp)
    s = t.b.snap(k)
    t.check(abs(s[k[2]] - t0) < 0.05 and s[k[3]] == 1, f"log row: start {s[k[2]]:.2f} = {t0:.2f}, result {s[k[3]]}")
    t.b.set_clock(2.75, 6, 6, 1)
    el, _ = t.until(lambda s: s[k[0]] == 1, 2 * H, k)
    t.check(el is None, "Saturday 03:00: no run")
    restore(t, ALL[:1])


def t_monthly(t):
    """(17) monthly figures for all 30 with consistent hours (sum of the bands = hours x availability); CSV."""
    base(t, ALL, warp=300, hour=0.2, mday=31, month=1, settle=H)
    t.b.set_clock(0.02, 1, 1, 2)                                       # 1 February
    gap = ALL[7]
    t.run(10 * D); t.set({A(gap, "Sim/Test/Drop"): 1}); t.run(2 * D); t.set({A(gap, "Sim/Test/Drop"): 0})
    t.run(16 * D + 2 * H)                                              # into March
    cols = ("T_Mean", "T_Min", "T_Max", "RH_Mean", "RH_Min", "RH_Max", "H_Lo", "H_Mid", "H_Hi", "H_RH60",
            "Hours", "Avail", "Cold_m3", "Hot_m3")
    rows, bad = [], []
    for x in ALL:
        r = {c: t.b.get(A(x, f"Apt/Month/Last_{c}")) for c in cols}
        rows.append((x, r))
        want = r["Hours"] * r["Avail"] / 100
        if abs(r["H_Lo"] + r["H_Mid"] + r["H_Hi"] - want) > 0.2:
            bad.append(x)
    path = os.path.join(OUT, "monthly_report.csv")
    with open(path, "w") as f:
        f.write("apartment," + ",".join(cols) + "\n")
        for x, r in rows:
            f.write(x + "," + ",".join(f"{r[c]:.2f}" for c in cols) + "\n")
    t.log(f"wrote {os.path.relpath(path, os.path.dirname(os.path.abspath(__file__)))}")
    hours = rows[0][1]["Hours"]
    t.check(abs(hours - 28 * 24) < 1, f"hours in February {hours:.1f} (672)")
    t.check(not bad, "sum of the bands = hours x availability in every row" + (f", not in {bad}" if bad else ""))
    av = dict(rows)[gap]["Avail"]
    t.check(85 < av < 95, f"{gap} with 2 days of drop-out: availability {av:.1f} %")
    restore(t, ALL)


# =================================================================================================================
# S4 - fans
# =================================================================================================================
def t_vent(t):
    """(15) frost reduction -20 -> 96 Pa, -27 -> 72 Pa, back above -13 / -23; cooking boost at 16:30; belt break ->
    fault in 3 min."""
    F = "FanB/Fan/"
    k = [F + "Ctrl/SP_Act", F + "Ctrl/Mode", F + "Ctrl/Speed_Cmd", "FanB/FanSim/Model/P", F + "Alarms/Fan_Fault",
         F + "Ctrl/Frost1", F + "Ctrl/Frost2"]
    base(t, ALL[:1], hour=12.0, settle=H, extra={F + "Set/Fault_Reset": 0, "FanB/FanSim/Test/Belt_Break": 0})
    for ot, want in ((-20, 96), (-27, 72), (-24, 72), (-22, 96), (-14, 96), (-12, 120)):
        t.set({"Site/Env/OT_Set": ot}); t.run(3 * t.b.warp)
        sp = t.b.get(k[0])
        t.check(abs(sp - want) < 0.01, f"outdoor {ot}: set value {sp:.1f} Pa (want {want})")
    t.set({"Site/Env/OT_Set": 0}); t.run(3 * t.b.warp)
    rows = t.b.run(120 * t.b.warp, keys=k, every=t.b.warp)
    t.check(abs(rows[-1][1][k[3]] - 120) < 3, f"pressure follows: {rows[-1][1][k[3]]:.1f} Pa")
    t.b.set_clock(16.4, 2, 2, 1)
    el, _ = t.until(lambda s: s[k[1]] == 3, H, k)
    hr = t.b.get("Site/Clock/Hour")
    t.check(el is not None and 16.5 <= hr <= 16.5 + 3 * t.b.warp / H and t.b.get(k[0]) == 160,
            f"cooking boost at {hr:.3f} h: 160 Pa")
    t.b.set_clock(23.2, 2, 2, 1); t.run(3 * t.b.warp)
    t.check(t.b.get(k[0]) == 70, f"night: low 70 Pa ({t.b.get(k[0])})")
    t.b.set_clock(12, 2, 2, 1); t.run(120 * t.b.warp)
    t.set({"FanB/FanSim/Test/Belt_Break": 1})
    rows = t.b.run(240 * t.b.warp, keys=k, every=t.b.warp)
    on = next((tt / t.b.warp for tt, s in rows if s[k[4]] == 1), None)
    t.check(on is not None and 170 <= on <= 200, f"belt break: fault after {on} s real (180 s)")
    t.set({"FanB/FanSim/Test/Belt_Break": 0, F + "Set/Fault_Reset": 1}); t.run(3 * t.b.warp)
    t.set({F + "Set/Fault_Reset": 0}); t.run(3 * t.b.warp)
    t.check(t.b.get(k[4]) == 0, "reset: fault cleared")
    restore(t, ALL[:1])


S1 = ["clock", "stale", "window", "cold", "humid", "leaks", "meter", "curve", "retn", "summer", "dhw"]
S2 = ["bldg_mean", "agg_fault", "shift_rate", "guard", "solar", "bldg_leaks", "billing", "disinf", "monthly"]
S4 = ["vent"]
WHO = {n: ALL for n in S2} | {"disinf": None, "vent": None}


def leave_normal():
    """After a live run: the site back on the server clock in real time, read back."""
    from benchlib import Live
    b = Live()
    bad = b.set_confirm({"Site/Clock/Warp": 1, "Site/Clock/Real_Clock": 1})
    line = "normal operation (Warp 1, Real_Clock 1): " + ("read back" if not bad else f"NOT READ BACK {bad}")
    print(line)
    return line


def sim_faults():
    """STALL=45/600: 45 s of silence every 600 s, then everything at once. LOSE=2000/80: the rounds of 80 s never come. FAULT=burst: the
    program's burst rule made far too fast (its delay 1800 s cut to 300 s)."""
    from benchlib import LiveSim, SRV, SITE
    if "STALL" in os.environ:
        d, ev = (float(x) for x in os.environ["STALL"].split("/")); LiveSim.stall = staticmethod(lambda x: x % ev < d)
    if "LOSE" in os.environ:
        a, d = (float(x) for x in os.environ["LOSE"].split("/")); LiveSim.lose = staticmethod(lambda x: a <= x < a + d)
    if os.environ.get("FAULT") == "burst":
        key = A(APT, "Apt/Set/Burst_Delay")

        def plant(o):
            keep, show = o.set, o.get
            o.set = lambda v: keep({k: (300 if k == key else x) for k, x in v.items()})
            o.get = lambda k: 1800.0 if k == key else show(k)          # hidden from the read-back: the test must find it by what the program does
        LiveSim.change = staticmethod(plant)


if __name__ == "__main__":
    if SIM:
        sim_faults()
    args = [a for a in sys.argv[1:] if not a.startswith("--") and a != APT]
    names = []
    for a in args or ["s1"]:
        names += {"s1": S1, "s2": S2, "s4": S4, "all": S1 + S2 + S4}.get(a, [a])
    res = {}
    for n in names:
        apts = None
        if n in S2 and n != "disinf":
            apts = APTS
        t = T(n, apts=apts, fans=(n in S4))
        try:
            globals()["t_" + n](t)
        except Exception as e:                                         # a crash is a failure, with its reason
            import traceback
            t.check(False, f"test stopped: {e!r}\n{traceback.format_exc()}")
        t.save(); res[n] = t.lines[-1].split(": ")[-1]
    summary = "\n".join(f"{n:12s} {r}" for n, r in res.items())
    if LIVE and not SIM:
        summary += "\n" + leave_normal()
    print(summary)
    mode = ("live-sim" if SIM else "live" if LIVE else "offline" + (" live-like" if LIVE_LIKE else "")) + (" short delays" if SHORT else "")
    with open(os.path.join(OUT, "summary.txt"), "a") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M ") + mode + "\n" + summary + "\n")
