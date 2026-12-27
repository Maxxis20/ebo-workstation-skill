#!/usr/bin/env python3
"""test.py [--live | --live-sim] [--record-trace] [test ...] - scripted tests 1..16 of the task (PROMPT.md; limits:
README, "Tests").

Default bench: OFFLINE (autsim.py runs the generated .aut files bound by binds.json and set up by instances.json;
a fresh bench per test, so every test sets its own stage). --live: the programs on the EBO server (benchlib.Live,
after the deploy checklist in README.md and `./set_trace.sh <test>`; run on the server, results/live/). --live-sim: the live code path on
the offline bench behind a stand-in lagging trace (benchlib.LiveSim). --record-trace: write the points each test
reads and writes to trace_sets.json (make_iot.py builds the live trace from it).
Time limits and timings are in PLANT time (Site/Clock/Tp). Warp 10 (dt = 10 s plant per cycle) unless the test
needs a finer step (3, 4, 5, 8, 11: warp 1 around the event). A timing is judged with a lower AND an upper bound.
Live, the same warps; every wait is a span of PLANT time read from the trace (Site/Clock/Tp), with a wall-clock
limit of 1.5 x span / warp + LAG. Two kinds of live timing, two rules:
  - from our own write (tests 5, 8, 11): from the plant time read just before the write; the window widens by
    LIVE_EARLY / LIVE_LATE wall seconds x warp, the time a write needs to arrive;
  - between two events inside the trace: no such allowance. An event lies between two rows, or is known to a cycle
    from a timer of the program (Run_T, Off_T, Prio_T), so a delay is a range, and it passes when the window meets
    the range. A range wider than the window decides nothing: "not resolved by this trace", and the test fails.
`--live` renews the harness with ./set_trace.sh before every test (--no-set-trace: it is there already) and stops at
the first test that does not pass (--keep-going: runs on). server.txt: start time and memory of the server process before
and after every test.
INVALID, neither passed nor failed, is a test whose evidence is not there. This program decides it, the same way whether the
checks would have passed or not:
  - the server restarted under the test (the plant clock goes back, or the start time of the server process differs);
  - the connection was cut (no trace row for 5 min, a command that could not be sent, a remote call that hangs);
  - a write of the test never showed in the trace. After RESEND seconds it is sent once more, unless the time is counted from it;
  - a trace row is lost (its publish round is missing) between the two rows of a judged event. Only the line that judges this
    event is INVALID; a FAIL of another line stays a FAIL, and the test is FAILED. A row lost elsewhere is written in the log and
    changes nothing; an event known from a timer of the program needs no row at its moment.
The files are kept as T<n>_invalid<k>.*, and the test is run once more, once only. A second INVALID of the same test ends the
run, with --keep-going it goes on to the next test. A second restart of the server ends the run in any case.
The offline log ends with the estimate of a live run's wall time at those warps.
Results: results/<offline|live|live-sim>/T<n>.txt (log with PASS / FAIL lines), T<n>.csv (the plant trace: offline one
row per plant minute, live every row), summary.txt.

    stage 1 (one unit + Tank A):  1 2 3 4 5 6        `s1`
    stage 2 (the plant):          7 8 9 10 11 12     `s2`
    stage 3 (price, PV, guard):   13 14 15 16        `s3`        `all` = every test
"""
import csv, json, os, re, subprocess, sys, time
from benchlib import Offline, Cut, call, HERE, FOLDER, SCRIPTS

LIVE_SIM = "--live-sim" in sys.argv
LIVE = "--live" in sys.argv or LIVE_SIM
RESEND = 40                             # wall seconds after which a write not seen in the trace is sent once more
LIVE_EARLY, LIVE_LATE = 10, 30          # live windows, wall seconds (x warp in plant time): the trace's lag and poll
OUT = os.path.join(HERE, "results", "live-sim" if LIVE_SIM else "live" if LIVE else "offline")
os.makedirs(OUT, exist_ok=True)
F = FOLDER
M = f"{F}/Main"
SITE, PRICE = f"{F}/Site", f"{F}/Price"
HP = lambda u, s, c="Main": f"{F}/{c}/Units/{u}/HP/{s}"
SIM = lambda u, s, c="Main": f"{F}/{c}/Units/{u}/Sim/{s}"
CTL = lambda s, c="Main": f"{F}/{c}/Ctl/{s}"
MOD = lambda s, c="Main": f"{F}/{c}/Model/{s}"
EN = lambda s, c="Main": f"{F}/{c}/Energy/{s}"
TK = lambda t, s, c="Main": f"{F}/{c}/Tanks/{t}/Tank/{s}"
TP = f"{SITE}/Clock/Tp"
COMMANDS = ("Clock/Sync", "Set/Init", "Set/Reset", "Draw/Pulse_Go")    # act on any change: never written as a default


def defaults():
    """Every operator value that some test writes, with its value after a deploy (the .aut parameter, or the
    instance value of instances.json). Live, the server keeps what the last test left (a stimulus of a crashed test,
    a forced demand): the stage writes these back first. Commands (acting on any change) are left out."""
    inst = json.load(open(os.path.join(HERE, "instances.json")))
    tp = os.path.join(HERE, "trace_sets.json")
    written = set().union(*json.load(open(tp)).values()) if os.path.exists(tp) else set()
    out = {}
    for path, aut, _c, _cp in inst["programs"]:
        txt = open(os.path.join(HERE, aut), encoding="latin-1").read()
        par = {m.replace("\\", "/"): float(v) for m, v in
               re.findall(r'^#\d+ "([A-Za-z0-9_]+\\[A-Za-z0-9_]+)" [^=]*= PV[RBI] \((-?[0-9.eE+-]+)\)', txt, re.M)}
        par.update(inst["values"].get(path, {}))
        out.update({f"{path}/{k}": v for k, v in par.items() if f"{path}/{k}" in written and not k.endswith(COMMANDS)})
    return out
DAY = 86400.0


def code_state():
    """The last commit that changed this example or the skill, "+" when their files differ from it. What a run or
    set_trace.sh rewrites itself (results/, iot.json, <folder>-iot.xml) does not count."""
    git = lambda *a: subprocess.run(["git", "-C", HERE, *a], capture_output=True, text=True).stdout.strip()
    try:
        top = git("rev-parse", "--show-toplevel")
        paths = [f":(top){os.path.relpath(os.path.realpath(x), os.path.realpath(top))}" for x in (HERE, os.path.dirname(SCRIPTS))]
        own = [f":(top,exclude){paths[0][6:]}/{x}" for x in ("results", "iot.json", f"{F}-iot.xml")]
        return (git("log", "-1", "--format=%h", "--", *paths, *own) or "?") + \
            ("+" if git("status", "--porcelain", "--", *paths, *own) else "")
    except (OSError, ValueError):
        return "?"


COMMIT = code_state()


class Invalid(Exception):
    """The evidence of a test is not there (see the module text): nothing to judge."""


class Restarted(Invalid):
    """The server restarted under a test (the plant clock went back): its rows are of two plants."""


def server_state():
    """(start time, private MB) of the Enterprise Server process on the server machine; None: no answer."""
    from benchlib import SCRIPTS as sd
    ps = "Get-Process SE.SBO.EnterpriseServer | % { 'ES|'+$_.StartTime.ToString('s')+'|'+[int]($_.PM/1MB) }"
    for _ in range(3):
        try:
            o = call([os.environ.get("EBO_DRIVER") or os.path.join(sd, "ebo.sh"), "sys", ps], 120).stdout
        except Cut:
            continue
        m = re.search(r"ES\|([^|\s]+)\|(\d+)", o)
        if m:
            return m.group(1), int(m.group(2))
        time.sleep(20)
    return None


