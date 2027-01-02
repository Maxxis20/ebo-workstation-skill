#!/usr/bin/env python3
"""test.py [--live] [test ...] - scripted tests of the fire matrix (the task, sections 2 and 3; PROMPT.md).

Default bench: OFFLINE (autsim.py runs the generated .aut files, bound by binds.json, set up by instances.json; a
fresh bench per test, so every test sets its own stage). --live: the programs on the EBO server (benchlib.Live,
after deploy.sh; README "Live on the server" for the live results and how they are judged).
Every test regenerates nothing except T9 (which edits matrix.csv, regenerates, checks, and restores it).
Results: results/<offline|live>/<test>.txt (log with PASS / FAIL lines), T<n>.csv where the brief asks for a table,
T<n>_events.csv (the sequence of events: every change of the watched signals, 0.1 s), damper_test_report.csv,
summary.txt (local only, not in the public copy).

Tests:  stage 1 (one damper):  D1 D2 D3 D4 D5 D6 D7          `d` runs them all
        whole plant:           T1 .. T11, T7S (schedule)        `t` runs them all
        `D1 --no-wait` (offline): D1 as it was until 2027-01-01, without the wait for the hold block; kept in D1-no-wait.txt, it FAILS
        stretch (stair pressurisation): ST1 ST2                  `s` runs them; `all` runs everything
Timing: a delay is judged with a lower AND an upper bound; a stimulus is timed from the moment it is read back
(the damper's own command change for travel times, as the brief defines them).
"""
import csv, hashlib, json, os, shutil, subprocess, sys, time
from benchlib import Offline, HERE, EFF

LIVE = "--live" in sys.argv
NO_WAIT = "--no-wait" in sys.argv
LIVE_EARLY, LIVE_LATE = 10, 75          # live windows: the trace lag plus one snapshot round (60 s), not the program timing
OUT = os.path.join(HERE, "results", "live" if LIVE else "offline")
os.makedirs(OUT, exist_ok=True)
ZONES = json.load(open(os.path.join(HERE, "zones.json")))["zones"]
DAMPERS = json.load(open(os.path.join(HERE, "dampers.json")))["dampers"]
EFFS = EFF["effects"]
F = EFF["site"]["folder"]
ZI = {z["id"]: k for k, z in enumerate(ZONES, 1)}

# --- paths --------------------------------------------------------------------------------------------------------
CA = f"{F}/Cause"
PL = f"{F}/Plant"
DT = f"{F}/DTest"
E = lambda i, s: f"{F}/Effects/{i}/Effect/Out/{s}"
DM = lambda i, s: f"{F}/Dampers/{i}/Damper/{s}"
SM = lambda i, s: f"{F}/Dampers/{i}/Sim/{s}"
LINE = lambda z: f"{PL}/Panel/Line_{ZI[z]}"
PHYS = [DM(d["id"], "Arb/Cmd_Out") for d in DAMPERS] + [E(e["id"], "Cmd") for e in EFFS if "plant" in e]
WATCH = ([f"{CA}/Zones/K{k}" for k in range(1, len(ZONES) + 1)] +
         [f"{CA}/Zones/{n}" for n in ("First", "Any_Row")] + [f"{CA}/Restart/Step", f"{CA}/Panel/Reset_Refused",
          f"{CA}/Panel/Common_Fault", f"{CA}/Panel/Silenced", f"{CA}/FF/FF", f"{CA}/Drill/Drill_St"] +
         [E(e["id"], s) for e in EFFS for s in ("Cmd", "State", "Failed", "Source")] +
         [DM(d["id"], s) for d in DAMPERS for s in ("State/State", "Arb/Source", "Test/Phase", "Test/Verdict")] +
         [f"{PL}/{e['plant']}/Fb" for e in EFFS if "plant" in e] + [f"{DT}/Seq/Test_Idx", f"{DT}/Seq/Test_Abort"])
PLANT_IO = json.load(open(os.path.join(HERE, "plant_io.json")))["Plant"]
STAIR_IDS = [s["id"] for s in json.load(open(os.path.join(HERE, "stairs.json")))["stairs"]]
STATE = {0: "CLOSED", 1: "OPENING", 2: "OPEN", 3: "CLOSING", 4: "TRAVEL_FAULT", 5: "MISMATCH", 6: "LS_FAULT",
         7: "POWER_LOSS"}


def rows_of_matrix():
    rows = list(csv.reader(open(os.path.join(HERE, "matrix.csv"))))
    head = rows[0][1:]
    return {r[0]: dict(zip(head, r[1:])) for r in rows[1:] if r}


def expect(e, cell):
    """Expected command of effect e for a matrix cell ('-' = its normal command)."""
    if cell in ("-", ""):
        return e["letters"].get(e["normal"], 0)
    return e["letters"][cell.split("+")[0]]


class T:
    def __init__(self, name, stage="plant"):
        self.name, self.lines, self.ok, self.t0 = name, [], True, time.time()
        if LIVE:
            from benchlib import Live
            self.b = Live()
        else:
            self.b = Offline(stage)
        if stage == "plant":
            self.b.log_events(WATCH)

    def log(self, s):
        line = f"{self.b.t:8.1f}s  {s}"
        print(f"[{self.name}] {line}", flush=True); self.lines.append(line)

    def check(self, cond, what):
        self.log(("PASS  " if cond else "FAIL  ") + what)
        self.ok &= bool(cond)
        return bool(cond)

    def window(self, el, lo, hi, what):
        if LIVE:   # live values come through an MQTT trace read over the remote command channel: whole seconds, lagging the
            lo, hi = lo - LIVE_EARLY, hi + LIVE_LATE   # cause by up to a poll or two; the delay is judged loosely
        return self.check(el is not None and lo <= el <= hi,
                          f"{what}: {'never' if el is None else f'{el:.1f} s'} (allowed {lo:.1f} .. {hi:.1f} s)")

    def delay(self, stim, sval, target, pred, max_s, t0):
        """Seconds from a stimulus to its effect. Live both are read from the same MQTT trace: the delay counts from
        the poll that first shows the written stimulus (its echo), so the trace's lag and the MQTT write's lag fall
        out (5 s poll resolution stays); without an echo it counts from the write."""
        keys = [target] + ([stim] if LIVE else [])
        el, rows = self.b.until(lambda s: pred(s[target]), max_s, keys)
        if el is None or not LIVE:
            return None if el is None else el - t0
        te = next((tt for tt, s in rows if s[stim] == sval), None)
        base = te if te is not None and te <= el else t0
        self.log(f"stimulus seen in the trace at +{base - t0:.1f} s, effect at +{el - t0:.1f} s"
                 + ("" if te is not None else " (no echo: counted from the write)"))
        return el - base

    def set(self, v):
        bad = self.b.set_confirm(v)
        self.log(f"set {v}" + (f"  NOT READ BACK {bad}" if bad else ""))
        if bad:
            self.check(False, f"written values did not arrive: {bad}")

    def save(self, table=None, head=None):
        res = "PASSED" if self.ok else "FAILED"
        if hasattr(self.b, "ask_"):   # not on the offline bench, which T9 uses also with --live
            self.lines.append(f"calls {self.b.ask_.n}, answers of another call refused {self.b.ask_.refused}")
        self.lines.append(f"{self.name}: {res}")
        open(os.path.join(OUT, f"{self.name}.txt"), "w").write("\n".join(self.lines) + "\n")
        if table is not None:
            with open(os.path.join(OUT, f"{self.name}.csv"), "w", newline="") as f:
                w = csv.writer(f); w.writerow(head); w.writerows(table)
        if getattr(self.b, "events", None):
            with open(os.path.join(OUT, f"{self.name}_events.csv"), "w", newline="") as f:
                w = csv.writer(f); w.writerow(["time_s", "signal", "from", "to"])
                w.writerows([(f"{t:.1f}", p, fmtv(a), fmtv(b)) for t, p, a, b in self.b.events])
        print(f"== {self.name}: {res}", flush=True)
        return self.ok

    # --- plant helpers --------------------------------------------------------------------------------------
    def wait_for(self, keys, cond, max_s=120):
        """A state to judge: offline read now; live wait (up to max_s + the trace lag) for the trace to show it, so a
        stale or late value is not taken as the truth. Returns the last read (the values are logged live)."""
        if LIVE:
            _, rows = self.b.until(cond, max_s, keys, every=10)
            s = rows[-1][1] if rows else self.b.snap(keys)
            self.log("read " + ", ".join(f"{k.split('/', 2)[-1]}={fmtv(v)}" for k, v in s.items()))
            return s
        return self.b.snap(keys)

    def fresh(self):
        """A new start: offline a new bench; live the running programs brought back to normal (normal())."""
        if LIVE:
            self.normal()
        else:
            self.b = Offline("plant"); self.b.log_events(WATCH)

    def normal(self, timeout=900):
        """Live only: the server's programs keep what the test before left (latched rows, faults, a test or drill
        running); offline every test starts from a new bench. Every fault and test input back to its deployed
        value, a running drill or damper test stopped, the panel reset, Restart given, travel faults reset; then
        wait until no row is active, the restart is done, both AHUs run and all dampers are OPEN."""
        self._normal_done = True
        fb = Offline("plant"); fb.run(1)          # the deployed values = the program defaults + instances.json

        def dv(p):
            try:
                return fb.get(p)
            except Exception:
                return 0
        pts = ([f"{PL}/Faults/{k.split('/', 1)[1]}" for k in PLANT_IO if k.startswith("Faults/")] +
               [f"{PL}/Panel/{n}" for n in ("Common_Fault", "Silenced", "Reset", "Bus_OK")] +
               [LINE(z["id"]) for z in ZONES] +
               [SM(d["id"], f"Set/{n}") for d in DAMPERS for n in ("Stuck", "Slow", "LS_Lost", "LS_Both", "Power_Lost")] +
               [f"{F}/Stairs/{s}/Sim/Test/Door_Open" for s in STAIR_IDS] + [f"{CA}/FF/Enable"])
        self.b.set({p: dv(p) for p in pts})
        self.log(f"live reset: {len(pts)} fault and test inputs back to their deployed values")
        s = self.b.snap([f"{CA}/Drill/Drill_St", f"{DT}/Seq/Test_Run"])
        if s[f"{CA}/Drill/Drill_St"] != 0:
            self.command(f"{CA}/Drill/Stop")
        if s[f"{DT}/Seq/Test_Run"] != 0:
            self.command(f"{DT}/Set/Stop")
        self.b.run(20)
        self.pulse(f"{PL}/Panel/Reset", strict=False); self.b.run(15)
        if self.b.get(f"{CA}/Restart/Step") != 0:
            self.command(f"{CA}/Restart/Restart")
        bad = [d["id"] for d in DAMPERS if self.b.get(DM(d["id"], "State/State")) >= 4]
        for d in bad:
            p = DM(d, "Set/Fault_Reset"); self.b.set({p: 0 if self.b.get(p) >= 0.5 else 1})
        keys = [f"{CA}/Zones/Any_Row", f"{CA}/Restart/Step", f"{PL}/AH1/Fb", f"{PL}/AH2/Fb"] + \
               [DM(d["id"], "State/State") for d in DAMPERS]
        el, _ = self.b.until(lambda v: v[keys[0]] == 0 and v[keys[1]] == 0 and v[keys[2]] == 1 and v[keys[3]] == 1
                             and all(v[k] == 2 for k in keys[4:]), timeout, keys, every=10)
        self.log(f"live reset: normal after {el:.0f} s" if el is not None else "live reset: NOT normal in time")

    def warm(self, s=40):
        """Normal operation reached: both AHUs running, all dampers open, nothing active."""
        if LIVE and not getattr(self, "_normal_done", False):
            self.normal()
        self.b.run(s)
        st = self.b.snap([f"{PL}/AH1/Fb", f"{PL}/AH2/Fb"] + [DM(d["id"], "State/State") for d in DAMPERS])
        self.check(all(v == 1 for k, v in st.items() if k.endswith("/Fb")) and
                   all(v == 2 for k, v in st.items() if k.endswith("/State")), "stage: normal operation (AHUs run, "
                   "16 dampers OPEN)")
        self.log(f"duct pressure AH1 {self.b.get(f'{PL}/AH1/P_Duct'):.0f} Pa, AH2 {self.b.get(f'{PL}/AH2/P_Duct'):.0f} Pa")

    def pulse(self, path, strict=True):
        """A contact input (the fire panel's reset): 1, 2 s, 0. strict=False (the live reset to normal): a read-back
        that comes too late is only logged, the caller judges the reset by its effect (rows cleared, all normal)."""
        for v in (1, 0):
            if strict:
                self.set({path: v})
            else:
                bad = self.b.set_confirm({path: v})
                self.log(f"set {{'{path}': {v}}}" + (f"  read back late {bad} (judged by the effect)" if bad else ""))
            if v:
                self.b.run(2)

    def command(self, path):
        """An operator command (Restart, Fault_Reset, Start_*, Stop, drill Start / Stop): ONE write that changes
        the value (0 -> 1 or 1 -> 0); the program acts on any change, so an HMI toggle button gives one command
        per click and nothing has to be written back to 0 (a program cannot reset its own parameter)."""
        self.set({path: 0 if self.b.get(path) >= 0.5 else 1})

    def row_state(self, zone):
        """Per effect: expected command, command, confirmed, failed."""
        row = rows_of_matrix()[zone]
        out = []
        s = self.b.snap([E(e["id"], k) for e in EFFS for k in ("Cmd", "Confirmed", "Failed")])   # one read
        for e in EFFS:
            out.append((e["id"], row[e["id"]], expect(e, row[e["id"]]), s[E(e["id"], "Cmd")],
                        s[E(e["id"], "Confirmed")], s[E(e["id"], "Failed")]))
        return out

    def phys(self):
        return self.b.snap(PHYS)


def fmtv(v):
    return str(int(v)) if float(v) == int(v) else f"{v:.2f}"


def first_time(events, path, pred, after=0.0):
    return next((t for t, p, a, b in events if p == path and t >= after and pred(b)), None)


# ======================================== stage 1: one damper ====================================================
DD = "S1A"
SD = lambda n: f"{F}/Stim/Stim/{n}"


def d_stage(t, closed=False):
    """Known start for the damper tests: open (normal), every fault off; or closed by the matrix input."""
    t.set({SD("Ovr"): 0, SD("Mx"): 1 if closed else 0, SD("Dr"): 0, SD("Test_Run"): 0, SD("Test_Abort"): 0,
           SM(DD, "Set/Stuck"): 0, SM(DD, "Set/Slow"): 1, SM(DD, "Set/LS_Lost"): 0, SM(DD, "Set/LS_Both"): 0,
           SM(DD, "Set/Power_Lost"): 0})
    want = 0 if closed else 2
    p = DM(DD, "Set/Fault_Reset"); t.b.set({p: 0 if t.b.get(p) >= 0.5 else 1})          # one command
    el, _ = t.b.until(lambda s: s[DM(DD, "State/State")] == want, 120, [DM(DD, "State/State")])
    t.check(el is not None, f"stage: damper {STATE[want]}")


def cmd_change(t, values, cmd_to, max_s=5):
    """Write the stimulus; return the bench time at which the damper's own command changed to cmd_to."""
    ts = t.b.t; t.b.set(values)
    el, _ = t.b.until(lambda s: s[DM(DD, "Arb/Cmd_Out")] == cmd_to, max_s, [DM(DD, "Arb/Cmd_Out")])
    if el is None and LIVE:                      # the trace can show the change late: count from the write
        t.log("command change not in the trace yet: its time taken as the write time")
        el = ts
    t.log(f"set {values}; command {cmd_to} at {el}")
    return el