class T:
    now = None
    def __init__(self, name, copies=("Main",)):
        self.name, self.lines, self.ok = name, [], True
        self.rows = []
        T.now, self.done = self, False                           # the test that runs: main() writes its log after a cut
        self.cps, self.warp, self.wall, self.writes, self.pending = tuple(copies), 10.0, 0.0, 0, {}
        self.staged = False                                   # live: writes are waited for until the stage is set
        self.traced = None
        self.gaps, self.holes, self.last_st = [], [], None     # live: rows lost (tp before, tp after); judged events among them
        if LIVE:
            from benchlib import Live, LiveSim
            self.b = (LiveSim if LIVE_SIM else Live)(copies, name)
            line = f"bench: {type(self.b).__name__}, code {COMMIT}"            # SIM (below) once shadowed the flag: --live ran LiveSim
            print(f"[{name}] {line}", flush=True); self.lines.append(line)
            tp = os.path.join(HERE, "trace_sets.json")              # what set_trace.sh <test> put in the trace
            self.traced = set(json.load(open(tp)).get(name, [])) if os.path.exists(tp) else None
        else:
            self.b = Offline(copies)
            self.lines.append(f"bench: Offline (autsim.py, not EBO), code {COMMIT}")

    def log(self, s):
        line = f"{self.tp() / 60:8.1f} min  {s}"
        print(f"[{self.name}] {line}", flush=True); self.lines.append(line)

    def tp(self):
        return self.b.tp_now(self.warp) if LIVE else self.b.get(TP)

    def check(self, cond, what, lost=False):
        """One verdict line. lost: an event this line judges lies in a gap of the trace (whole()); cond is then about the other
        events of the line. A failure there is a FAIL, else the line is INVALID."""
        if cond and lost:
            self.holes.append(what); self.log("INVALID  " + what)
            return False
        self.log(("PASS  " if cond else "FAIL  ") + what)
        self.ok &= bool(cond)
        return bool(cond)

    def set(self, v, timed=False):
        """Write operator values. Offline they are in place at once. Live, while the stage is set up, the write is
        waited for (read back through the trace); after it a write is NOT waited for: the trace's echo comes
        10..60 s late while the plant runs on (minutes of plant time at warp 10, unrecorded), so the next trace()
        records from at once and checks that the written values show up (see_pending). timed: the test counts from this
        write, so it is not sent again."""
        if f"{SITE}/Clock/Warp" in v:
            self.warp = max(1.0, float(v[f"{SITE}/Clock/Warp"]))
        self.writes += 1
        if LIVE and self.staged:
            for k in v:
                if k in self.pending:
                    self.log(f"write {k} = {self.pending[k][0]} not seen in the trace before the next write")
            a = self.b.stamp()
            self.b.set(v); self.pending.update({k: (float(x), a, self.b.stamp(), False, timed) for k, x in v.items()})
            return
        if LIVE and any(not self.has(k) for k in v):        # not in this test's trace: sent twice, not read back
            for _ in range(2):
                self.b.set({k: x for k, x in v.items() if not self.has(k)})
            v = {k: x for k, x in v.items() if self.has(k)}
        w0 = self.b.t        # live, before the stage: no plant time at stake, so wait 3 x LAG (first real run: > 60 s)
        bad = (self.b.set_confirm(v, 3 * self.b.LAG) if LIVE else self.b.set_confirm(v)) if v else {}
        if LIVE and v and not bad and self.b.t - w0 > self.b.LAG:
            self.log(f"{len(v)} written values seen in the trace after {self.b.t - w0:.0f} s")
        if bad:
            self.check(False, f"written values did not arrive: {bad}")

    def see_pending(self):
        """Live, at every row of a trace: a write after the stage must show in a batch published after it. Not there after RESEND s of
        the trace's own time: sent once more (every value is absolute), unless the test counts from the write. Never there: the test
        had no stimulus, INVALID."""
        late = {}
        for k, (v, since, w, again, timed) in list(self.pending.items()):
            if not self.has(k):
                del self.pending[k]; continue
            hit, newest = self.b.echo(k, v, since)
            if hit:
                del self.pending[k]
                if again:
                    self.log(f"write {k} = {v:g} seen in the trace after it was sent again")
            elif newest - w > self.b.LAG + LIVE_LATE:
                raise Invalid(f"write {k} = {v:g} not seen in the trace {newest - w:.0f} s after it{', sent twice' if again else ''}")
            elif newest - w > RESEND and not (again or timed):
                self.log(f"write {k} = {v:g} not seen in the trace {newest - w:.0f} s after it: sent again")
                late[k] = v
        if late:
            self.b.set(late)
            for k in late:
                self.pending[k] = (*self.pending[k][:2], self.b.stamp(), True, False)

    def stim(self, v):
        """Write a stimulus; returns the plant time read just before the write (live the effect may run before the
        write's echo shows in the trace: count from the write)."""
        t0 = self.tp()
        self.set(v, timed=True)
        return t0

    def slack(self):
        """(early, late) plant seconds a live window widens by; (0, 0) offline."""
        return (LIVE_EARLY * self.warp, LIVE_LATE * self.warp) if LIVE else (0.0, 0.0)

    def within(self, x, lo, hi):
        e, l = self.slack()
        return x is not None and lo - e <= x <= hi + l

    def allowed(self, lo, hi, unit="s", k=1.0):
        """Text of a window lo..hi (plant seconds), shown in unit (k seconds each), with its live width."""
        e, l = self.slack()
        txt = f"allowed {lo / k:.4g}..{hi / k:.4g} {unit}"
        return txt + (f", live {(lo - e) / k:.4g}..{(hi + l) / k:.4g} {unit}" if LIVE else "")

    def whole(self, what, a, b=None, touch=False):
        """Live: no row is lost between the two rows a judged event lies between: the pair a, or the row at plant time a and
        the one before it. An event known to a cycle (by_timer) is narrower than two rows and needs none. touch: any row lost
        between a and b counts (a straight line through the rows there)."""
        a, b = a if isinstance(a, tuple) else (a, b)
        e = 1e-3                                             # a time that went through a sum is not the row's to the last bit
        for x, y in self.gaps:
            if (x < b and y > a) if touch else (abs(y - a) < e if b is None else a <= x + e and y <= b + e):
                self.log(f"ROW LOST between {x:.0f} and {y:.0f} s, at a judged event: {what}")
                return False
        return True

    def delay(self, what, a, b, lo, hi, k=1.0, unit="s"):
        """Judge the time from event a to event b, both inside the trace: each a pair (not before, not after) in plant
        seconds, or None. Offline a row is a cycle: the time between the rows. See the module text for live."""
        win = f"allowed {'up to ' if lo is None else f'{lo / k:.4g}..'}{hi / k:.4g} {unit}"
        if a is None or b is None:
            return self.check(False, f"{what}: {'its start' if a is None else 'its end'} is not in the trace ({win})")
        lost = not all([self.whole(what, a), self.whole(what, b)])
        if not LIVE:
            x = b[1] - a[1]
            return self.check((lo is None or x >= lo - 1e-6) and x <= hi + 1e-6, f"{what}: {x / k:.4g} {unit} ({win})")
        x0, x1 = b[0] - a[1], b[1] - a[0]
        txt = f"{what}: between {x0 / k:.4g} and {x1 / k:.4g} {unit} ({win})"
        if x1 - x0 > hi - (lo or 0):
            return self.check(lost, f"{txt}: not resolved by this trace", lost)
        return self.check(lost or x0 <= hi and (lo is None or x1 >= lo), txt, lost)

    def warp_1(self, keys):
        """Warp 1 from here on (live: until the trace shows it), so that rows are 10 plant s apart, not 100."""
        self.set({f"{SITE}/Clock/Warp": 1})
        eff, out = f"{SITE}/Clock/Warp_Eff", []
        for _ in range(12 if LIVE else 1):                       # a lost write is sent again on the way (see_pending)
            out += self.trace(30, list(keys) + [eff])
            if out[-1][eff] == 1:
                break
        self.check(out[-1][eff] == 1, "warp 1 around the event")
        return out

    def cmd(self, path, timed=False):
        """An operator command: ONE write that changes the value; the program acts on any change."""
        self.set({path: 0 if (self.b.last(path) if LIVE else self.b.get(path)) >= 0.5 else 1}, timed)

    def stage(self, warp=10, base=6 * 3600, tout=None, sine=(-8, 4), units=("HP01", "HP02"), hw=True, peak=True,
              dis=False, energy=False, tank_a=(45, 38), tank_b=58, tin=21.0, tbh=5.0, draw=True, pv=False, dem=0, wear=None):
        """Known start: clock, weather, which parts are on, model states. dem: the units' demand mode (0 auto,
        1 off: a test that times a start from its own write keeps the units off until then). wear: HP02 starts with this
        many wear points more than HP01, whatever the units have run before."""
        self.staged = False
        if LIVE:
            self.settle(warp)
        v = {f"{SITE}/Clock/Warp": warp, f"{SITE}/Clock/Base": base, f"{SITE}/Weather/Tout_Mean": sine[0],
             f"{SITE}/Weather/Tout_Amp": sine[1], f"{SITE}/Weather/Ovr_On": 0 if tout is None else 1,
             f"{SITE}/Weather/Ovr": tout if tout is not None else 0, f"{SITE}/Weather/Ovr_Rate": 0,
             f"{SITE}/PV/PV_On": 1 if pv else 0, f"{SITE}/Draw/HW_On": 1 if draw else 0,
             CTL("Set/HW_En"): 1 if hw else 0, CTL("Set/Peak_En"): 1 if peak else 0, CTL("Set/Dis_En"): 1 if dis else 0}
        for c in self.copies():                       # the baseline starts from the same heat as the controlled copy
            v.update({MOD("Set/Init_A_Top", c): tank_a[0], MOD("Set/Init_A_Bot", c): tank_a[1],
                      MOD("Set/Init_B", c): tank_b, MOD("Set/Init_Tin", c): tin, MOD("Set/Init_Tbh", c): tbh})
            for k in ("Price_En", "PV_En", "Guard_En"):
                v[EN(f"Set/{k}", c)] = 1 if (energy and c == "Main") else 0
        if wear is not None:             # before the clock sync: the lead is chosen while both units are off
            s1, s2 = (self.b.get(HP(u, "Count/Score")) for u in ("HP01", "HP02"))        # offsets are 0 here (settle)
            v[HP("HP01", "Set/Score_Ofs")] = round(max(0, s2 - s1), 2)
            v[HP("HP02", "Set/Score_Ofs")] = round(max(0, s1 - s2) + wear, 2)
            self.log(f"wear before the test: HP01 {s1:.1f}, HP02 {s2:.1f}; HP02 set to {wear} more than HP01")
        for u in ("HP01", "HP02"):
            v[HP(u, "Set/Enable")] = 1 if u in units else 0
            if dem:
                v[HP(u, "Set/Dem_Mode")] = dem
            if LIVE:                                  # released from the hold of settle()
                for c in self.copies():
                    v[HP(u, "Set/Dem_Mode", c)] = dem if c == "Main" else 0
                    v[HP(u, "Set/Enable", c)] = 1 if (u in units or c != "Main") else 0
        if not LIVE:
            # the first cycles of a fresh bench read inputs that no binding has served yet (0): a server under test is past
            # them. A minute at warp 1 with the units off, then the stage
            self.b.set({f"{SITE}/Clock/Warp": 1, **{HP(u, "Set/Enable", c): 0 for u in ("HP01", "HP02") for c in self.copies()}})
            self.b.run(60)
            self.b.set({HP(u, "Set/Enable", c): 1 for u in ("HP01", "HP02") for c in self.copies()})
            self.set(v)
            self.cmd(f"{SITE}/Clock/Sync")
            for c in self.copies():
                self.cmd(MOD("Set/Init", c))
            self.b.run(2)
        else:
            # Live the stage takes minutes of wall time: set up at warp 1 (findings: lower the warp before a clock
            # jump), the model's start values first, the clock sync last; once the trace shows the restarted plant
            # clock, the test's warp is written (not waited for: the first trace checks it).
            self.set({**v, f"{SITE}/Clock/Warp": 1})
            for c in self.copies():
                self.cmd(MOD("Set/Init", c))
            w0 = self.b.t
            self.cmd(f"{SITE}/Clock/Sync")
            fresh = lambda s: (s[TP] <= (self.b.t - w0 + 2) * self.warp and
                               abs(s[f"{SITE}/Clock/Warp_Eff"] - self.warp) < 1e-3)
            self.b.mark()
            hit, rows = self.b.until(fresh, 30, [TP, f"{SITE}/Clock/Warp_Eff"])
            self.b.mark()                                  # the test's rows start with the restarted clock
            self.gaps, self.last_st = [], None
            self.check(hit is not None, f"plant clock restarted at warp {self.warp:g}, read from the trace "
                                        f"(Tp {rows[-1][1][TP] if rows else None} s, {self.b.t - w0:.0f} s after the sync)")
            self.staged = True
            self.set({f"{SITE}/Clock/Warp": warp})
        self.wall += 2
        self.staged = True
        self.log(f"stage: warp {warp}, start {base / 3600:.2f} h (day {int(base // DAY)}), T_out "
                 f"{'sine %s' % (sine,) if tout is None else tout}, units {units}, hot water {hw}, peak {peak}, "
                 f"disinfection {dis}, stage-3 functions {energy}")

    def copies(self):
        return list(self.cps)

    def settle(self, warp):
        """Live only: the server is not a fresh bench. Every operator value a test writes back to its deployed
        value, the units held off (disabled, demand mode off) with their lock-outs reset, at warp >= 10 for 17 plant
        minutes: the post-run and the 15 min minimum off time are over before the stage starts, as on a fresh bench.
        What the programs remember is cleared the way the plant would clear it: a warm day (T_curve at its 25.5 degC
        floor) with a hot Tank A brings the degree-minutes back to 0, and another day and hour on the clock make the
        stage's clock sync a change of day and hour (day totals and the hour's energy restart)."""
        w = max(10.0, warp)
        hold = {**defaults(), f"{SITE}/Clock/Warp": w, f"{SITE}/Weather/Ovr_On": 1, f"{SITE}/Weather/Ovr": 20,
                f"{SITE}/Clock/Base": 300 * DAY + 3 * 3600}
        for c in self.copies():
            hold[MOD("Set/Init_A_Top", c)] = hold[MOD("Set/Init_A_Bot", c)] = 75
            for u in ("HP01", "HP02"):
                hold[HP(u, "Set/Dem_Mode", c)] = 1
                hold[HP(u, "Set/Enable", c)] = 0      # disabled = a protection: stops at once, no minimum run
        self.warp = w
        self.set(hold)                                 # read back where the trace holds the point
        for p in [f"{SITE}/Clock/Sync"] + [MOD("Set/Init", c) for c in self.copies()]:
            for x in (1, 0):                           # a command acts on any change: 1 then 0 is at least one
                self.b.set({p: x})
        for c in self.copies():
            for x in (1, 0):
                self.b.set({HP(u, "Set/Reset", c): x for u in ("HP01", "HP02")})
        self.b.run(17 * 60 / w + 10)
        dm = CTL("Peak/DM")
        self.log(f"settled: {len(hold)} values back to their deployed values, units off and reset, "
                 f"{17 * 60 / w + 10:.0f} s at warp {w:g}" + (f"; degree-minutes {self.b.get(dm):.0f}" if self.has(dm) else ""))

    def trace(self, plant_s, keys, stop=None, end=None):
        """Run for plant_s plant seconds; one row per cycle offline, per poll live {tp, key: value}. Appended to
        self.rows. Live the span is plant time read from the trace (Site/Clock/Tp), with a wall-clock limit; end
        (plant seconds since the sync) caps it: live the stage takes minutes of plant time, so a test that must
        stop before midnight says so."""
        keys = list(dict.fromkeys([TP] + [k for k in list(keys) + list(self.pending) if self.has(k)]))
        w = self.warp
        if LIVE:
            tp0 = self.tp()
            end = min(tp0 + plant_s, end if end is not None else 1e18)
            top, got = [-1e9], []              # the plant clock never goes back inside a trace, unless the server restarted
            def halt(s):
                got.append({"tp": s[TP], **s})
                if s[TP] < top[0]:
                    self.log(f"the server restarted: plant clock back from {top[0]:.0f} to {s[TP]:.0f} s")
                    raise Restarted(f"plant clock back from {top[0]:.0f} to {s[TP]:.0f} s")
                top[0] = s[TP]
                self.see_pending()
                return s[TP] >= end or bool(stop and stop(s))
            try:
                rows = self.b.run(1.5 * plant_s / w + self.b.LAG, keys, halt, every=8.0 if plant_s / w > 60 else 2.0)
                if not rows:
                    raise Cut("no trace row")
            except (Cut, Invalid):
                self.rows += got                                 # what there is goes to the file
                raise
            for st, s in rows:                      # a publish round that is missing between two rows
                if self.last_st and st - self.last_st[0] > 1.5 * self.b.ROUND:
                    self.gaps.append((self.last_st[1], s[TP]))
                    self.log(f"{round((st - self.last_st[0]) / self.b.ROUND) - 1} row(s) lost between {self.last_st[1]:.0f} and {s[TP]:.0f} s of plant time")
                self.last_st = (st, s[TP])
            if rows:
                rate = (rows[-1][1][TP] - rows[0][1][TP]) / max(1e-6, rows[-1][0] - rows[0][0])
                self.log(f"trace {plant_s / 60:g} plant min: {len(rows)} rows, plant time ran {rate:.1f} x wall "
                         f"(warp {w:g}); incomplete batches {self.b.short}, replayed {self.b.back}" + ("" if rows[-1][1][TP] >= end or stop else "  SHORT: wall limit reached"))
        else:
            rows = self.b.run((plant_s if end is None else min(plant_s, end - self.tp())) / w, keys, stop)
            self.wall += len(rows)
        out = []
        for _t, s in rows:
            r = {"tp": s[TP]}; r.update(s); out.append(r)
        self.rows += out
        return out

    def has(self, path):
        if LIVE:   # only what the trace holds (the points this test touched offline; set_trace.sh <test>)
            return self.traced is None or path in self.traced
        try:
            self.b._r(path); return True
        except KeyError:
            return False

    def save(self, keys=None):
        res = "PASSED" if self.ok else "FAILED"
        if self.holes and self.ok:                    # a FAIL of another line stands: more than the lost row is wrong
            self.log(f"a trace row is lost at {len(self.holes)} judged event(s): no verdict")
            self.write("INVALID", keys)
            raise Invalid("trace row lost at a judged event: " + "; ".join(dict.fromkeys(self.holes)))
        return self.write(res, keys)

    def write(self, res, keys=None):
        self.done = True
        if not LIVE:   # what a live run of this test costs at its warps: the plant time, ~15 s per write, ~4 min
            #            for the live settle (112 s) and stage (writes read back, the clock sync seen at warp 1)
            self.log(f"live estimate: {(self.wall + 15 * self.writes + 240) / 60:.0f} min wall "
                     f"({self.wall / 60:.0f} min plant time at its warps, {self.writes} writes, 4 min set-up)")
        self.lines.append(f"{self.name}: {res}")
        open(os.path.join(OUT, f"{self.name}.txt"), "w").write("\n".join(self.lines) + "\n")
        if self.rows:
            keys = keys or [k for k in self.rows[0] if k not in ("tp", TP)]
            with open(os.path.join(OUT, f"{self.name}.csv"), "w", newline="") as f:
                w = csv.writer(f); w.writerow(["plant_min"] + [k.replace(F + "/", "") for k in keys])
                last = -1e9
                for r in self.rows:
                    if LIVE or r["tp"] - last >= 60 - 1e-6:         # live: every row the judges had
                        w.writerow([f"{r['tp'] / 60:.2f}"] + [f"{r.get(k, float('nan')):.2f}" for k in keys])
                        last = r["tp"]
        print(f"== {self.name}: {res}", flush=True)
        return self.ok