def D1():
    t = T("D1-no-wait" if NO_WAIT else "D1", "damper"); d_stage(t, closed=True)
    t0 = cmd_change(t, {SD("Mx"): 2}, 1)
    el, _ = t.b.until(lambda s: s[DM(DD, "State/State")] == 2, 70, [DM(DD, "State/State")])
    t.window(None if el is None else el - t0, 43, 47, "D1 OPEN after the open command (45 +- 2 s)")
    if not LIVE and not NO_WAIT:
        t.b.run(2)                                                # a hold block shows a new sample one cycle later
    lo = t.b.get(DM(DD, "Travel/Last_Open_T"))
    t.check(43 <= lo <= 47, f"D1 last open time recorded: {lo:.1f} s")
    t.check(t.b.get(DM(DD, "Arb/Source")) == 3, "D1 source = fire matrix (3)")
    d_stage(t)
    return t.save()


def D2():
    t = T("D2", "damper"); d_stage(t)
    t.b.set({SM(DD, "Set/Power_Lost"): 1}); t0 = t.b.t
    el, _ = t.b.until(lambda s: s[SM(DD, "Model/Closed_LS")] == 1, 40, [SM(DD, "Model/Closed_LS")])
    if LIVE:   # the spring time is the model's; through the lagging trace only "it closed" is a fair live check
        t.check(el is not None, f"D2 closed by the spring after power loss (trace time "
                                f"{'never' if el is None else f'{el - t0:.0f} s'}, model 15 s)")
    else:
        t.window(None if el is None else el - t0, 13, 17, "D2 closed by the spring after power loss (15 +- 2 s)")
    t.b.run(0.5)
    s = t.b.snap([DM(DD, "State/State"), DM(DD, "State/Closed_By"), DM(DD, "Arb/Cmd_Out")])
    t.check(s[DM(DD, "State/State")] == 7, f"D2 state POWER_LOSS (got {STATE[s[DM(DD, 'State/State')]]})")
    t.check(s[DM(DD, "State/Closed_By")] == 2 and s[DM(DD, "Arb/Cmd_Out")] == 1,
            "D2 reported closed by power loss (2), not by command (the command is still open)")
    t.set({SM(DD, "Set/Power_Lost"): 0}); d_stage(t)
    return t.save()


def D3():
    t = T("D3", "damper"); d_stage(t)
    if LIVE:   # the trace shows the command late, a write 3 s after it can land after the damper closed:
        t.set({SM(DD, "Set/Stuck"): 1}); t0 = cmd_change(t, {SD("Mx"): 1}, 0)     # stuck from the start
    else:
        t0 = cmd_change(t, {SD("Mx"): 1}, 0)
        t.b.run(3); t.b.set({SM(DD, "Set/Stuck"): 1}); t.log("stuck at 3 s into the close")
    el, _ = t.b.until(lambda s: s[DM(DD, "State/State")] == 4, 40, [DM(DD, "State/State")])
    t.window(None if el is None else el - t0, 21.5, 23.5, "D3 TRAVEL_FAULT after the close command (22.5 +- 1 s)")
    t.set({SM(DD, "Set/Stuck"): 0}); d_stage(t)
    return t.save()


def D4():
    t = T("D4", "damper"); d_stage(t, closed=True)
    t.set({SM(DD, "Set/Slow"): 1.8})
    t0 = cmd_change(t, {SD("Mx"): 2}, 1)
    el, _ = t.b.until(lambda s: s[DM(DD, "State/State")] == 4, 80, [DM(DD, "State/State")])
    t.window(None if el is None else el - t0, 59, 61, "D4 TRAVEL_FAULT, opening slow x 1.8 (60 +- 1 s)")
    t.set({SM(DD, "Set/Slow"): 1}); d_stage(t)
    return t.save()


def D5():
    t = T("D5", "damper"); d_stage(t)
    t.b.set({SM(DD, "Set/LS_Lost"): 1}); t0 = t.b.t
    el, _ = t.b.until(lambda s: s[DM(DD, "State/State")] == 5, 20, [DM(DD, "State/State")])
    t.window(None if el is None else el - t0, 5.0, 6.0, "D5 MISMATCH after the open limit is lost (> 5 s)")
    t.set({SM(DD, "Set/LS_Lost"): 0}); t.b.run(1)
    t.check(t.b.get(DM(DD, "State/State")) == 2, "D5 back to OPEN when the limit returns")
    return t.save()


def D6():
    t = T("D6", "damper"); d_stage(t)
    t.b.set({SM(DD, "Set/LS_Both"): 1}); t0 = t.b.t
    el, _ = t.b.until(lambda s: s[DM(DD, "State/State")] == 6, 20, [DM(DD, "State/State")])
    t.window(None if el is None else el - t0, 2.0, 3.0, "D6 LS_FAULT with both limits made (> 2 s)")
    t.set({SM(DD, "Set/LS_Both"): 0}); d_stage(t)
    return t.save()


def D7():
    t = T("D7", "damper"); d_stage(t)
    t.set({SD("Mx"): 2})
    t.check(t.b.get(DM(DD, "Arb/Source")) == 3, "D7 matrix says open, source matrix")
    t0 = cmd_change(t, {SD("Ovr"): 1}, 0)
    t.check(t0 is not None and t.b.get(DM(DD, "Arb/Source")) == 4, "D7 override closed wins: command closed, "
            "source override (4)")
    el, _ = t.b.until(lambda s: s[DM(DD, "State/State")] == 0, 30, [DM(DD, "State/State")])
    t.check(el is not None, f"D7 damper CLOSED under the override ({el and el - t0:.1f} s)")
    t.b.set({SD("Ovr"): 0}); t1 = t.b.t
    el, _ = t.b.until(lambda s: s[DM(DD, "Arb/Cmd_Out")] == 1 and s[DM(DD, "Arb/Source")] == 3, 5,
                      [DM(DD, "Arb/Cmd_Out"), DM(DD, "Arb/Source")])
    t.window(None if el is None else el - t1, 0, 2, "D7 override released: matrix command (open) back")
    d_stage(t)
    return t.save()


# ======================================== the whole plant ========================================================
def run_row(t, zone, hold=120):
    """Alarm on `zone`; log; return (t0, table rows)."""
    t.b.set({LINE(zone): 1}); t0 = t.b.t
    t.log(f"alarm {zone}")
    t.b.run(hold)
    return t0


def judge_row(t, zone, label):
    tab, bad = [], []
    if LIVE:     # wait (up to 120 s) for the trace to carry the whole row, then judge it
        row = rows_of_matrix()[zone]
        keys = [E(e["id"], k) for e in EFFS for k in ("Cmd", "Confirmed", "Failed")]
        t.b.until(lambda s: all(s[E(e["id"], "Cmd")] == expect(e, row[e["id"]]) and s[E(e["id"], "Confirmed")] == 1
                                and s[E(e["id"], "Failed")] == 0 for e in EFFS), 120, keys, every=10)
    for eid, cell, exp, cmd, conf, failed in t.row_state(zone):
        ok = cmd == exp and conf == 1 and failed == 0
        tab.append([label, zone, eid, cell, exp, int(cmd), int(conf), "ok" if ok else "MISMATCH"])
        if not ok:
            bad.append(f"{eid} cell {cell}: cmd {cmd} (want {exp}) confirmed {conf} failed {failed}")
    t.check(not bad, f"{label}: all 29 effects as row {zone} of matrix.csv, confirmed" + (f"; {bad}" if bad else ""))
    return tab


def order_checks(t, zone, t0):
    """No supply damper leaves OPEN before its AHU is off or 20 s passed; no extract fan before its open damper."""
    ev = t.b.events
    row = rows_of_matrix()[zone]
    for e in EFFS:
        if e["type"] == "supply_damper" and row[e["id"]].startswith("C"):
            ahu = e["prereq"]["rundown"]
            t_off = first_time(ev, f"{PL}/{ahu}/Fb", lambda v: v == 0, t0)
            t_leave = first_time(ev, DM(e["id"], "State/State"), lambda v: v != 2, t0)
            ok = t_leave is not None and (t_leave >= min(t_off if t_off else 1e9, t0 + 20) - 0.05)
            t.check(ok, f"order {e['id']}: leaves OPEN at +{(t_leave or 0) - t0:.1f} s, {ahu} off at "
                        f"+{(t_off or 0) - t0:.1f} s (or 20 s)")
        if e["type"] == "extract_fan" and row[e["id"]].startswith("R"):
            t_run = first_time(ev, E(e["id"], "Cmd"), lambda v: v == 1, t0)
            opened = [x for x in e["prereq"]["path"] if row[x].startswith("O")]
            t_open = max([first_time(ev, DM(x, "State/State"), lambda v: v == 2, t0 - 1e6) or 0 for x in opened] + [0])
            proven = all(t.b.get(DM(x, "State/State")) == 2 for x in opened)
            t.check(t_run is not None and proven and t_run >= t_open,
                    f"order {e['id']}: runs at +{(t_run or 0) - t0:.1f} s, its open dampers {opened} proven open")


def T1():
    t = T("T1"); tab = []
    for z in ZONES:
        t.fresh()
        t.warm()
        t0 = run_row(t, z["id"])
        tab += judge_row(t, z["id"], "after 120 s")
        order_checks(t, z["id"], t0)
        t.set({LINE(z["id"]): 0}); t.b.run(10)
        tab += judge_row(t, z["id"], "input back to normal, latched")
        t.check(t.b.get(f"{CA}/Zones/K{ZI[z['id']]}") == 1, f"{z['id']}: row latched after the input is normal")
    return t.save(tab, ["when", "zone", "effect", "cell", "expected", "cmd", "confirmed", "verdict"])


def T2():
    t = T("T2"); t.warm()
    t.b.set({LINE("Z1A"): 1}); t.b.run(10); t.b.set({LINE("Z3A"): 1}); t.log("Z1A, 10 s later Z3A")
    t.b.run(120)
    k = [f"{CA}/Zones/First", DM("X1A", "State/State"), DM("X3A", "State/State"), f"{PL}/EFA/Fb"]
    s = t.wait_for(k, lambda s: s[k[0]] == ZI["Z1A"] and s[k[1]] == 2 and s[k[2]] == 0 and s[k[3]] == 1)
    t.check(s[f"{CA}/Zones/First"] == ZI["Z1A"], f"first zone Z1A (slot {s[f'{CA}/Zones/First']:.0f})")
    t.check(s[DM("X1A", "State/State")] == 2 and s[DM("X3A", "State/State")] == 0, "X1A OPEN, X3A CLOSED")
    t.check(s[f"{PL}/EFA/Fb"] == 1, "EFA runs")
    t.b.set({LINE("Z2B"): 1}); t.log("then Z2B"); t.b.run(120)
    k = [DM("X2B", "State/State"), f"{PL}/EFB/Fb", f"{CA}/Zones/First"] + [DM(x, "State/State") for x in ("X1B", "X3B", "X4B")]
    s = t.wait_for(k, lambda s: s[k[0]] == 2 and s[k[1]] == 1 and s[k[2]] == ZI["Z1A"] and all(s[x] == 0 for x in k[3:]))
    t.check(s[DM("X2B", "State/State")] == 2 and all(s[DM(x, "State/State")] == 0 for x in ("X1B", "X3B", "X4B")),
            "X2B OPEN, the other B extract dampers CLOSED")
    t.check(s[f"{PL}/EFB/Fb"] == 1, "EFB runs")
    t.check(s[f"{CA}/Zones/First"] == ZI["Z1A"], "first zone still Z1A")
    return t.save()


def T3():
    t = T("T3"); t.warm()
    before = t.phys()
    t.b.set({f"{PL}/Panel/Common_Fault": 1}); t0 = t.b.t
    el = t.delay(f"{PL}/Panel/Common_Fault", 1, f"{CA}/Alarms/Panel_Fault", lambda v: v >= 1, 5, t0)
    t.window(el, 0, 2, "T3 panel common fault alarm")
    t.b.run(60)
    after = t.phys()
    moved = [k for k in before if before[k] != after[k]]
    t.check(not moved, f"T3 no output moved ({len(before)} physical outputs compared)" + (f": {moved}" if moved else ""))
    t.check(t.b.get(f"{CA}/Zones/Any_Row") == 0, "T3 no row active")
    return t.save()


def T4():
    t = T("T4"); t.warm()
    t.b.set({LINE("Z2B"): 2}); t0 = t.b.t; t.log("open circuit on Z2B")
    el = t.delay(LINE("Z2B"), 2, f"{CA}/Alarms/Line_Z2B", lambda v: v >= 1, 5, t0)
    t.window(el, 0, 2, "T4 line fault Z2B alarm")
    t.b.run(120)
    row = rows_of_matrix()["Z2B"]; tab, bad = [], []
    for e in EFFS:
        cell = row[e["id"]]
        safe_cell = cell != "-" and e["letters"][cell.split("+")[0]] == 0
        exp = 0 if safe_cell else e["letters"].get(e["normal"], 0)
        s = t.b.snap([E(e["id"], "Cmd"), E(e["id"], "Confirmed")])
        ok = s[E(e["id"], "Cmd")] == exp and s[E(e["id"], "Confirmed")] == 1
        tab.append(["Z2B open circuit", e["id"], cell, "safe cell: acts" if safe_cell else "not acted",
                    exp, int(s[E(e["id"], "Cmd")]), "ok" if ok else "MISMATCH"])
        if not ok:
            bad.append(e["id"])
    t.check(not bad, "T4 only the safe cells of row Z2B act (AHU stop, dampers close, magnets release)" +
            (f"; wrong: {bad}" if bad else ""))
    s = t.b.snap([f"{PL}/{x}/Fb" for x in ("EFB", "PFA", "PFB", "L1", "L2", "ACR")] + [DM("X2B", "State/State")])
    t.check(all(v == 0 for k, v in s.items() if k.endswith("/Fb")), "T4 no EFB, PFA, PFB, lifts or access")
    return t.save(tab, ["case", "effect", "cell", "on a line fault", "expected", "cmd", "verdict"])


def T5():
    t = T("T5"); t.warm()
    t.set({SM("S3A", "Set/Stuck"): 1}); t.log("S3A stuck open")
    t0 = run_row(t, "Z3A", 0)
    t.b.run(120)
    ev = t.b.events
    t_cmd = first_time(ev, E("S3A", "Cmd"), lambda v: v == 0, t0)
    t_fail = first_time(ev, E("S3A", "Failed"), lambda v: v == 1, t0)
    t.window(None if (t_cmd is None or t_fail is None) else t_fail - t_cmd, 21.5, 23.5,
             "T5 S3A failed after its close command (22.5 +- 1 s)")
    t.check(t.b.get(E("S3A", "State")) == 4, "T5 S3A cell state failed (4)")
    t.check(any(p == DM("S3A", "State/State") and b == 4 for _, p, _a, b in ev), "T5 S3A TRAVEL_FAULT in the log")
    if LIVE:
        row = rows_of_matrix()["Z3A"]; others = [e for e in EFFS if e["id"] != "S3A"]
        t.b.until(lambda s: all(s[E(e["id"], "Cmd")] == expect(e, row[e["id"]]) and s[E(e["id"], "Confirmed")] == 1
                                and s[E(e["id"], "Failed")] == 0 for e in others), 120,
                  [E(e["id"], k) for e in others for k in ("Cmd", "Confirmed", "Failed")], every=10)
    rest = [r for r in t.row_state("Z3A") if r[0] != "S3A"]
    bad = [r[0] for r in rest if not (r[3] == r[2] and r[4] == 1 and r[5] == 0)]
    t.check(not bad, "T5 the rest of row Z3A confirmed" + (f"; not: {bad}" if bad else ""))
    t.set({SM("S3A", "Set/Stuck"): 0})
    return t.save()