# --- helpers on traces --------------------------------------------------------------------------------------------
def edges(rows, key, rising=True):
    """Plant times of the rows in which a binary is seen to change."""
    out = []
    for a, b in zip(rows, rows[1:]):
        if rising and a[key] < 0.5 <= b[key]:
            out.append(b["tp"])
        if not rising and a[key] >= 0.5 > b[key]:
            out.append(b["tp"])
    return out


def runs(rows, key):
    """[(start, stop or None)] of a binary in a trace."""
    out, st = [], (rows[0]["tp"] if rows and rows[0][key] >= 0.5 else None)
    for a, b in zip(rows, rows[1:]):
        if a[key] < 0.5 <= b[key]:
            st = b["tp"]
        if a[key] >= 0.5 > b[key] and st is not None:
            out.append((st, b["tp"])); st = None
    if st is not None:
        out.append((st, None))
    return out


def clock(x):
    return f"{int(x // 3600) % 24:02d}:{int(x % 3600 // 60):02d}"


def first(rows, cond, after=-1e18):
    return next((r["tp"] for r in rows if r["tp"] >= after and cond(r)), None)


def spacing(rows):
    """Median plant seconds between two rows of a trace (live: one poll of the trace)."""
    d = sorted(b["tp"] - a["tp"] for a, b in zip(rows, rows[1:]) if b["tp"] > a["tp"])
    return d[len(d) // 2] if d else 0.0


def final(t, rows, key):
    """The value of key at the end of a trace. Offline: now. Live: the trace ends when its plant clock passes the
    end, and the plant runs on (a day counter may already have rolled over): the last row at least LIVE_LATE wall
    seconds of plant time before the trace's last plant time."""
    if not LIVE:
        return t.b.get(key)
    lim = rows[-1]["tp"] - t.slack()[1]
    return next((r[key] for r in reversed(rows) if r["tp"] <= lim), rows[0][key])


def bracket(rows, cond, after=-1e18):
    """(row before, first row) in which cond holds from plant time after on; the row before is None at the start."""
    p = None
    for r in rows:
        if r["tp"] >= after and cond(r):
            return p, r
        p = r
    return None


def seen(rows, cond, after=-1e18):
    """The moment cond became true, as (not before, not after): between two rows of the trace. None: never, or
    already true in the first row."""
    b = bracket(rows, cond, after)
    return None if b is None or b[0] is None else (b[0]["tp"], b[1]["tp"])


def by_timer(t, r, key):
    """The moment a timer of the program started, read in row r, to one cycle either way."""
    x = r["tp"] - r[key]
    return x - t.warp, x + t.warp


def crossing(rows, before, f):
    """The moment f(row) went through 0, from the straight line through the last two rows before plant time `before`:
    a limit that is acted on within a cycle or two is passed for less than one row. None if that line does not lead there."""
    q = [r for r in rows if r["tp"] < before][-2:]
    if len(q) < 2 or f(q[0]) == f(q[1]):
        return None
    x = q[1]["tp"] + (q[1]["tp"] - q[0]["tp"]) * f(q[1]) / (f(q[0]) - f(q[1]))
    return x if q[0]["tp"] <= x <= before + (q[1]["tp"] - q[0]["tp"]) else None


def at_edge(rows, x, cond):
    """cond in the row at plant time x or in the row before it: the two rows an edge seen at x lies between."""
    i = next((i for i, r in enumerate(rows) if r["tp"] >= x), None)
    return i is not None and any(cond(r) for r in rows[max(0, i - 1):i + 1])


def unit_runs(rows, u):
    """[(start, stop, exact start, exact stop)] of a unit's compressor; stop None = still running at the end. Live an edge
    is taken from the unit's own Run_T / Off_T (exact to a cycle), else it is the row in which it shows."""
    out, sp = [], 3 * spacing(rows)
    def edge(x, k):
        if not LIVE:
            return x, True
        v = next((r[HP(u, k)] for r in rows if r["tp"] >= x), None)
        ok = v is not None and 0 <= v and (v <= sp or x <= rows[0]["tp"])                # at the first row: any age
        return (x - v, True) if ok else (x, False)
    for a, b in runs(rows, HP(u, "Seq/Comp")):
        (a1, ea), (b1, eb) = edge(a, "Seq/Run_T"), (None, True) if b is None else edge(b, "Seq/Off_T")
        out.append((a1, b1, ea, eb))
    return out


def limits(t, rows, u):
    """Test-2 limits on one unit: every run >= 20 min (no protection acts in the tests that use this), every off >=
    15 min, <= 3 starts in any 60 min. Live: 2 cycles of tolerance where both ends come from the unit's timers, else one
    row."""
    rr = unit_runs(rows, u)
    gone = set()                                      # edges in a gap of the trace: what hangs on them is not judged
    for a, b, ea, eb in rr if LIVE else ():           # an edge without its timer hangs on the two rows around it
        for x, exact in ((a, ea), (b, eb)):
            if x is not None and not exact and x > rows[0]["tp"] and not t.whole(f"{u}: start or stop at {x / 60:.1f} min", x):
                gone.add(x)
    if LIVE and rr and rr[0][0] == rows[0]["tp"]:     # running since before the trace, start unknown: not judged
        t.log(f"{u}: the run at the first row began before the trace (not judged)"); rr = rr[1:]
    tol = lambda *ex: 0.0 if not LIVE else 2 * t.warp if all(ex) else spacing(rows)
    ran = [(a, b - a, tol(ea, eb)) for a, b, ea, eb in rr if b is not None]
    offs = [(p[1], q[0] - p[1], tol(p[3], q[2])) for p, q in zip(rr, rr[1:]) if p[1] is not None]
    starts = [r[0] for r in rr if r[0] > rows[0]["tp"]]
    for what, xs, lim in (("run", ran, 1200), ("off time", offs, 900)):
        if not xs:
            t.log(f"{u}: no complete {what} in the trace: not judged"); continue
        lost = {a for a, x, _e in xs if any(min(abs(a - g), abs(a + x - g)) < 1e-3 for g in gone)}
        bad = [(round(a / 60), round(x / 60, 1)) for a, x, e in xs if x < lim - 1 - e and a not in lost]
        t.check(not bad, f"{u}: {len(xs)} complete {what}s, each >= {lim // 60} min (shortest {min(x for _a, x, _e in xs) / 60:.1f} min"
                         f"{f', tolerance {max(e for _a, _x, e in xs):.0f} s' if LIVE else ''})" + (f": {bad[:5]}" if bad else ""), bool(lost))
    if starts:
        worst = max(sum(1 for s in starts if x - 3600 < s <= x) for x in starts)
        t.check(worst <= 3, f"{u}: at most 3 starts in any 60 min (worst {worst} of {len(starts)} starts)")
    else:
        t.log(f"{u}: no start in the trace: not judged")
    return rr


def tin_ok(t, rows, lim=20.5, what=""):
    lo = min(r[MOD("Bldg/T_In")] for r in rows)
    return t.check(lo >= lim, f"{what}model T_in >= {lim} degC throughout (lowest {lo:.2f})")


def same_start(t, rows):
    """The controlled copy and the baseline begin with the same tank: the comparison of the day rests on it."""
    k = [MOD("Sensors/B1"), MOD("Sensors/B1", "Base")]
    a, b = next(((r[k[0]], r[k[1]]) for r in rows if r.get(k[0]) is not None and r.get(k[1]) is not None), (0, 99))
    t.check(abs(a - b) < 1, f"both copies start with the same tank (B1 {a:.1f} and {b:.1f} degC)")


# ============================================ stage 1: one unit + Tank A ===========================================
S1 = dict(units=("HP01",), hw=False, peak=False)
K1 = [HP("HP01", s) for s in ("Seq/Comp", "Seq/Step", "State/State", "Prot/Lock", "Prot/CND", "Prot/BL_Wait",
                             "Seq/Run_T", "Seq/Off_T", "Count/Starts_60", "Pump/M_Cmd", "Count/COP_Now")] + \
     [MOD(f"Sensors/B{i}") for i in range(1, 5)] + [CTL("Curve/T_Curve"), CTL("Curve/T_Cs"), CTL("Charge/Charge"),
     MOD("Bldg/T_Sup"), MOD("Bldg/T_In"), SIM("HP01", "Model/T_Co"), SIM("HP01", "Model/T_Ci"),
     SIM("HP01", "Model/T_Bo"), SIM("HP01", "Model/T_Bi_Out"), SIM("HP01", "Model/Q")]


def T1():
    t = T("T1"); t.stage(tout=10, tank_a=(36, 33), **S1)
    rows = t.trace(6 * 3600, K1)
    b2, b4, tcs, ch = MOD("Sensors/B2"), MOD("Sensors/B4"), CTL("Curve/T_Cs"), CTL("Charge/Charge")
    rr = unit_runs(rows, "HP01")
    t.check(len([r for r in rr if r[1] is not None]) >= 2, f"at least two complete charge cycles in 6 h ({len(rr)} runs)")
    # offline: the row in which the limit is passed. Live a row comes every 100 s and the limit is acted on within less:
    # the moment comes from the straight line through the two rows before, the act from the unit's own timer. Error of
    # the line on the offline programs seen every 100 s: at most LINE seconds (T1_line below, printed offline)
    e = LINE if LIVE else 0
    txt = f", live {-e}..{60 + e} s: the limit is passed between two rows, straight line through the two before" if LIVE else ""
    last = None
    for a, b, ea, eb in rr:
        if a > rows[0]["tp"]:
            x = crossing([r for r in rows if r[ch] < 0.5], a, lambda r: r[b2] - r[tcs] + 2) if LIVE else \
                first(rows, lambda r: r[b2] < r[tcs] - 2, after=last if last is not None else -1)
            due = None if x is None else max(x, (last if last is not None else -1e9) + 900)
            lost = not t.whole(f"start at {a / 60:.1f} min", a - 3 * spacing(rows), a, touch=True)
            t.check(lost or due is not None and ea and -e <= a - due <= 60 + e,
                    f"start at {a / 60:.1f} min: {None if due is None else round(a - due)} s after B2 < T_cs - 2"
                    f"{'' if due == x else ' and the minimum off time'} (allowed 0..60 s{txt})", lost)
        if b is not None:
            x = crossing([r for r in rows if r["tp"] >= a], b, lambda r: r[b4] - r[tcs] + 3) if LIVE else \
                first(rows, lambda r: r[b4] >= r[tcs] - 3, after=a)
            due = None if x is None else max(x, a + 1200)
            lost = not t.whole(f"stop at {b / 60:.1f} min", b - 3 * spacing(rows), b, touch=True)
            t.check(lost or due is not None and eb and -e <= b - due <= 60 + e,
                    f"stop at {b / 60:.1f} min: {None if due is None else round(b - due)} s after B4 >= T_cs - 3"
                    f"{'' if due == x else ' and 20 min run'}, run {(b - a) / 60:.1f} min (allowed 0..60 s{txt})", lost)
        last = b
    if not LIVE:
        T1_line(t, rows, rr, b2, b4, tcs, ch)
    return t.save()


LINE = 30


def T1_line(t, rows, rr, b2, b4, tcs, ch):
    """How far the live judge's straight line is off, on this trace seen every 10th row (100 s), all ten phases."""
    err = []
    for k in range(10):
        q = rows[k::10]
        for a, b, *_ in rr:
            for lim, sig, off, sel, true in (
                    (a, b2, 2, lambda r: r[ch] < 0.5, first(rows, lambda r: r[b2] < r[tcs] - 2, after=a - 600)),
                    (b, b4, 3, lambda r: r["tp"] >= a, first(rows, lambda r: r[b4] >= r[tcs] - 3, after=a))):
                if lim is not None and true is not None and lim > rows[0]["tp"]:
                    x = crossing([r for r in q if sel(r)], lim, lambda r: r[sig] - r[tcs] + off)
                    err.append(None if x is None else x - true)
    bad = [x for x in err if x is None]
    t.check(not bad and max(map(abs, err)) <= LINE, f"the live judge of this test, on this trace seen every 100 s: limit "
            f"passed {min(x for x in err if x is not None):.0f}..{max(x for x in err if x is not None):.0f} s from the true "
            f"moment in {len(err)} cases (tolerance {LINE} s)")


def T2():
    t = T("T2"); t.stage(sine=(-8, 0), tank_a=(40, 34), **S1)
    rows = []
    for k in range(24):
        t.set({HP("HP01", "Set/Dem_Mode"): 2 if k % 2 == 0 else 1})
        rows += t.trace(300, K1)
    t.set({HP("HP01", "Set/Dem_Mode"): 0})
    limits(t, rows, "HP01")
    t.check(len(runs(rows, HP("HP01", "Seq/Comp"))) >= 2, "the unit did start and stop under the toggling")
    return t.save()


def T3():
    t = T("T3"); t.stage(sine=(-8, 0), **S1)
    t.set({HP("HP01", "Set/Dem_Mode"): 2})
    t.trace(600, K1)
    t.check(t.b.get(HP("HP01", "Seq/Comp")) == 1, "unit running before the stimulus")
    rows = t.warp_1(K1)
    t.stim({SIM("HP01", "Set/Tci_On"): 1, SIM("HP01", "Set/Tci_Val"): 56})
    rows += t.trace(600, K1, stop=lambda s: s[HP("HP01", "Seq/Comp")] < 0.5)
    over = seen(rows, lambda r: r[SIM("HP01", "Model/T_Co")] > 57)
    end = bracket(rows, lambda r: r[HP("HP01", "Seq/Comp")] < 0.5)
    stop = None if end is None else end[1]["tp"]
    t.delay("stop after condenser out > 57 degC", over, end and by_timer(t, end[1], HP("HP01", "Seq/Off_T")), 120, 150)
    t.set({f"{SITE}/Clock/Warp": 10})
    rows += t.trace(30 * 60, K1)
    s = t.b.snap([HP("HP01", "State/State"), HP("HP01", "Prot/CND"), HP("HP01", "Prot/Lock")])
    t.check(s[HP("HP01", "Prot/CND")] == 1 and s[HP("HP01", "State/State")] == 4, "state CANNOT DELIVER (4)")
    t.check(s[HP("HP01", "Prot/Lock")] == 0, "no lock-out")
    t.check(stop is not None and all(r[HP("HP01", "Seq/Comp")] < 0.5 for r in rows if r["tp"] > stop), "no restart while the condenser in "
                                                                                    "stays at 56 degC")
    t.set({SIM("HP01", "Set/Tci_On"): 0, HP("HP01", "Set/Dem_Mode"): 0})
    return t.save()


def T4(sim=True):
    if LIVE_SIM and sim and not lost_sim(T4, "T4", lambda v: v[SIM("HP01", "Model/T_Bo")] < -5 and v[HP("HP01", "Seq/Comp")] >= 0.5):
        return False
    if LIVE_SIM and sim and not lost_write():
        return False
    t = T("T4"); t.stage(sine=(-8, 0), **S1)
    t.set({HP("HP01", "Set/Dem_Mode"): 2})
    t.trace(600, K1)
    rows = t.warp_1(K1)
    t.set({MOD("Set/Tbh_On"): 1, MOD("Set/Tbh_Val"): -2})
    rows += t.trace(600, K1, stop=lambda s: s[HP("HP01", "Seq/Comp")] < 0.5)
    low = seen(rows, lambda r: r[SIM("HP01", "Model/T_Bo")] < -5)
    end = bracket(rows, lambda r: r[HP("HP01", "Seq/Comp")] < 0.5)
    t.delay("stop after brine out < -5 degC", low, end and by_timer(t, end[1], HP("HP01", "Seq/Off_T")), 60, 80)
    if end is None:
        return t.save()
    stop = end[1]["tp"] - (end[1][HP("HP01", "Seq/Off_T")] if LIVE else 0)
    t.set({f"{SITE}/Clock/Warp": 10})
    rows += t.trace(40 * 60, K1)
    t.check(t.b.get(HP("HP01", "Prot/BL_Wait")) == 1, "brine low alarm active (recovery wait)")
    t.log(f"T_bh released to +3 degC at {t.tp() / 60:.0f} min")
    t.set({MOD("Set/Tbh_Val"): 3})
    rows += t.trace(80 * 60, K1)
    again = bracket(rows, lambda r: r[HP("HP01", "Seq/Comp")] >= 0.5, after=stop + 10)
    if t.check(again is not None, "the unit started again"):
        p, r = again
        start = r["tp"] - (r[HP("HP01", "Seq/Run_T")] if LIVE else 0)
        bi = [q[SIM("HP01", "Model/T_Bi_Out")] for q in (p, r)]
        t.check(start - stop >= 1800, f"restart {(start - stop) / 60:.1f} min after the stop (at least 30 min)")
        lost = not t.whole("brine in at the restart", (p["tp"], r["tp"]))
        # past the 30 min the unit waits for the brine alone and starts within a cycle of brine in > 0, so the row before
        # the restart may still show it below 0
        t.check(all(q[SIM("HP01", "Model/T_Bi_Out")] <= 0 for q in rows if stop < q["tp"] < stop + 1800) and (lost or bi[1] > 0),
                f"no restart while brine in <= 0 degC; brine in {bi[1]:.1f} degC with the unit running again (the row "
                f"before {bi[0]:.1f})", lost)
    t.set({MOD("Set/Tbh_On"): 0, HP("HP01", "Set/Dem_Mode"): 0})
    return t.save()


def T5():
    t = T("T5"); t.stage(warp=1, sine=(-8, 0), dem=1, **S1)        # off until the start request of the test
    t0 = t.stim({SIM("HP01", "Set/BF_Fail"): 1, HP("HP01", "Set/Dem_Mode"): 2})
    rows = t.trace(120, K1 + [HP("HP01", "Prot/NF_Brine")])
    st = seen(rows, lambda r: r[HP("HP01", "Seq/Step")] == 1)
    al = bracket(rows, lambda r: r[HP("HP01", "Prot/NF_Brine")] >= 0.5)
    if st is not None and al is not None:
        t.delay("no-brine-flow alarm after the start request (30 s + one cycle)", st, (al[0]["tp"], al[1]["tp"]), 0, 32)
    else:                                                       # the request fell before the first row: from the write
        x = None if al is None else al[1]["tp"] - t0
        lost = al is not None and al[0] is not None and not t.whole("no-brine-flow alarm", (al[0]["tp"], al[1]["tp"]))
        t.check(lost or t.within(x, 0, 32), f"no-brine-flow alarm {None if x is None else round(x)} s after the write of the "
                                    f"start request ({t.allowed(0, 32)}: 30 s + one cycle)", lost)
    t.set({f"{SITE}/Clock/Warp": 10})
    rows += t.trace(60 * 60, K1 + [HP("HP01", "Prot/NF_Brine")])
    t.check(all(r[HP("HP01", "Seq/Comp")] < 0.5 for r in rows), "the compressor never started (60 min)")
    t.check(t.b.get(HP("HP01", "Prot/Lock")) == 1, "the third start attempt without flow locked the unit out "
                                                   "(no-flow trips count as trips)")
    t.set({SIM("HP01", "Set/BF_Fail"): 0, HP("HP01", "Set/Dem_Mode"): 0})
    return t.save()


def T6():
    t = T("T6"); t.stage(sine=(-8, 0), **S1)
    t.set({HP("HP01", "Set/Dem_Mode"): 2})
    rows = t.trace(600, K1)
    for k in range(3):
        t.set({SIM("HP01", "Set/Fault"): 1}); rows += t.trace(60, K1)
        for _ in range(20):                                     # live: until the trace has shown the pulse
            if t.pending:
                rows += t.trace(60, K1)
        t.set({SIM("HP01", "Set/Fault"): 0})
        if k < 2:
            rows += t.trace(2 * 3600, K1)
            t.check(t.b.get(HP("HP01", "Prot/Lock")) == 0, f"fault pulse {k + 1}: no lock-out yet, unit "
                                                           f"{'running' if t.b.get(HP('HP01', 'Seq/Comp')) else 'off'}")
    t.check(t.b.get(HP("HP01", "Prot/Lock")) == 1, "lock-out after the third fault within 24 h")
    rows = t.trace(2 * 3600, K1)
    t.check(all(r[HP("HP01", "Seq/Comp")] < 0.5 for r in rows) and t.b.get(HP("HP01", "State/State")) == 6,
            "off and LOCKED (6) for 2 h with the fault gone")
    t.cmd(HP("HP01", "Set/Reset"))
    rows = t.trace(30 * 60, K1)
    t.check(t.b.get(HP("HP01", "Prot/Lock")) == 0 and first(rows, lambda r: r[HP("HP01", "Seq/Comp")] >= 0.5) is not None,
            "after the reset the lock-out is gone and the unit runs again")
    t.set({HP("HP01", "Set/Dem_Mode"): 0})
    return t.save()


# ============================================ stage 2: the plant ==================================================
K2 = K1 + [HP("HP02", s) for s in ("Seq/Comp", "Seq/Step", "State/State", "Count/Score", "Prot/CND", "Seq/Lost",
                              "Seq/Run_T", "Seq/Off_T")] + \
     [HP("HP01", "Count/Score"), HP("HP01", "Seq/Lost"), CTL("Stage/Lead"), CTL("Stage/Lag"), CTL("Stage/Lag_Cond"),
      CTL("Stage/Dem_HP01"), CTL("Stage/Dem_HP02"), CTL("Charge/B2_Sub"), CTL("Charge/Stop_Sig"), CTL("HW/Prio"),
      CTL("HW/Prio_T"), CTL("HW/Buf_Force"), CTL("HW/Imm"), CTL("Peak/Stages"), CTL("Peak/Peak_N"), CTL("Peak/DM"),
      CTL("Peak/Req_N"), CTL("Mix/Mix_Y"), MOD("Sensors/D1"), MOD("Sensors/D2"), f"{SITE}/Weather/T_Out",
      f"{SITE}/Clock/Hf", f"{SITE}/Draw/Draw", CTL("Out/Div"), CTL("Dis/Active"), CTL("Dis/Hold_T"),
      SIM("HP02", "Model/T_Ci")]


def T7():
    t = T("T7"); t.stage(wear=3)                                  # HP01 leads first
    ev = {k: CTL(f"Stage/Lag_{k}") for k in ("N", "B2", "B1", "RunT")}
    K7 = K2 + list(ev.values())
    n0 = t.b.get(ev["N"])
    rows = t.trace(DAY, K7)
    t.check(rows[0][CTL("Stage/Lead")] == 1, f"HP01, the less worn unit, leads first (lead {rows[0][CTL('Stage/Lead')]:.0f})")
    tin_ok(t, rows)
    lag_on = edges(rows, CTL("Stage/Lag")); lag_off = edges(rows, CTL("Stage/Lag"), rising=False)
    t.check(len(lag_on) >= 1, f"the lag unit was called {len(lag_on)} times")
    # Lag_Cond holds for under a minute, shorter than a live trace row. The program keeps what it called the lag on: both
    # temperatures against their set values and the lead's run time in the cycle of the call, and it counts the calls
    n = rows[-1][ev["N"]] - n0
    t.check(n == len(lag_on), f"the program counts the same calls ({n:.0f}): none between two rows")
    # read in the last row before the next call: the server's sample blocks show the kept values a cycle after the call
    # (no such row: the count above has failed already)
    at = [([r for r in rows if r["tp"] >= x and r[ev["N"]] == n0 + i + 1] or rows[:1])[-1] for i, x in enumerate(lag_on)]
    why = [(round(x / 60, 1), round(r[ev["B2"]], 2), round(r[ev["B1"]], 2), round(r[ev["RunT"]] / 60, 1)) for x, r in zip(lag_on, at)]
    bad = [w for w, r in zip(why, at) if not (r[ev["B2"]] < -4 and r[ev["RunT"]] >= 1200 or r[ev["B1"]] < 1)]
    t.log("lag calls (min, B2 - T_cs, B1 - T_curve, lead's run in min; kept from the cycle of the call): " +
          ", ".join(map(str, why[:12])) + (f" and {len(why) - 12} more" if len(why) > 12 else ""))
    t.check(not bad, f"every lag call on B2 < T_cs - 4 after 20 min of the lead, or on B1 < T_curve + 1 {bad or ''}")
    if not LIVE:                                     # what is kept is what the plant showed: a row is a cycle here
        off = max(min(abs(r[ev["B1"]] - q[MOD("Sensors/B1")] + q[CTL("Curve/T_Curve")]) for q in rows if x - 21 <= q["tp"] <= x)
                  for x, r in zip(lag_on, at))
        t.check(off < 0.05, f"the kept values are those of the plant in the cycle of the call (B1 off by {off:.3f} K)")
    lost = {x for x in lag_off if not t.whole(f"lag release at {x / 60:.1f} min", x)}
    bad = [round(x / 60, 1) for x in lag_off if x not in lost and not at_edge(rows, x, lambda r: r[CTL("HW/Prio")] >= 0.5 or
                                                            r[MOD("Sensors/B3")] >= r[CTL("Curve/T_Cs")] - 3)]
    t.check(not bad, f"every lag release on B3 >= T_cs - 3 ({len(lag_off)} releases) {bad or ''}", bool(lost))
    for u in ("HP01", "HP02"):
        limits(t, rows, u)
    t.log("the lead never stops while one unit is below the load (about 65 kW at -8 degC): a swap needs both off. "
          "Mild spell: 12 h at +5 degC")
    t.set({f"{SITE}/Weather/Ovr": 5, f"{SITE}/Weather/Ovr_On": 1})
    rows += t.trace(12 * 3600, K7)
    swaps = [(a, b) for a, b in zip(rows, rows[1:]) if a[CTL("Stage/Lead")] != b[CTL("Stage/Lead")]]
    t.check(len(swaps) >= 1, f"the lead swapped {len(swaps)} times "
                             f"({[(round(b['tp'] / 3600, 1), int(b[CTL('Stage/Lead')])) for a, b in swaps][:6]})")
    n = len(swaps)
    swaps = [(a, b) for a, b in swaps if t.whole(f"lead swap at {b['tp'] / 3600:.1f} h", (a["tp"], b["tp"]))]
    def both_off(a, b):        # in one of the two rows, or between them: one stopped before the other started (their timers)
        on = lambda r: [r[HP(u, "Seq/Comp")] >= 0.5 for u in ("HP01", "HP02")]
        if not all(on(a)) and not any(on(a)) or not any(on(b)):
            return True
        x, y = ("HP01", "HP02") if on(b)[1] else ("HP02", "HP01")
        return not all(on(b)) and b[HP(x, "Seq/Off_T")] >= b[HP(y, "Seq/Run_T")]
    okswap = all(both_off(a, b) and
                 (a[HP("HP01", "Seq/Lost")] + a[HP("HP02", "Seq/Lost")] > 0 or
                  (b[HP("HP01" if b[CTL("Stage/Lead")] == 1 else "HP02", "Count/Score")] <=
                   b[HP("HP02" if b[CTL("Stage/Lead")] == 1 else "HP01", "Count/Score")])) for a, b in swaps)
    t.check(okswap, "every swap while both were off, to the unit with the lower wear score", len(swaps) < n)
    for u in ("HP01", "HP02"):
        limits(t, rows, u)
    return t.save()


def lost_sim(fn, name, at):
    """Live-sim: the rule on lost rows, on this test. The first group-J batch for which at(values) holds is lost on its way:
    the test must end INVALID. One lost at an idle moment (row 20) must change nothing. Lost at the event while another line of the test
    fails: FAILED. On a bench of their own."""
    from benchlib import LiveSim
    shared, ok = LiveSim.shared, True
    for what, want in (("at the judged event", True), ("at an idle moment", False), ("at the judged event, another line fails", None)):
        gone, rows = [], [0]
        def drop(g, v, sim):
            if g != "J" or gone:
                return False
            rows[0] += 1
            if at(v) if want is not False else 0 < v[TP] < 400 and rows[0] > 20:
                gone.append(v[TP]); return True
            return False
        LiveSim.shared, LiveSim.drop = None, drop
        try:
            keep = T.save
            if want is None:
                T.save = lambda t, keys=None: (t.check(False, "a line that fails for this check of the rule"), keep(t, keys))[1]
            got = "PASSED" if fn(sim=False) else "FAILED"
        except Invalid as ex:
            got = "INVALID"
        finally:
            LiveSim.shared, LiveSim.drop, T.save = shared, None, keep
        good = bool(gone) and got == {True: "INVALID", False: "PASSED", None: "FAILED"}[want]
        print(f"[{name}] row lost {what} ({gone[0] if gone else None} s): {got} {'as it must' if good else 'WRONG'}", flush=True)
        ok &= good
    return ok


def lost_write():
    """Live-sim: a write after the stage that never arrives. Lost once: sent again, the test passes. Lost for good, or one the test
    counts from: INVALID."""
    from benchlib import LiveSim
    shared, ok = LiveSim.shared, True
    dem, tbh = HP("HP01", "Set/Dem_Mode"), MOD("Set/Tbh_On")
    for what, fn, key, val, times, want in (("once", T4, tbh, 1, 1, "PASSED"), ("twice", T4, tbh, 1, 2, "INVALID"),
                                            ("once, timed from it", T5, dem, 2, 1, "INVALID"),
                                            ("once, a fault pulse", T6, SIM("HP01", "Set/Fault"), 1, 1, "PASSED")):
        n = [0]
        def lose(v, sim):
            if v.get(key) == val and T.now.staged and n[0] < times:
                n[0] += 1; return True
            return False
        LiveSim.shared, LiveSim.lose = None, lose
        try:
            got = "PASSED" if (fn(sim=False) if fn is T4 else fn()) else "FAILED"
        except Invalid as ex:
            got = "INVALID"; print(f"[lost write] {ex}")
        finally:
            LiveSim.shared, LiveSim.lose = shared, None
        good = n[0] == times and got == want
        print(f"[lost write] {key} lost {what}: {got} {'as it must' if good else 'WRONG'}", flush=True)
        ok &= good
    return ok


def T8_sim():
    """Live-sim: test 8 at every position of the 10 s rows against the event; the first that fails ends it. Ctl reads the
    model in the same cycle here (the interpreter delivers a cycle late; the server can do either): the priority then
    heats the tank so soon that some positions have no row with D2 < 40, as on the server. On a bench of its own: the
    shared one goes to the next tests as if this had not run."""
    from benchlib import LiveSim, SRV
    shared, LiveSim.shared = LiveSim.shared, None
    try:
        LiveSim(("Main",), "T8")                                              # makes the bench
        inst = LiveSim.shared.b.inst
        ctl = inst[f"{SRV}/{M}/Ctl"] = inst.pop(f"{SRV}/{M}/Ctl")             # last of the cycle
        step = ctl.code.step
        def fresh(v, st, ext, clk):
            if ext is ctl.ext:                                                # not the baseline's copy: same code
                ext.update({dst: src.v[sid] for dst, src, sid in ctl.links})
            step(v, st, ext, clk)
        ctl.code.step = fresh
        return all(T8(k) for k in range(10))
    finally:
        LiveSim.shared = shared


def T8(phase=None):
    if LIVE_SIM and phase is None and not T8_sim():
        return False
    t = T("T8"); t.stage(base=10 * 3600)
    t.trace(1800, K2)
    rows = t.warp_1(K2)
    t.log("draw 0.5 l/s for 20 min")
    t.set({f"{SITE}/Draw/Pulse_Ls": 0.5, f"{SITE}/Draw/Pulse_Min": 20})
    if phase is not None:
        t.b.sleep((phase - int(t.b.t)) % 10 or 10); t.log(f"live-sim: row phase {phase} of 10")
    t0 = t.tp(); t.cmd(f"{SITE}/Draw/Pulse_Go", timed=True)
    d1, prio, pt = MOD("Sensors/D1"), CTL("HW/Prio"), CTL("HW/Prio_T")
    rows += t.trace(20 * 60, K2, stop=lambda s: s[prio] >= 0.5)
    d2 = MOD("Sensors/D2")
    on = bracket(rows, lambda r: r[prio] >= 0.5)
    begin = on and by_timer(t, on[1], pt)
    # up to the row that shows the priority: after it the tank is being heated
    low = seen([r for r in rows if on is None or r["tp"] <= on[1]["tp"]], lambda r: r[d1] < 50 or r[d2] < 40)
    if LIVE and low is None and on and on[0]:
        # the priority heats the tank within a row: no row shows the limit passed. The moment comes from the straight
        # line through the two rows before, as in test 1; if that line leads there within a row, the limit was passed
        # between the last row before the priority and the first row with it
        q = [r for r in rows if r["tp"] <= on[0]["tp"]]
        x = [c for c in (crossing(q, begin[1], lambda r: r[d1] - 50), crossing(q, begin[1], lambda r: r[d2] - 40)) if c is not None]
        if x:
            low = (on[0]["tp"], on[1]["tp"])
            t.log(f"no row shows D1 < 50 or D2 < 40 (last row before the priority: D1 {on[0][d1]:.2f}, D2 {on[0][d2]:.2f}). "
                  f"Estimate from the straight line through the two rows before: the priority began "
                  f"{sum(begin) / 2 - min(x):+.1f} s after the limit was passed (its timer is exact to a cycle, "
                  f"{t.warp:g} s); the range below is what one row allows")
    t.delay("priority after D1 < 50 or D2 < 40", low, begin, 0, 60)
    if on is None:
        return t.save()
    t.set({f"{SITE}/Clock/Warp": 10})
    rows += t.trace(3 * 3600, K2)
    t.log(f"lowest D1 {min(r[d1] for r in rows):.1f} degC")
    pr = on[1]["tp"]
    off = bracket(rows, lambda r: r[prio] < 0.5, after=pr + 1)
    t.delay("length of the priority", begin, off and (off[0]["tp"], off[1]["tp"]), 0, 2700 + 20, 60, "min")
    end = off and off[1]["tp"]
    hot = first(rows, lambda r: r[d1] >= 58, after=(pr or 0))
    lost = hot is not None and not t.whole("D1 at 58 degC", hot)
    t.check(lost or hot is not None and t.within(hot - t0, 0, 90 * 60), f"D1 >= 58 degC "
            f"{None if hot is None else round((hot - t0) / 60)} min after the draw began ({t.allowed(0, 90 * 60, 'min', 60)})", lost)
    resume = first(rows, lambda r: r[CTL("Out/Div")] < 0.5 and (r[HP("HP01", "Seq/Comp")] + r[HP("HP02", "Seq/Comp")]) > 0,
                   after=(end or 0))
    t.check(resume is not None, f"buffer charging resumed after the priority (at "
                                f"{None if resume is None else round((resume - t0) / 60)} min)")
    tin_ok(t, rows)
    return t.save()


def T9():
    t = T("T9"); t.stage(tank_a=(46, 40))
    t.trace(3600, K2)
    t0 = t.stim({f"{SITE}/Weather/Ovr": -18, f"{SITE}/Weather/Ovr_On": 1})
    t.log("T_out stepped to -18 degC")
    rows = t.trace(6 * 3600, K2)
    both = bracket(rows, lambda r: r[HP("HP01", "Seq/Comp")] >= 0.5 and r[HP("HP02", "Seq/Comp")] >= 0.5)
    pk = bracket(rows, lambda r: r[CTL("Peak/Stages")] >= 1)
    span = lambda b: b and (b[0]["tp"] if b[0] else t0, b[1]["tp"])
    since = both and tuple(max(x, t0) for x in span(both))
    t.delay("peak stage 1 after both units ran below the bivalence point", since, span(pk), None, 600, 60, "min")
    tail = [r for r in rows if r["tp"] >= t0 + 3600]
    dev = max(abs(r[MOD("Bldg/T_Sup")] - r[CTL("Curve/T_Curve")]) for r in tail)
    t.check(dev <= 1.0, f"T_sup within 1 K of the curve from the 2nd hour on (largest deviation {dev:.2f} K)")
    tin_ok(t, rows)
    t.log(f"T_in at the end {t.b.get(MOD('Bldg/T_In')):.2f} degC; peak stages at the end {t.b.get(CTL('Peak/Stages')):.0f}")
    return t.save()


def T10():
    t = T("T10"); t.stage(tout=-10)
    before = t.trace(2 * 3600, K2)[-1:]                        # the fault may show in the next row already
    lead = int(t.b.get(CTL("Stage/Lead"))); ld, lg = ("HP01", "HP02") if lead == 1 else ("HP02", "HP01")
    t0 = t.stim({SIM(ld, "Set/Fault"): 1, SIM(lg, "Set/Fault"): 0})     # both written: both are in the trace
    t.log(f"lead {ld} faulted")
    rows = before + t.trace(6 * 3600, K2)
    dead = bracket(rows, lambda r: r[HP(ld, "Seq/Comp")] < 0.5)
    if not t.check(dead is not None and dead[0] is not None, f"{ld} stopped on its fault"):
        return t.save()
    on = [r for r in rows if r["tp"] <= t0 + 3600]
    n = sum(r[HP(lg, "Seq/Comp")] < 0.5 for r in on)
    t.check(n == 0, f"{lg} carries on: it runs in all {len(on)} rows of the hour after the fault ({n} without)")
    pk = bracket(rows, lambda r: r[CTL("Peak/Stages")] >= 2)
    t.delay(f"two peak stages after {ld} stopped", by_timer(t, dead[1], HP(ld, "Seq/Off_T")) if LIVE else (t0, t0),
            pk and (pk[0]["tp"] if pk[0] else t0, pk[1]["tp"]), None, 600, 60, "min")
    tail = [r for r in rows if r["tp"] >= t0 + 3600]
    d1 = min(r[MOD("Sensors/D1")] for r in tail)
    sup = min(r[MOD("Bldg/T_Sup")] - r[CTL("Curve/T_Curve")] for r in tail)
    t.check(d1 >= 55, f"D1 >= 55 degC after the first hour (lowest {d1:.1f})")
    t.check(sup >= -2, f"T_sup >= T_curve - 2 K after the first hour (lowest {sup:.2f} K)")
    tin_ok(t, rows)
    t.set({SIM(ld, "Set/Fault"): 0})
    return t.save()


def T11():
    K11 = K2 + [CTL("Charge/B1_Sub")]
    t = T("T11"); t.stage(warp=1, tout=0)                            # 0 degC: the units cycle
    t.trace(120, K2)
    t0 = t.stim({MOD("Set/B2_Fail"): 1})
    rows = t.trace(60, K2 + [TK("TankA", "Layers/Fault2")])
    al = first(rows, lambda r: r[TK("TankA", "Layers/Fault2")] >= 0.5)
    lost = al is not None and not t.whole("B2 fault", al)
    t.check(lost or t.within(None if al is None else al - t0, -1e9, 10), f"B2 fault {None if al is None else round(al - t0)} s "
            f"after the open circuit (<= 10 s{', live <= %g' % (10 + t.slack()[1]) if LIVE else ''})", lost)
    t.set({f"{SITE}/Clock/Warp": 10})
    rows = t.trace(2 * 3600, K2)
    sub = [abs(r[CTL("Charge/B2_Sub")] - (r[MOD("Sensors/B1")] - 3)) for r in rows[2:]]
    t.check(max(sub) < 0.3, f"charging decided on the substitute B1 - 3 K (largest difference {max(sub):.2f} K, < 0.3 K: "
                            f"one cycle of binding latency)")
    t.set({MOD("Set/B4_Fail"): 1}); t.log("B4 open circuit too")
    rows2 = t.trace(2 * 3600, K2)
    # Stop_Sig is one cycle (10 plant s) behind the model: in the row where the diverter turns between hot water and
    # buffer the condenser moves by 9 to 17 K in that cycle. Those rows are left out, one per turn of the diverter
    div, tci = (lambda r: r[CTL("Out/Div")] >= 0.5), lambda r: SIM("HP01" if r[CTL("Stage/Lead")] == 1 else "HP02", "Model/T_Ci")
    ss = [(min(abs(r[CTL("Charge/Stop_Sig")] - q[tci(r)]) for q in (p, r)), div(p) != div(r)) for p, r in zip(rows2[3:], rows2[4:])]
    kept, turns = [d for d, c in ss if not c], len(edges(rows2, CTL("Out/Div"))) + len(edges(rows2, CTL("Out/Div"), False))
    t.check(kept and max(kept) < 0.3 and len(ss) - len(kept) <= turns,
            f"stop decided on the lead's condenser in (largest difference {max(kept, default=float('nan')):.2f} K, < 0.3 K, in "
            f"{len(kept)} rows; {len(ss) - len(kept)} rows left out, at most {turns} = turns of the diverter in the trace: "
            f"one cycle of binding latency in the row where the diverter turns)")
    st = edges(rows2, HP("HP01", "Seq/Comp"), False) + edges(rows2, HP("HP02", "Seq/Comp"), False)
    t.log(f"{len(st)} stops with B2 and B4 lost")
    n = len(edges(rows + rows2, HP("HP01", "Seq/Comp")) + edges(rows + rows2, HP("HP02", "Seq/Comp")))
    t.check(n >= 1, f"units started {n} times on the substitutes")
    for u in ("HP01", "HP02"):
        limits(t, rows + rows2, u)
    tin_ok(t, rows + rows2)
    # the top sensor, on which the peak release, its cut and the expensive hours decide, at the worst time: a unit lost
    t.set({MOD("Set/B2_Fail"): 0, MOD("Set/B4_Fail"): 0, f"{SITE}/Weather/Ovr": -10})
    t.log("B2 and B4 back; -10 degC")
    t.trace(2 * 3600, K11)
    lead = "HP01" if t.b.get(CTL("Stage/Lead")) == 1 else "HP02"
    t0 = t.stim({SIM(lead, "Set/Fault"): 1, SIM("HP02" if lead == "HP01" else "HP01", "Set/Fault"): 0, MOD("Set/B1_Fail"): 1})
    t.log(f"B1 open circuit (it reads 150 degC) and {lead} faulted")
    rows3 = t.trace(4 * 3600, K11)
    tail = [r for r in rows3 if r["tp"] >= t0 + 3600]
    top = max(r[CTL("Charge/B1_Sub")] for r in tail)
    t.check(top < 60, f"the programs decide on a substitute for B1 (highest {top:.1f} degC)")
    gap = lambda r: r[MOD("Bldg/T_Sup")] - r[CTL("Curve/T_Curve")]
    sup, cut = min(map(gap, tail)), [r for r in tail if r[CTL("Peak/Peak_N")] < 2 and gap(r) < -1]
    t.check(not cut, f"the two stages for the lost unit are never cut while the supply is over 1 K short ({len(cut)} of {len(tail)} rows)")
    t.check(sup >= -2, f"T_sup >= T_curve - 2 K after the first hour, as in test 10 with a good B1 (lowest {sup:.2f} K)")
    tin_ok(t, rows3)
    t.set({MOD("Set/B1_Fail"): 0, SIM(lead, "Set/Fault"): 0})
    return t.save()


def T12():
    t = T("T12"); t.stage(base=6 * DAY + 1.5 * 3600, dis=True, tank_b=56)
    rows = t.trace(4 * 3600, K2 + [CTL("Dis/Done"), CTL("Dis/Failed"), CTL("Dis/E_Dis"), CTL("Dis/Window")])
    hf, wd = f"{SITE}/Clock/Hf", t.b.get(f"{SITE}/Clock/Wday")
    clear = [r for r in rows if min(abs(r[hf] - 2), abs(r[hf] - 5)) > 0.01]            # 36 s around the two edges left out
    bad = [round(r[hf], 2) for r in clear if (r[CTL("Dis/Window")] >= 0.5) != (2 <= r[hf] < 5)]
    n = sum(r[CTL("Dis/Window")] >= 0.5 for r in clear)
    t.check(n > 0 and not bad and wd == 7, f"window open in every row from 02:00 to 05:00 and in no other ({n} of {len(clear)} "
                                           f"rows open, weekday {wd:.0f} = Sunday, wrong at {bad[:5]})")
    best, run, last = 0, 0, None
    for r in rows:
        if r[MOD("Sensors/D2")] >= 62 and r[CTL("Dis/Window")] >= 0.5:
            run = run + (r["tp"] - last if last is not None else 0); best = max(best, run)
        else:
            run = 0
        last = r["tp"]
    t.check(best >= 3600, f"D2 >= 62 degC held {best / 60:.0f} min inside the window (>= 60)")
    t.check(t.b.get(CTL("Dis/Done")) == 1 and t.b.get(CTL("Dis/Failed")) == 0, "done, no failure alarm")
    tin_ok(t, rows)
    e = max(r[CTL("Dis/E_Dis")] for r in rows)
    t.check(e > 0, f"energy of the disinfection reported: {e:.1f} kWh")
    return t.save()


# ============================================ stage 3: price, PV, guard, baseline ==================================
K3 = K2 + [EN(s) for s in ("Mode/Mode", "Mode/Guard_Left", "Mode/Guard_Event", "Meter/P_Meter", "Meter/E_Hour",
                           "Meter/E_Last_Hour", "Guard/Exc_Hour", "Guard/Exc_Count", "Guard/Viol_Count",
                           "Guard/Blk_Lag", "Guard/Blk_Peak", "Guard/Blk_Imm", "PV/PV_Run", "KPI/Cost_Day",
                           "KPI/E_Imp_Day", "KPI/E_Exp_Day", "KPI/E_17_20", "KPI/Saving_Pct", "PV/Import5", "PV/Export5",
                           "PV/Coast", "PV/PV_Run2")] + [CTL("Charge/Cap_Reached"), CTL("Charge/Charge")] + \
     [EN(s, "Base") for s in ("KPI/Cost_Day", "KPI/E_Exp_Day", "KPI/E_17_20", "Meter/P_Meter")] + \
     [f"{PRICE}/Now/P_Now", f"{PRICE}/Rank/Class", f"{PRICE}/Rank/N_Known", CTL("Curve/Cheap"), CTL("Curve/Expensive"),
      HP("HP01", "Seq/Comp", "Base"), HP("HP02", "Seq/Comp", "Base"), MOD("Bldg/T_In", "Base"), MOD("Sensors/B1", "Base")]
TEST13 = [3, 2, 2, 2, 3, 5, 12, 18, 20, 15, 8, 6, 5, 5, 6, 9, 16, 25, 30, 22, 14, 8, 5, 4]


def T13():
    t = T("T13", ("Main", "Base")); t.stage(base=0, sine=(2, 2), energy=True, tank_a=(38, 33))
    t.set({f"{PRICE}/Set/Test": 1})
    rows = t.trace(DAY - 30, K3, end=DAY - 30)
    same_start(t, rows)
    prof = TEST13 + [p + 2 for p in TEST13]
    cnt, sp = {}, spacing(rows)
    for r in rows:
        if r[CTL("Curve/Cheap")] >= 0.5:
            h = int(r[f"{SITE}/Clock/Hf"]); cnt[h] = cnt.get(h, 0) + sp
    # one row may carry the class of the hour before (binding latency)
    over = sorted(h for h, x in cnt.items() if x > max(60, sp))
    bad = []
    for h in over:
        known = prof[h:]
        rank = sum(1 for p in known if p < prof[h])
        if not rank < len(known) / 4:
            bad.append(h)
    t.check(over and not bad, f"over-charge (cheap) hours {over} (more than {'one row, %.0f s' % sp if LIVE else '1 min'} in the hour): every one in the cheapest quarter of the known hours"
                              f"{'' if not bad else ' (not: %s)' % bad}")
    ev = [r for r in rows if 17 <= r[f"{SITE}/Clock/Hf"] < 20]
    # both units at once: from the times their compressors ran (live: from their own timers), so an overlap between two
    # rows counts too; the first cycles after 17:00 belong to the hour before (binding latency)
    lo, hi = 17 * 3600, 20 * 3600
    ran = [[(max(a, lo), min(b if b is not None else rows[-1]["tp"], hi)) for a, b, *_ in unit_runs(rows, u)] for u in ("HP01", "HP02")]
    both = sum(max(0, min(b, d) - max(a, c)) for a, b in ran[0] for c, d in ran[1])
    t.check(both <= 3 * t.warp, f"17-20: never both units (together {both:.0f} s by their run times, allowed {3 * t.warp:.0f} s = "
                                f"3 cycles)")
    st = [x for u in ("HP01", "HP02") for x in edges(ev, HP(u, "Seq/Comp"))]
    lost = {x for x in st if not t.whole(f"start at {x / 3600:.2f} h", x)}
    bad = [round(x / 3600, 2) for x in st if x not in lost and not at_edge(ev, x if LIVE else x - 10, lambda r: r[CTL("HW/Prio")] >= 0.5 or
                                                         r[MOD("Sensors/B1")] < r[CTL("Curve/T_Curve")] + 1 + (0.3 if LIVE else 0))]
    t.check(not bad, f"17-20: {len(st)} starts, each on B1 < T_curve + 1 K (or hot water priority)"
                     f"{', live within 0.3 K in the rows around the start' if LIVE else ''} {bad or ''}", bool(lost))
    e = {k: final(t, rows, k) for k in (EN("KPI/E_17_20"), EN("KPI/E_17_20", "Base"), EN("KPI/Cost_Day"),
                                        EN("KPI/Cost_Day", "Base"))}
    t.check(e[EN("KPI/E_17_20")] < e[EN("KPI/E_17_20", "Base")],
            f"electricity 17-20: {e[EN('KPI/E_17_20')]:.1f} kWh against the baseline's {e[EN('KPI/E_17_20', 'Base')]:.1f}")
    c, cb = e[EN("KPI/Cost_Day")], e[EN("KPI/Cost_Day", "Base")]
    t.check(c < cb, f"cost of the day {c:.2f} EUR against the baseline's {cb:.2f} EUR ({(cb - c) / cb * 100:.1f} % less)")
    tin_ok(t, rows)
    tin_ok(t, [{MOD("Bldg/T_In"): r[MOD("Bldg/T_In", "Base")]} for r in rows], what="baseline: ")
    return t.save()


def T14():
    t = T("T14", ("Main", "Base")); t.stage(base=0, tout=5, energy=True, pv=True, tank_a=(36, 32))
    t.set({**{f"{PRICE}/Set/P{j:02d}": 10 for j in range(48)}, f"{PRICE}/Set/Start": 0, f"{PRICE}/Set/Count": 48,
           f"{PRICE}/Set/Test": 0})
    # the PV forecast writer: surplus (export > 8 kW with the units off) expected 09-17 (11-12 cloudy, still inside)
    t.set({EN("Set/Sur_From"): 9, EN("Set/Sur_To"): 17})
    rows = t.trace(DAY - 30, K3, end=DAY - 30)
    same_start(t, rows)
    pre = [r for r in rows if 7 <= r[f"{SITE}/Clock/Hf"] < 9]
    over = [r for r in pre if r[CTL("Curve/T_Cs")] > r[CTL("Curve/T_Curve")] + 3.01]
    t.check(not over, f"07-09 (two hours before the expected surplus): no charging above the curve's need (T_cs = "
                      f"T_curve + 3 K; coast mode in {sum(r[EN('Mode/Mode')] == 3 for r in pre)} of {len(pre)} samples, "
                      f"{len(over)} samples over-charging)")
    pvr = runs(rows, EN("PV/PV_Run"))
    withu = [a for a, b in pvr if any(r[HP("HP01", "Seq/Comp")] + r[HP("HP02", "Seq/Comp")] > 0 and r[EN("PV/PV_Run")] >= 0.5
                                      for r in rows if a <= r["tp"] <= (b or 1e18))]
    t.check(len(withu) >= 1, f"a unit ran on PV surplus ({len(pvr)} PV runs: {[round(a / 3600, 1) for a, _ in pvr]} h)")
    e, eb = final(t, rows, EN("KPI/E_Exp_Day")), final(t, rows, EN("KPI/E_Exp_Day", "Base"))
    t.check(eb > 0 and e <= 0.75 * eb, f"export {e:.1f} kWh against the baseline's {eb:.1f} kWh "
                                       f"({'-' if eb <= 0 else round((1 - e / eb) * 100)} % less, >= 25 %)")
    b1 = max(r[MOD("Sensors/B1")] for r in rows)
    t.check(b1 <= 55, f"B1 never above 55 degC (highest {b1:.1f})")
    return t.save()


def T15():
    t = T("T15"); t.stage(base=12 * 3600, tout=-20, energy=True, tank_a=(52, 46))
    t.set({f"{PRICE}/Set/Test": 0, f"{PRICE}/Set/Count": 0})          # no prices: normal mode, only the guard acts
    rows = t.trace(6 * 3600, K3)
    # the two counts run on from whatever the server saw before this test: judged from the first row
    v0, x0 = (rows[0][EN(f"Guard/{k}")] if LIVE else 0 for k in ("Viol_Count", "Exc_Count"))
    t.set({f"{SITE}/Draw/Pulse_Ls": 0.5, f"{SITE}/Draw/Pulse_Min": 20}); t.cmd(f"{SITE}/Draw/Pulse_Go")
    t.log("draw 0.5 l/s for 20 min at 18:00")
    rows += t.trace(6 * 3600 + 300, K3, end=12 * 3600 + 300)               # past midnight: the last hour closes too
    by = {}
    for r in rows:                              # clock hours; the first 20 s still show the hour before (binding latency)
        if r["tp"] % 3600 >= 20:
            by.setdefault(int(r["tp"] // 3600), []).append(r)
    hours = [(12 + h, by[h + 1][0][EN("Meter/E_Last_Hour")], any(r[EN("Guard/Exc_Hour")] >= 0.5 for r in by[h]))
             for h in sorted(by) if h + 1 in by]
    t.check([h for h, _e, _x in hours] == list(range(12, 24)), f"all twelve clock hours 12..24 complete ({len(hours)})")
    over = [(h, round(e, 1), x) for h, e, x in hours if e > 50]
    t.log("clock hours (hour, kWh, exception): " + ", ".join(f"{h}:{e:.1f}{'*' if x else ''}" for h, e, x in hours))
    t.check(all(x for _h, _e, x in over), f"no clock hour above 50 kWh without a logged exception (above: {over})")
    t.check(t.b.get(EN("Guard/Viol_Count")) - v0 == 0, "the program's own count of unexcused hours is 0")
    t.log(f"exceptions logged: {t.b.get(EN('Guard/Exc_Count')) - x0:.0f}")
    return t.save()


K16 = K3 + [CTL(s) for s in ("HW/Tap_Short", "HW/Space_Turn", "HW/Space_Short", "Peak/Hour_Tight", "Peak/Give_Way")] + \
      [EN("Guard/Shed")]              # what decides whose turn the rest of the clock hour is


def clock_hours(rows, base):
    """[(clock hour, kWh, exception logged)] of the hours in the rows; the first 20 s of an hour still show the hour
    before (binding latency). The last hour counts with what it had used in the last row."""
    by = {}
    for r in rows:
        if r["tp"] % 3600 >= 20:
            by.setdefault(int(r["tp"] // 3600), []).append(r)
    return [(base + h, by[h + 1][0][EN("Meter/E_Last_Hour")] if h + 1 in by else by[h][-1][EN("Meter/E_Hour")],
             any(r[EN("Guard/Exc_Hour")] >= 0.5 for r in by[h])) for h in sorted(by)]


def comfort_guard(rows):
    """The task's hard limits, from the rows of test 16 (sweep16.py judges the same): the longest time T_sup is more
    than 5 K below the curve (s), the deepest it gets (K), the clock hours, those above 50 kWh without an exception."""
    gap = [{"tp": r["tp"], "low": float(r[MOD("Bldg/T_Sup")] < r[CTL("Curve/T_Curve")] - 5)} for r in rows]
    long = max([(rows[-1]["tp"] if b is None else b) - a for a, b in runs(gap, "low")] or [0])
    hours = [q for q in clock_hours(rows, 16) if q[0] < 24]       # live the trace ends a row after midnight: not judged
    return long, max(r[CTL("Curve/T_Curve")] - r[MOD("Bldg/T_Sup")] for r in rows), hours, \
        [(h, round(e, 1)) for h, e, x in hours if e > 50 and not x]


SPELLS, SHORT = 16, 3            # test 16: turns of the immersion heater (and of the boiler) in the evening, and heater turns under 9 min


def T16():
    t = T("T16"); t.stage(base=16 * 3600, sine=(-4, 0), energy=True, tank_a=(44, 38))
    t.set({f"{PRICE}/Set/Test": 1})
    rows = t.trace(1800, K16)
    t.set({f"{SITE}/Weather/Ovr": -16, f"{SITE}/Weather/Ovr_Rate": 6, f"{SITE}/Weather/Ovr_On": 1})
    t.log("cold front: -4 -> -16 degC in 2 h, from 16:30 (expensive hours 17-20)")
    rows = t.trace(7.5 * 3600, K16, end=8 * 3600 - 30)
    exp_rows = [r for r in rows if r[CTL("Curve/Expensive")] >= 0.5]
    t.check(len(exp_rows) > 0, f"expensive mode was active ({len(exp_rows)} samples)")
    g = first(rows, lambda r: r[EN("Mode/Guard_Left")] >= 0.5)
    t.check(g is not None, f"expensive mode left by the supply guard at {clock(16 * 3600 + (g or 0))}")
    # judged: every stretch that begins from the start of the front (16:30) to 2 h after the last expensive hour (22:00),
    # each followed until it is over; the later ones are reported
    lag = [{"tp": r["tp"], "low": float(r[MOD("Bldg/T_Sup")] < r[CTL("Curve/T_Curve")] - 1)} for r in rows]
    low = [(16 * 3600 + a, None if b is None else b - a) for a, b in runs(lag, "low")]
    row = spacing(rows) if LIVE else 0
    show = lambda q: ", ".join(f"{clock(a)} {'open at the end' if x is None else f'{x / 60:.1f} min'}" for a, x in q) or "none"
    judged, later = [q for q in low if q[0] < 22 * 3600], [q for q in low if q[0] >= 22 * 3600]
    # a gap at an edge: the length is known to the row on the far side of the gap, one gap longer or shorter
    lost = {a for a, x in judged if not all([t.whole(f"stretch of low supply at {clock(y)}", y - 16 * 3600)
                                             for y in ((a,) if x is None else (a, a + x))])}
    t.log(f"T_sup below T_curve - 1 K, begun 16:30..22:00: {show(judged)}")
    t.log(f"the same, begun after 22:00 (reported, not judged): {show(later)}")
    t.check(all(x is not None and x <= 1800 + row for a, x in judged if a not in lost),
            f"T_sup below T_curve - 1 K for {max([x or 0 for _a, x in judged] or [0]) / 60:.1f} min at the longest, every stretch "
            f"closed (<= 30: the guard's own 10 min + recovery{f'; live one trace row more, {(1800 + row) / 60:.1f}' if LIVE else ''})", bool(lost))
    # the task's hard limits under the 50 kWh hour, with the expensive mode left (above) and T_in (below)
    long, deep, hours, over = comfort_guard(rows)
    t.check(long <= 1800, f"T_sup never below T_curve - 5 K for 30 min (longest {long / 60:.1f} min, deepest {deep:.2f} K)")
    t.log("clock hours (hour, kWh, exception): " + ", ".join(f"{h}:{e:.1f}{'*' if x else ''}" for h, e, x in hours))
    t.check([h for h, _e, _x in hours] == list(range(16, 24)) and not over,
            f"no clock hour above 50 kWh without a logged exception ({len(hours)} hours, above: {over})")
    # the immersion heater and the peak stage share the hour: neither may chatter against the other
    imm = [(b - a) / 60 for a, b in runs(rows, CTL("HW/Imm")) if b is not None and a > rows[0]["tp"]]
    stg = [(b - a) / 60 for a, b in runs([{"tp": r["tp"], "on": float(r[CTL("Peak/Stages")] >= 1)} for r in rows], "on")
           if b is not None and a > rows[0]["tp"]]
    short = [x for x in imm if x < 9]
    t.check(len(imm) <= SPELLS and len(short) <= SHORT, f"immersion heater on {len(imm)} times in 7.5 h (at most {SPELLS}), "
            f"{len(short)} of them for less than 9 min (at most {SHORT}); shortest {min(imm or [0]):.1f} min")
    t.check(len(stg) <= SPELLS, f"peak boiler on {len(stg)} times (at most {SPELLS}), shortest {min(stg or [0]):.1f} min")
    tin_ok(t, rows)
    return t.save()


TESTS = {"1": T1, "2": T2, "3": T3, "4": T4, "5": T5, "6": T6, "7": T7, "8": T8, "9": T9, "10": T10, "11": T11,
         "12": T12, "13": T13, "14": T14, "15": T15, "16": T16}
GROUPS = {"s1": "1 2 3 4 5 6", "s2": "7 8 9 10 11 12", "s3": "13 14 15 16"}

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")] or ["all"]
    sel = []
    for a in args:
        sel += list(TESTS) if a == "all" else GROUPS.get(a, a.lstrip("T")).split()
    real = LIVE and not LIVE_SIM
    res, record, sets = {}, "--record-trace" in sys.argv and not LIVE, {}
    if real and len(sel) == len(TESTS):                        # one run, one set of files: none of an older run stays
        for x in os.listdir(OUT):
            if re.fullmatch(r"T\d+(_\w+)?\.(txt|csv)|summary\.txt|server\.txt", x):
                os.remove(os.path.join(OUT, x))
    restarts, tries, todo, srv = 0, {}, list(sel), None
    def server(n, when):
        x = server_state()
        line = f"{time.strftime('%F %T')} T{n} {when}: server process " + (f"started {x[0]}, {x[1]} MB" if x else "gave no answer")
        print(line, flush=True); open(os.path.join(OUT, "server.txt"), "a").write(line + "\n")
        return x
    while todo:
        n = todo.pop(0)
        t0 = time.time()
        if record:
            import benchlib; benchlib.TOUCHED.clear()
        if real and "--no-set-trace" not in sys.argv:            # the harness with this test's trace
            for k in (1, 2, 3):
                try:
                    o = call([os.path.join(HERE, "set_trace.sh"), n], 900)
                except Cut as ex:
                    o = subprocess.CompletedProcess([], 1, "", str(ex))
                if o.returncode == 0 and re.search(rf"imported .*{F}-iot\.xml", o.stdout):
                    break
                print(f"set_trace {n}: import not confirmed (try {k} of 3)\n" + "\n".join((o.stdout + o.stderr).splitlines()[-4:]), flush=True)
                time.sleep(60 * k if k < 3 else 0)
            else:
                res[n] = False
                print(f"T{n}: not run, no trace on the server. Run stopped."); break
        if real:
            srv = server(n, "before")
        gone = None
        try:
            res[n] = TESTS[n]()
        except (Invalid, Cut) as ex:
            res[n], gone = None, str(ex) if isinstance(ex, Invalid) else f"connection cut: {ex}"
            restarts += isinstance(ex, Restarted)
            if T.now and not T.now.done:
                T.now.lines.append(gone); T.now.write("INVALID")
        except Exception as ex:                                  # a crash is a failure with its reason
            import traceback; traceback.print_exc()
            res[n] = False
            open(os.path.join(OUT, f"T{n}.txt"), "a").write(f"CRASH {ex!r}\nT{n}: FAILED\n")
        if real:
            now = server(n, "after")
            if srv and now and now[0] != srv[0]:
                restarts += not (gone and "plant clock back" in gone)
                gone = f"{gone + '; ' if gone else ''}server process started {now[0]}, before the test {srv[0]}"
        if record:
            sets[f"T{n}"] = sorted(benchlib.TOUCHED | {TP, f"{SITE}/Clock/Warp_Eff"})   # + what the live stage reads
        print(f"   ({time.time() - t0:.1f} s wall)", flush=True)
        if gone:
            res[n] = None; k = tries[n] = tries.get(n, 0) + 1
            for e in ("txt", "csv"):
                p = os.path.join(OUT, f"T{n}.{e}")
                if os.path.exists(p) and os.path.getmtime(p) >= t0:
                    os.replace(p, os.path.join(OUT, f"T{n}_invalid{k}.{e}"))
            with open(os.path.join(OUT, f"T{n}_invalid{k}.txt"), "a") as f:
                f.write(f"INVALID: {gone}\n")
            print(f"T{n}: INVALID: {gone}", flush=True)
            if restarts > 1:
                print("second restart of the server: run stopped"); break
            if k == 1:
                print(f"T{n}: run once more", flush=True); todo.insert(0, n); continue
        if real and not res[n] and "--keep-going" not in sys.argv:
            print(f"T{n} did not pass: run stopped (--keep-going runs on)"); break
    if record:                         # what each test reads and writes: the live trace groups (make_iot.py TRACE=)
        tp = os.path.join(HERE, "trace_sets.json")
        old = json.load(open(tp)) if os.path.exists(tp) else {}
        old.update(sets)
        json.dump({k: old[k] for k in sorted(old, key=lambda k: int(k[1:]))}, open(tp, "w"), indent=0)
        print(f"trace_sets.json: {', '.join(f'{k} {len(v)}' for k, v in sets.items())} points")
    lines = [f"T{n}: {'INVALID' if ok is None else 'PASSED' if ok else 'FAILED'}" for n, ok in res.items()]
    print("\n".join(lines))
    if len(res) == len(TESTS):
        open(os.path.join(OUT, "summary.txt"), "w").write("\n".join(lines) + "\n")