def T6():
    t = T("T6"); t.warm()
    run_row(t, "Z1A")
    tod0 = t.b.get(f"{CA}/Zones/First_TOD")
    m = t.b.mark() if LIVE else 0
    t.pulse(f"{PL}/Panel/Reset")
    # Reset_Refused holds 10 s and the trace can drop a state that short: live it is logged when seen, and the
    # refusal is judged by its effect: the row stays latched and the first-zone time is unchanged (an accepted reset
    # with the line still in alarm would clear the row and latch it again with a new time).
    refused = t.b.seen(f"{CA}/Panel/Reset_Refused", 1, m) if LIVE else t.b.get(f"{CA}/Panel/Reset_Refused") == 1
    k1, tod1 = t.b.get(f"{CA}/Zones/K1"), t.b.get(f"{CA}/Zones/First_TOD")
    t.check((refused or LIVE) and k1 == 1 and tod1 == tod0,
            f"T6 reset with Z1A still in alarm refused, row stays (Reset_Refused seen {refused}, K1 {k1}, first-zone "
            f"time {tod0:.0f} -> {tod1:.0f})")
    t.set({LINE("Z1A"): 0}); t.b.run(3)
    m = t.b.mark() if LIVE else 0
    t.pulse(f"{PL}/Panel/Reset"); t.b.run(1)
    s = t.b.snap([f"{CA}/Zones/Any_Row", f"{CA}/Restart/Step"])
    if LIVE:     # step 1 is held until Restart; live it is looked for in the trace since the pulse
        s[f"{CA}/Restart/Step"] = 1.0 if t.b.seen(f"{CA}/Restart/Step", 1, m) else s[f"{CA}/Restart/Step"]
    t.check(s[f"{CA}/Zones/Any_Row"] == 0 and s[f"{CA}/Restart/Step"] == 1,
            f"T6 reset with Z1A normal: rows cleared, awaiting Restart (step 1) (rows {s[f'{CA}/Zones/Any_Row']}, "
            f"step {s[f'{CA}/Restart/Step']})")
    before = t.phys(); t.b.run(90); after = t.phys()
    moved = [k for k in before if before[k] != after[k]]
    t.check(not moved, "T6 nothing moves for 90 s before Restart is confirmed" + (f": {moved}" if moved else ""))
    SK = f"{CA}/Restart/Step"
    fans = [f"{PL}/{x}/Fb" for x in ("EFA", "PFA", "PFB")]
    last_k = [f"{PL}/{x}/Fb" for x in ("L1", "L2", "ACR")]
    keys = [SK, f"{PL}/AH1/Fb"] + fans + last_k + [DM(d["id"], "State/State") for d in DAMPERS]
    if LIVE:     # one write, no read-back wait (the whole sequence takes ~75 s, a read-back up to 130 s)
        m = t.b.mark(); p = f"{CA}/Restart/Restart"
        t.b.set({p: 0 if t.b.get(p) >= 0.5 else 1})
    else:
        t.command(f"{CA}/Restart/Restart")
    t_r = t.b.t
    el, rows = t.b.until(lambda s: s[SK] == 0 and s[f"{PL}/AH1/Fb"] == 1, 600, keys, every=0.5 if not LIVE else 2)
    if LIVE:     # the trace's lag: the last steps arrive after the poll saw 0
        rows += t.b.run(70, keys, every=5)
    steps, last = [], None
    for tt, s in rows:
        if s[SK] != last:
            steps.append((tt, s[SK])); last = s[SK]
    t.log("steps (polls): " + ", ".join(f"{v:.0f}@{tt - t_r:.0f}s" for tt, v in steps))
    seq = [v for _, v in steps]
    if LIVE:     # the order from the trace's own lines; a step of a few seconds (2, 5, 6) can fall out of the trace
        seq = t.b.history(SK, m)
        seq = seq[seq.index(1.0):] if 1.0 in seq else seq
        body = [v for v in seq if v != 0]
        ok = (bool(seq) and seq[-1] == 0 and 4 in body and all(1 <= v <= 6 for v in body)
              and all(a < b for a, b in zip(body, body[1:])))
        t.check(ok, f"T6 steps in order: {seq} (rising, ends 0; not seen in the trace: "
                    f"{[v for v in (1, 2, 3, 4, 5, 6) if v not in body]})")
    else:
        t.check(seq == [1, 2, 3, 4, 5, 6, 0] or seq == [2, 3, 4, 5, 6, 0], f"T6 steps in order: {seq}")
    # AHU02's step may start only 60 s after AHU01's: step 4 is held at least that long (live from polls, -20 s)
    t4 = next((tt for tt, v in steps if v == 4), None)
    t5 = next((tt for tt, v in steps if t4 is not None and tt > t4 and v != 4), None)
    gap_min = 60 - (20 if LIVE else 0)
    t.check(t4 is not None and t5 is not None and t5 - t4 >= gap_min,
            f"T6 AHU02 step {(t5 or 0) - (t4 or 0):.0f} s after AHU01's (step 4 held; >= {gap_min} s)")
    # the physical order, from states that last (the trace keeps them): fans stopped, then every damper OPEN, then
    # AHU01 running, then lifts and access back to normal
    def first(pred):
        return next((tt for tt, s in rows if pred(s)), None)
    t_f = first(lambda s: all(s[k] == 0 for k in fans))
    t_o = first(lambda s: all(s[DM(d["id"], "State/State")] == 2 for d in DAMPERS))
    t_a = first(lambda s: s[f"{PL}/AH1/Fb"] == 1)
    t_l = first(lambda s: all(s[k] == 0 for k in last_k))
    tl = [x if x is None else round(x - t_r) for x in (t_f, t_o, t_a, t_l)]
    t.check(None not in (t_f, t_o, t_a, t_l) and t_f <= t_o <= t_a <= t_l,
            f"T6 order: fans stopped {tl[0]} s, every damper proven OPEN {tl[1]} s, AHU01 runs {tl[2]} s, lifts and "
            f"access normal {tl[3]} s after Restart")
    t.b.run(30)
    s = t.b.snap([f"{PL}/AH1/Fb", f"{PL}/AH2/Fb", f"{PL}/EFA/Fb", f"{PL}/L1/Fb", f"{PL}/ACR/Fb"])
    t.check(s[f"{PL}/AH1/Fb"] == 1 and s[f"{PL}/AH2/Fb"] == 1 and s[f"{PL}/EFA/Fb"] == 0 and s[f"{PL}/L1/Fb"] == 0
            and s[f"{PL}/ACR/Fb"] == 0, "T6 normal operation after the restart")
    return t.save(steps and [[f"{tt - t_r:.1f}", int(v)] for tt, v in steps], ["s after Restart", "step"])


def damper_test(t, start, max_s=3000, slow=None):
    """Run a damper test to its end; returns rows of the report and checks never > 1 away, pressure."""
    away_max, p_max, report, seen = 0, 0.0, [], {}
    keys = [f"{DT}/Seq/Test_Run", f"{DT}/Seq/Test_Idx", f"{PL}/AH1/P_Duct", f"{PL}/AH2/P_Duct"] + \
           [SM(d["id"], "Model/Open_LS") for d in DAMPERS] + [DM(d["id"], "Test/Verdict") for d in DAMPERS] + \
           [DM(d["id"], "Test/Phase") for d in DAMPERS]
    m = t.b.mark() if LIVE else 0
    t.command(start)
    t0 = t.b.t
    began = []                 # the end is Test_Run 0 AFTER it was seen 1 (live the first reads still show 0)
    def stop(s):
        if s[f"{DT}/Seq/Test_Run"] == 1:
            began.append(1)
        return bool(began) and s[f"{DT}/Seq/Test_Run"] == 0 and t.b.t - t0 > 5
    rows = t.b.run(max_s, keys, stop=stop, every=0.5)
    for tt, s in rows:
        away_max = max(away_max, sum(1 for d in DAMPERS if s[SM(d["id"], "Model/Open_LS")] == 0))
        p_max = max(p_max, s[f"{PL}/AH1/P_Duct"], s[f"{PL}/AH2/P_Duct"])
        for d in DAMPERS:
            if s[DM(d["id"], "Test/Phase")] >= 4 and d["id"] not in seen:
                seen[d["id"]] = tt
    if LIVE:     # a damper's phases can fall between polls; the sequencer's index (about 100 s per damper) is kept in
        # the trace: a damper whose index ran in this test has this test's verdict and times in its kept values
        ran = {int(v) for v in t.b.history(f"{DT}/Seq/Test_Idx", m)}
        late = [d["id"] for d in DAMPERS if d["index"] in ran and d["id"] not in seen]
        for i in late:
            seen[i] = None                     # no poll time: the report shows '-'
        if late:
            t.log(f"tested by the sequencer index, phases not caught by the polls: {late}")
    for d in sorted(DAMPERS, key=lambda d: d["index"] if LIVE else seen.get(d["id"], 1e9)):
        if d["id"] not in seen:
            continue
        v = t.b.get(DM(d["id"], "Test/Verdict"))
        c = d["commissioning"]
        report.append(["-" if seen[d["id"]] is None else f"{seen[d['id']]:.1f}", d["id"], f"{t.b.get(DM(d['id'], 'Test/Test_Close_T')):.1f}",
                       f"{t.b.get(DM(d['id'], 'Test/Test_Open_T')):.1f}", f"{c['t_close']:.0f}/{c['t_open']:.0f}",
                       {1: "PASS", 2: "FAIL", 3: "ABORTED"}.get(int(v), "-")])
    return report, away_max, p_max, t.b.t - t0


def T7():
    t = T("T7"); t.warm()
    t.set({SM("S2B", "Set/Slow"): 1.8}); t.log("S2B slow x 1.8")
    report, away, pmax, dur = damper_test(t, f"{DT}/Set/Start_All")
    t.log(f"test took {dur:.0f} s")
    t.check(len(report) == 16, f"T7 16 report lines (got {len(report)})")
    passed = [r[1] for r in report if r[5] == "PASS"]; failed = [r[1] for r in report if r[5] == "FAIL"]
    t.check(len(passed) == 15 and failed == ["S2B"], f"T7 15 PASS, S2B FAIL (PASS {len(passed)}, FAIL {failed})")
    t.check(t.b.get(DM("S2B", "Test/Test_Failed")) == 1, "T7 S2B maintenance alarm (Alarms/Test_Fail, priority 3)")
    t.check(away <= 1, f"T7 never more than one damper away from normal (max {away})")
    t.check(pmax <= 450, f"T7 duct pressure <= 450 Pa throughout (max {pmax:.0f} Pa)")
    t.b.run(3)
    t.check(t.b.get(f"{PL}/AH1/Speed") == 70, "T7 AHUs back at 70 % after the test")
    head = ["time", "damper", "close s", "open s", "commissioning s (close/open)", "verdict"]
    with open(os.path.join(OUT, "damper_test_report.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(head); w.writerows(report)
    t.set({SM("S2B", "Set/Slow"): 1})
    return t.save(report, head)


def T7S():
    """Schedule: weekly Sunday 02:00 starts the full test; an active alarm makes it skip (logged)."""
    t = T("T7S"); t.warm()
    t.b.clock(2 * 3600 - 5, wday=EFF["site"]["test"]["wday"], date=12)
    t.b.run(10)
    t.check(t.b.get(f"{DT}/Seq/Test_Run") == 1, "T7S weekly test started at 02:00 on the test weekday")
    t.command(f"{DT}/Set/Stop"); t.b.run(60)
    t.set({LINE("Z4A"): 2}); t.b.run(3)
    t.b.clock(2 * 3600 - 5, wday=EFF["site"]["test"]["wday"], date=19)
    n0 = t.b.get(f"{DT}/Seq/Skipped_N"); t.b.run(10)
    t.check(t.b.get(f"{DT}/Seq/Test_Run") == 0 and t.b.get(f"{DT}/Seq/Skipped_N") == n0 + 1,
            "T7S with a line fault active the scheduled test is skipped and counted")
    return t.save()


def T8():
    t = T("T8"); t.warm()
    before = t.phys()
    t.set({f"{CA}/Drill/Zone": ZI["Z4B"], f"{CA}/Drill/Mode": 1}); t.command(f"{CA}/Drill/Start")
    t.b.run(120)
    row = rows_of_matrix()["Z4B"]; tab, bad = [], []
    wants = {e["id"]: 0 if row[e["id"]] == "-" else (1 if e["letters"][row[e["id"]].split("+")[0]] == 0 else 2)
             for e in EFFS}
    if LIVE:     # read all at once, waiting for the trace to carry them (one read is no proof of a value)
        keys = [E(i, s) for i in wants for s in ("Shown", "Drill_Shown")]
        _, rws = t.b.until(lambda s: all(s[E(i, "Shown")] == w and s[E(i, "Drill_Shown")] == 1
                                         for i, w in wants.items()), 120, keys, every=10)
        last = rws[-1][1]                      # judge this one read: single reads take ~10 s each, the drill
        t.b.get = lambda k, _l=last, _g=t.b.get: _l[k] if k in _l else _g(k)   # has a time limit
    for e in EFFS:
        cell = row[e["id"]]
        want = wants[e["id"]]
        got = t.b.get(E(e["id"], "Shown"))
        tab.append([e["id"], cell, want, int(got), int(t.b.get(E(e["id"], "Drill_Shown")))])
        if got != want or t.b.get(E(e["id"], "Drill_Shown")) != 1:
            bad.append(e["id"])
    t.check(not bad, "T8 every effect shows row Z4B, marked DRILL" + (f"; wrong {bad}" if bad else ""))
    if LIVE:
        del t.b.get                            # back to reading the trace
    after = t.phys()
    moved = [k for k in before if before[k] != after[k]]
    t.check(not moved, f"T8 physical outputs before and after identical ({len(before)})" + (f": {moved}" if moved else ""))
    t.command(f"{CA}/Drill/Stop"); t.b.run(2)
    t.check(t.b.get(f"{CA}/Drill/Drill_St") == 0 and t.b.get(f"{CA}/Restart/Step") == 0,
            "T8 drill ended on demand; simulated drill needs no restart")
    return t.save(tab, ["effect", "cell", "shown expected (1 safe, 2 energise)", "shown", "drill"])


def sums():
    return {f: hashlib.sha256(open(os.path.join(HERE, f), "rb").read()).hexdigest()[:16]
            for f in sorted(os.listdir(HERE)) if f.endswith(".aut")}


def regenerate():
    for g in ("make_damper.py", "make_engine.py", "make_plant.py", "make_stair.py", "make_binds.py"):
        subprocess.run([sys.executable, os.path.join(HERE, g)], check=True, capture_output=True, cwd=HERE)


def T9():
    t = T("T9")
    path = os.path.join(HERE, "matrix.csv")
    keep = open(path).read()
    regenerate(); s0 = sums(); i0 = open(os.path.join(HERE, "instances.json")).read()
    try:
        rows = list(csv.reader(open(path)))
        c = rows[0].index("AH2"); r = next(i for i, x in enumerate(rows) if x and x[0] == "Z3A")
        t.check(rows[r][c] == "-", "T9 Z3A / AH2 is '-' before the edit")
        rows[r][c] = "S"
        with open(path, "w", newline="") as f:
            csv.writer(f, lineterminator="\n").writerows(rows)
        regenerate(); s1 = sums(); i1 = open(os.path.join(HERE, "instances.json")).read()
        t.check(s0 == s1, f"T9 logic sources unchanged after the edit ({len(s0)} .aut files, sha256 equal)")
        t.check(i0 != i1, "T9 only the instance values changed (instances.json)")
        # the edited matrix is run on the offline bench, also with --live: a live check would need the new
        # instance values deployed (deploy.sh 8-9) and the matrix put back afterwards
        t._normal_done = True
        t.b = Offline("plant"); t.b.log_events(WATCH); t.warm()
        run_row(t, "Z3A")
        s = t.b.snap([E("AH2", "Cmd"), f"{PL}/AH2/Fb", f"{PL}/AH1/Fb"])
        t.check(s[E("AH2", "Cmd")] == 0 and s[f"{PL}/AH2/Fb"] == 0 and s[f"{PL}/AH1/Fb"] == 0,
                "T9 Z3A now also stops AHU02" + (" (offline bench)" if LIVE else ""))
    finally:
        open(path, "w").write(keep)
        regenerate()
    t.check(sums() == s0 and open(os.path.join(HERE, "instances.json")).read() == i0, "T9 matrix restored, "
            "regenerated, files as before")
    return t.save([[f, h] for f, h in s0.items()], ["file", "sha256 (16)"])


def T10():
    t = T("T10"); t.warm()
    run_row(t, "Z1A")
    k = [DM("X1A", "State/State"), f"{PL}/EFA/Fb"]
    s = t.wait_for(k, lambda s: s[k[0]] == 2 and s[k[1]] == 1)
    t.check(s[k[0]] == 2 and s[k[1]] == 1, "T10 Z1A: X1A open, EFA runs")
    t.set({f"{CA}/FF/Enable": 1, f"{CA}/FF/Extract_On_{ZI['Z2A']}": 1}); t.log("firefighter: extract on Z2A")
    rows = t.b.run(90, [f"{PL}/EFA/Fb"], every=0.5)
    s = t.b.snap([DM("X1A", "State/State"), DM("X2A", "State/State"), DM("X2A", "Arb/Source"), f"{PL}/EFA/Fb"])
    t.check(s[DM("X2A", "State/State")] == 2 and s[DM("X1A", "State/State")] == 0,
            "T10 X2A opens, X1A closes")
    t.check(s[DM("X2A", "Arb/Source")] == 4, "T10 source override on X2A")
    t.check(all(r[f"{PL}/EFA/Fb"] == 1 for _, r in rows), "T10 EFA runs on throughout")
    t.set({f"{CA}/FF/Extract_On_{ZI['Z2A']}": 0, f"{CA}/FF/Enable": 0}); t.log("auto")
    t.b.run(90)
    k = [DM("X1A", "State/State"), DM("X2A", "State/State"), f"{PL}/EFA/Fb", DM("X1A", "Arb/Source")]
    s = t.wait_for(k, lambda s: s[k[0]] == 2 and s[k[1]] == 0 and s[k[2]] == 1 and s[k[3]] == 3)
    t.check(s[DM("X1A", "State/State")] == 2 and s[DM("X2A", "State/State")] == 0 and s[f"{PL}/EFA/Fb"] == 1
            and s[DM("X1A", "Arb/Source")] == 3, "T10 auto: the matrix state returns (X1A open, X2A closed, EFA)")
    return t.save()


def T11():
    t = T("T11"); t.warm()
    t.command(f"{DT}/Set/Start_All")
    el, _ = t.b.until(lambda s: s[DM("S1A", "Test/Phase")] == 1, 30, [DM("S1A", "Test/Phase")])
    t.b.run(5)
    m = t.b.mark() if LIVE else 0
    t.b.set({LINE("Z1B"): 1}); ta = t.b.t; t.log("alarm Z1B during the test of S1A")
    t0, _ = t.b.until(lambda s: s[f"{CA}/Zones/Any_Row"] == 1, 5, [f"{CA}/Zones/Any_Row"])
    t.log(f"row Z1B active (the cause time) at +{t0 - ta:.1f} s" if t0 is not None else "row Z1B NOT active")
    t0 = ta if t0 is None else t0
    if LIVE:     # verdict and stop from the trace's own lines since the alarm write: the order is what counts
        t.b.run(90)
        t.check(t.b.seen(DM("S1A", "Test/Verdict"), 3, m), "T11 test of S1A aborted (verdict ABORTED, reopened)")
        t.check(t.b.seen(f"{DT}/Seq/Test_Run", 0, m) and not t.b.seen(DM("S2A", "Test/Phase"), 1, m),
                "T11 sequencer stopped, no further damper (S2A never started closing)")
    else:
        el, _ = t.b.until(lambda s: s[DM("S1A", "Test/Verdict")] == 3, 10, [DM("S1A", "Test/Verdict")])
        t.window(None if el is None else el - t0, 0, 2, "T11 test of S1A aborted (verdict ABORTED, reopened)")
        el, _ = t.b.until(lambda s: s[f"{DT}/Seq/Test_Run"] == 0, 10, [f"{DT}/Seq/Test_Run"])
        t.window(None if el is None else t.b.t - t0, 0, 4, "T11 sequencer stopped, no further damper (2 s hold so the damper sees the abort)")
    t.b.run(120)
    tab = judge_row(t, "Z1B", "row after the abort")
    return t.save(tab, ["when", "zone", "effect", "cell", "expected", "cmd", "confirmed", "verdict"])


# ======================================== stretch: stair pressurisation =========================================
STAIRS = json.load(open(os.path.join(HERE, "stairs.json")))
STR = lambda i, s: f"{F}/Stairs/{i}/Stair/{s}"
STM = lambda i, s: f"{F}/Stairs/{i}/Sim/{s}"


def ST1():
    """Z1A: both stair fans run (PFA at once, PFB 5 s later); each stair settles at 45 +- 3 Pa within 60 s of its
    fan's run feedback and never goes above 60 Pa."""
    t = T("ST1"); t.warm()
    keys = [STR(st["id"], "Inputs/DP") for st in STAIRS["stairs"]] + [STR(st["id"], "Ctrl/Speed") for st in STAIRS["stairs"]]
    if LIVE:
        return st1_live(t, keys)
    t.b.set({LINE("Z1A"): 1}); t0 = t.b.t
    rows = t.b.run(150, keys, every=0.5)
    tab = []
    for st in STAIRS["stairs"]:
        k = STR(st["id"], "Inputs/DP")
        pmax = max(r[k] for _, r in rows)
        out = [tt for tt, r in rows if abs(r[k] - 45) > 3]
        settle = (max(out) - t0) if out else 0.0
        fb = first_time(t.b.events, f"{PL}/{st['fan']}/Fb", lambda v: v == 1, t0)
        if fb is None and LIVE:    # the feedback edge fell out of the polls: the model builds pressure only while the
            fb = next((tt for tt, r in rows if r[k] > 1), None)    # fan's run feedback is on, so its first pressure
            t.log(f"stair {st['id']}: fan feedback edge not polled; counted from the first pressure above 1 Pa")
        t.check(rows[-1][1][k] >= 42 and rows[-1][1][k] <= 48, f"stair {st['id']}: {rows[-1][1][k]:.1f} Pa after 150 s "
                f"(45 +- 3), speed {rows[-1][1][STR(st['id'], 'Ctrl/Speed')]:.0f} %")
        t.window(None if fb is None else settle - (fb - t0), 0, 60, f"stair {st['id']}: settled (within 45 +- 3 Pa "
                 f"for good) after its fan's run feedback")
        t.check(pmax <= 60, f"stair {st['id']}: highest {pmax:.1f} Pa (<= 60)")
        tab += [[f"{tt - t0:.1f}", st["id"], f"{r[k]:.1f}", f"{r[STR(st['id'], 'Ctrl/Speed')]:.1f}"] for tt, r in rows[::4]]
    return t.save(tab, ["t_s", "stair", "dp_pa", "speed_pct"])


def st1_live(t, keys):
    """ST1 live. A poll of the trace takes tens of seconds, so a settle time from the polled rows is meaningless
    (first run: 2 rows in 150 s, -87 s). Instead: the time to 45 +- 3 Pa counts from the poll that first shows the
    fan's run feedback (T.delay, as T3 / T4), the highest pressure is the highest value the trace ever carried for
    the point (events and snapshots, T.b.history), and the pressure is still in the band at the end."""
    m = t.b.mark()
    t.b.set({LINE("Z1A"): 1}); t0 = t.b.t
    tab = []
    for st in STAIRS["stairs"]:
        k = STR(st["id"], "Inputs/DP")
        d = t.delay(f"{PL}/{st['fan']}/Fb", 1, k, lambda v: abs(v - 45) <= 3, 60, t0)
        t.window(d, 0, 60, f"stair {st['id']}: within 45 +- 3 Pa after its fan's run feedback")
    rest = 150 - (t.b.t - t0)
    rows = t.b.run(max(rest, 0), keys, every=5.0) or [(t.b.t, t.b.snap(keys))]
    for st in STAIRS["stairs"]:
        k, ks = STR(st["id"], "Inputs/DP"), STR(st["id"], "Ctrl/Speed")
        last = rows[-1][1]
        t.check(42 <= last[k] <= 48, f"stair {st['id']}: {last[k]:.1f} Pa at the end (+{rows[-1][0] - t0:.0f} s; "
                f"45 +- 3), speed {last[ks]:.0f} %")
        h = t.b.history(k, m)
        t.check(bool(h) and max(h) <= 60, f"stair {st['id']}: highest {max(h) if h else float('nan'):.1f} Pa in the "
                f"trace (<= 60; {len(h)} distinct values)")
        tab += [[f"{tt - t0:.1f}", st["id"], f"{r[k]:.1f}", f"{r[ks]:.1f}"] for tt, r in rows]
    return t.save(tab, ["t_s", "stair", "dp_pa", "speed_pct"])


def ST2():
    """Stair A held at 45 Pa; its door opens: the speed steps +40 % within 2 s (ahead of the PI); 30 s later the
    door closes: back to 45 +- 3 Pa within 60 s, never above 60 Pa (the PI was held, no wind-up)."""
    t = T("ST2"); t.warm()
    a = STAIRS["stairs"][0]["id"]
    t.b.set({LINE("Z1A"): 1}); t.b.run(120)
    sp0 = t.b.get(STR(a, "Ctrl/Speed")); p0 = t.b.get(STR(a, "Inputs/DP"))
    t.log(f"before: {p0:.1f} Pa, speed {sp0:.1f} %")
    t.b.set({STM(a, "Test/Door_Open"): 1}); t1 = t.b.t
    want = min(100.0, sp0 + 40) - 0.5
    el, _ = t.b.until(lambda s: s[STR(a, "Ctrl/Speed")] >= want, 5, [STR(a, "Ctrl/Speed")])
    t.window(None if el is None else el - t1, 0, 2, f"door open: speed up by 40 % (to >= {want + 0.5:.0f} %)")
    rows = t.b.run(30, [STR(a, "Inputs/DP"), STR(a, "Ctrl/Speed"), STR(a, "Ctrl/PI")], every=0.5)
    pi = [r[STR(a, "Ctrl/PI")] for _, r in rows]
    t.check(max(pi) - min(pi) < 0.5, f"PI held while the door is open ({min(pi):.1f} .. {max(pi):.1f} %)")
    t.log(f"door open: {rows[-1][1][STR(a, 'Inputs/DP')]:.1f} Pa, speed {rows[-1][1][STR(a, 'Ctrl/Speed')]:.0f} %")
    t.b.set({STM(a, "Test/Door_Open"): 0}); t2 = t.b.t
    rows2 = t.b.run(90, [STR(a, "Inputs/DP"), STR(a, "Ctrl/Speed")], every=0.5)
    k = STR(a, "Inputs/DP")
    pmax = max(r[k] for _, r in rows2)
    out = [tt for tt, r in rows2 if abs(r[k] - 45) > 3]
    t.window((max(out) - t2) if out else 0.0, 0, 60, "door closed: back within 45 +- 3 Pa for good")
    t.check(pmax <= 60, f"door closed: highest {pmax:.1f} Pa (<= 60, door force)")
    tab = [[f"{tt - t1:.1f}", f"{r[k]:.1f}", f"{r[STR(a, 'Ctrl/Speed')]:.1f}"] for tt, r in rows + rows2]
    return t.save(tab, ["t_s_from_door_open", "dp_pa", "speed_pct"])


TESTS = {"D1": D1, "D2": D2, "D3": D3, "D4": D4, "D5": D5, "D6": D6, "D7": D7,
         "T1": T1, "T2": T2, "T3": T3, "T4": T4, "T5": T5, "T6": T6, "T7": T7, "T7S": T7S, "T8": T8, "T9": T9,
         "T10": T10, "T11": T11, "ST1": ST1, "ST2": ST2}

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")] or ["all"]
    names = []
    for a in args:
        names += ([n for n in TESTS if n.startswith("D")] if a in ("d", "all") else []) + \
                 ([n for n in TESTS if n.startswith("T")] if a in ("t", "all") else []) + \
                 ([n for n in TESTS if n.startswith("ST")] if a in ("s", "all") else []) + \
                 ([a.upper()] if a.upper() in TESTS else [])
    if NO_WAIT:                        # shows that D1 bites; no result of the set, so no line in the summary
        if LIVE or names != ["D1"]:
            sys.exit("--no-wait is for D1 offline")
        sys.exit(not D1())
    res, record = {}, "--record-trace" in sys.argv
    sets = {}
    for n in names:
        if record:
            import benchlib; benchlib.TOUCHED.clear()
        try:
            res[n] = TESTS[n]()
        except Exception as ex:                                  # a crash is a failure with its reason
            import traceback; traceback.print_exc()
            res[n] = False
            open(os.path.join(OUT, f"{n}.txt"), "a").write(f"CRASH {ex!r}\n{n}: FAILED\n")
        if record:
            sets[n] = sorted(benchlib.TOUCHED)
    if record:                         # what each test reads and writes: the live trace groups (make_iot.py TRACE=)
        tp = os.path.join(HERE, "trace_sets.json")
        old = json.load(open(tp)) if os.path.exists(tp) else {}
        old.update(sets)
        json.dump(old, open(tp, "w"), indent=0)
        print(f"trace_sets.json: {', '.join(f'{k} {len(v)}' for k, v in sets.items())} points")
    prev = {}
    sp = os.path.join(OUT, "summary.txt")
    if os.path.exists(sp):
        for line in open(sp):
            if ":" in line and line.split(":")[0] in TESTS:
                prev[line.split(":")[0]] = line.strip()
    for n, ok in res.items():
        prev[n] = f"{n}: {'PASSED' if ok else 'FAILED'} ({time.strftime('%Y-%m-%d %H:%M')}, "\
                  f"{'live' if LIVE else 'offline, autsim.py'})"
    open(sp, "w").write("\n".join(prev[n] for n in TESTS if n in prev) + "\n")
    print("\n".join(prev[n] for n in TESTS if n in prev))
    print(f"{sum(res.values())} of {len(res)} PASSED")
