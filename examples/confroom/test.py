#!/usr/bin/env python3
"""test.py [--room CR103] [--live-sim] [test ...] - scripted tests of the conference room floor on the EBO server.

Each test sets its own starting state (base()), drives the room model through the MQTT harness, judges real
pass / fail conditions from the trace and restores what it changed, checking the restore. Results go to
results/<test>.txt. Tests: see TESTS below; no name runs the single-room set, `floor` the floor set.
A run with a hole in its trace ends NOT JUDGED. --live-sim: the same code on a made-up server (benchlib.BenchSim, no EBO), results to results/live-sim;
STALL=<s>/<every s>: silence, then everything at once; LOSE=<from s>/<s>: rounds that never come.
"""
import json, os, sys, time
from benchlib import Bench, BenchSim, HERE, ROUND_S, SRV as SRVP

SIM = "--live-sim" in sys.argv
OUT = os.path.join(HERE, "results", *(["live-sim"] if SIM else []))
os.makedirs(OUT, exist_ok=True)
args = [a for i, a in enumerate(sys.argv[1:], 1) if not a.startswith("--") and sys.argv[i - 1] != "--room"]
ROOM = sys.argv[sys.argv.index("--room") + 1] if "--room" in sys.argv else "CR103"
CFG = json.load(open(os.path.join(HERE, "rooms.json")))
RM = {r["name"]: r for r in CFG["rooms"]}


class Fail(Exception):
    pass


class T:
    """One test run: log lines, checks, a result file."""

    def __init__(self, name):
        self.name, self.lines, self.ok, self.t0 = name, [], True, time.time()
        self.b = BenchSim(log=self.log, room=ROOM if name in TESTS else "floor") if SIM else Bench(log=self.log)
        self.j0, self.j1 = self.b.stamp(), None            # the time this test judges: base() and restore() narrow it

    def log(self, s):
        line = f"{time.time() - self.t0:7.0f}s  {s}"
        print(line, flush=True); self.lines.append(line)

    def check(self, cond, what):
        self.log(("PASS  " if cond else "FAIL  ") + what)
        self.ok &= bool(cond)
        return cond

    def need(self, cond, what):
        if not self.check(cond, what):
            raise Fail(what)

    def wait(self, cond, timeout, what):
        ok, s = self.b.wait(cond, timeout)
        self.check(ok, f"{what} (within {timeout} s)")
        return ok, s

    def took(self, ev, lo, hi, what):
        """From the event `ev` (before, seen) to the last round looked at, lo .. hi s. The event came after the round `before` and is in the round
        `seen`: it fails when no moment between the two fits."""
        a, b = self.b.at - ev[1], self.b.at - ev[0]
        self.check(b >= lo and (hi is None or a <= hi), f"{what}: after {a:.0f} to {b:.0f} s (allowed {lo} .. {hi if hi is not None else 'any'})")

    def save(self):
        whole, line = self.b.verdict(self.j0, self.j1 or self.b.stamp())
        self.log(line)
        res = ("PASSED" if self.ok else "FAILED") if whole else "NOT JUDGED"      # a hole can hide a fault as well as make one
        self.ok &= whole
        self.lines.append(f"{self.name}: {res}")
        import hashlib
        sha = lambda f: hashlib.sha256(open(os.path.join(HERE, f), "rb").read()).hexdigest()[:12]
        self.lines.insert(0, time.strftime("%Y-%m-%d %H:%M") + " " + ", ".join(f"{f} {sha(f)}" for f in ("Room.aut", "Floor.aut", "RoomSim.aut")) + " (sha256)")
        open(os.path.join(OUT, f"{self.name}.txt"), "w").write("\n".join(self.lines) + "\n")
        print(f"== {self.name}: {res}")
        return self.ok


def P(room, x):
    return f"{room}/{x}"


BASE_ROOM = {"Room/Set/Mode_Ovr": 0, "Room/Set/Offset": 0, "Room/Set/HV_Man": -1, "Room/Set/CV_Man": -1,
             "Room/Set/PIR_Delay": 900, "Room/Set/CO2_Alm_Delay": 600, "Room/Set/Flat_Time": 28800,
             "Room/Set/CO2_Lim": 1000,
             "Room/Set/Ovr_Time": 14400, "Room/Set/Flow_Alm_Delay": 300, "Room/Set/Temp_Alm_Delay": 900,
             "Room/Set/Mode_Hold": 3600, "Room/Set/CHW_T": 15, "Room/Set/Latch_Reset": 0,
             "Room/Set/Sens_Alm_Delay": 30, "Room/Set/Rogue_Time": 1800,
             "Sim/Test/People": 0, "Sim/Test/Gain_W": 0, "Sim/Test/RH_Add": 0, "Sim/Test/T_Broken": 0,
             "Sim/Test/VAV_Fail": 0, "Sim/Test/Freeze": 0, "Sim/Test/Spike": 0,
             "Sim/Test/T_StBad": 0, "Sim/Test/RH_StBad": 0, "Sim/Test/CO2_StBad": 0,
             "Sim/Test/Link_Broken": 0}
BASE_FLOOR = {"Floor/Env/OT": 0, "Floor/Sched/Sched_Ovr": 1, "Floor/Sched/Run_On": 900}
CHECK_BACK = list(BASE_ROOM)          # every value a test may write is read back after the restore
CHECK_FLOOR = list(BASE_FLOOR)
# the floor trace carries a short list per room (8 full traces flood the client): read back what it carries
CHECK_FLOOR_ROOM = ["Room/Set/Mode_Ovr", "Room/Set/PIR_Delay", "Room/Set/Flow_Alm_Delay", "Sim/Test/People",
                    "Sim/Test/T_Broken", "Sim/Test/VAV_Fail"]


def base(t, room, extra=None, empty=True):
    """Known start: defaults of every test value, building schedule forced in use (the bench clock sits on a
    Saturday), the room emptied at once (off-delay 1 s), then the normal off-delay back."""
    v = {P(room, k): x for k, x in BASE_ROOM.items()}; v.update(BASE_FLOOR)
    if empty:
        v[P(room, "Room/Set/PIR_Delay")] = 1
    v.update(extra or {})
    t.b.set(v)
    t.b.ahu_reset()
    lr = v.get(P(room, "Room/Set/Latch_Reset"), 0)
    t.wait(lambda s: s[P(room, "Room/Ctrl/Occ")] == 0 and s[P(room, "Room/Set/Latch_Reset")] == lr, 90,
           f"start state: room empty, latch reset {lr}")
    if empty:
        # the room stays on a 1 s off-delay for the test (a test that needs the hold sets it); regression of the
        # timer that stopped at its delay: a room empty for longer than the NEW delay must stay empty when the
        # delay is raised (raising it within the delay of the last presence re-occupies the room, rightly)
        t.wait(lambda s: s[P(room, "Room/Ctrl/Occ_T")] >= 40, 90, "room empty for 40 s")
        t.b.set({P(room, "Room/Set/PIR_Delay"): 30}); t.b.pass_time(12)
        t.need(t.b.snap()[P(room, "Room/Ctrl/Occ")] == 0, "off-delay raised 1 -> 30 s after 40 s empty: stays empty")
        t.b.set({P(room, "Room/Set/PIR_Delay"): 1})
    t.j0 = t.b.stamp()


def restore(t, room):
    t.j1 = t.b.stamp()
    v = {P(room, k): x for k, x in BASE_ROOM.items()}; v.update(BASE_FLOOR)
    t.b.set(v)
    back = lambda s: all(s.get(P(room, k)) is not None and abs(s[P(room, k)] - BASE_ROOM[k]) < 1e-6
                         for k in CHECK_BACK) and all(s.get(k) is not None and abs(s[k] - BASE_FLOOR[k]) < 1e-6
                                                      for k in CHECK_FLOOR)
    ok, s = t.b.wait(back, 90)
    if not ok:       # run 6 alarms: two of 30 values not back after 113 s (lost command or trace gap): send once more
        t.log("  restore not read back after 90 s: sent once more")
        t.b.set(v); ok, s = t.b.wait(back, 90)
    t.check(ok, "restore read back: " + ", ".join(f"{k.split('/')[-1]}={s.get(P(room, k))}" for k in CHECK_BACK) +
            ", " + ", ".join(f"{k.split('/')[-1]}={s.get(k)}" for k in CHECK_FLOOR))


def delay_proof(t, alarm, timer, delay, budget, what, ev=None):
    """A delay exists and roughly fits (loose tolerance). Counted from the event `ev` (default: the last write, as the program had it, or the end of the
    last wait): the alarm is absent in every round before half the delay and absent at least once after a quarter of it (a delay of zero fails),
    and present within delay + 120 s. The program's own timer is logged for the reader only. Returns the round with the alarm, or the last one."""
    ev = ev or t.b.event(); t0, rows, s = ev[1], [], {}
    for st, s in t.b.series([alarm, timer], t0):                              # rounds since the event that were already looked at
        rows.append((round(st - t0), s[timer], s[alarm]))
    if not any(x[2] == 1 for x in rows):
        for st, s in t.b.follow(budget):
            if st < t0:
                continue
            rows.append((round(st - t0), s[timer], s[alarm]))
            if s[alarm] == 1:
                break
    else:
        s = t.b.snap()
    t.log(f"  {what}: (s after the condition, traced timer, alarm): {rows}")
    t.check(not [x for x in rows if x[2] == 1 and x[0] < 0.5 * delay],
            f"{what}: absent clearly before (no alarm in the first {0.5 * delay:.0f} s)")
    t.check(any(x[2] == 0 and x[0] >= 0.25 * delay for x in rows),
            f"{what}: a delay exists (seen absent {0.25 * delay:.0f} s or more after the condition)")
    on = [x for x in rows if x[2] == 1]
    t.check(bool(on) and on[0][0] <= delay + 120, f"{what}: present clearly after (seen at {on[0][0] if on else None} s, delay {delay})")
    return s


def samples_held(cond, alarm):
    """Samples from the first one with the condition true to the first one with the alarm true, in two rows of one trace; None when
    either never comes, or when the condition was not true all the way (then the count says nothing about the delay)."""
    i = next((n for n, c in enumerate(cond) if c), None)
    j = next((n for n, a in enumerate(alarm) if a), None)
    if i is None or j is None or j < i or not all(cond[i:j]):
        return None
    return j - i


# =============================================================================================================
def t_unocc(t, r):
    base(t, r, {"Floor/Sched/Sched_Ovr": 2})
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/Mode")] == 3, 60, "schedule closed, room empty: mode 3 (unoccupied)")
    t.check(s.get(P(r, "Room/Ctrl/H_SP")) == 16 and s.get(P(r, "Room/Ctrl/C_SP")) == 28,
            f"set values 16 / 28: {s.get(P(r, 'Room/Ctrl/H_SP'))} / {s.get(P(r, 'Room/Ctrl/C_SP'))}")
    t.check(abs(s.get(P(r, "Room/Air/VAV_Cmd"), -1) - RM[r]["q_unocc"]) < 0.5,
            f"airflow set value = unoccupied minimum {RM[r]['q_unocc']}: {s.get(P(r, 'Room/Air/VAV_Cmd'))}")
    def in_band():                                  # a room that falls through the band on its way down is not settled
        v = [x[P(r, "Room/Inputs/T")] for _, x in t.b.series([P(r, "Room/Inputs/T")], t.b.at - 300)]
        return len(v) >= 28 and all(abs(x - 16) < 0.5 for x in v)
    ok, s = t.wait(lambda s: abs(s[P(r, "Room/Inputs/T")] - 16) < 0.5 and in_band(), 3600, "room settles on 16 +- 0.5 degC (5 min inside)")
    rows = t.b.sample(60, [P(r, "Room/Inputs/T"), P(r, "Room/Ctrl/HV_Cmd"), P(r, "Room/Ctrl/CV_Cmd")])
    t.check(all(abs(x[P(r, "Room/Inputs/T")] - 16) < 0.5 for _, x in rows), f"held for 60 s: {rows}")
    restore(t, r)


def t_occ(t, r):
    base(t, r)
    t.b.set({P(r, "Sim/Test/People"): 4})
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/Mode")] == 1, 40, "4 people: PIR -> mode 1 (occupied)")
    # one trace message can carry the new mode with a set value of the cycle before: read again
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/H_SP")] == 21 and s[P(r, "Room/Ctrl/C_SP")] == 24, 30, "occupied set values")
    t.check(s.get(P(r, "Room/Ctrl/H_SP")) == 21 and s.get(P(r, "Room/Ctrl/C_SP")) == 24,
            f"set values 21 / 24: {s.get(P(r, 'Room/Ctrl/H_SP'))} / {s.get(P(r, 'Room/Ctrl/C_SP'))}")
    t.wait(lambda s: s[P(r, "Room/Air/VAV_Cmd")] >= RM[r]["q_occ"] - 0.5, 30,
           f"airflow set value at least the occupied minimum {RM[r]['q_occ']}")
    t.wait(lambda s: abs(s[P(r, "Room/Inputs/Flow")] - s[P(r, "Room/Air/VAV_Cmd")]) < 3, 120, "airflow follows")
    restore(t, r)


TESTS = {"unocc": t_unocc, "occ": t_occ}


def t_co2(t, r):
    base(t, r)
    t.b.set({P(r, "Sim/Test/People"): RM[r]["people"]})
    t.wait(lambda s: s[P(r, "Room/Ctrl/Mode")] == 1, 40, f"{RM[r]['people']} people: occupied")
    ok, s = t.wait(lambda s: s[P(r, "Room/Inputs/CO2")] > 820, 1200, "CO2 rises above its set value 800")
    t.wait(lambda s: s[P(r, "Room/Air/VAV_Cmd")] > RM[r]["q_occ"] + 5, 120, "airflow set value rises over the minimum")
    # the duct pressure reset starts low on an empty floor and climbs 4 Pa / 2 min: CO2 may pass the limit while
    # it climbs (logged); the claim is the settled state
    ok, s = t.wait(lambda s: 800 <= s[P(r, "Room/Inputs/CO2")] <= 1000 and s[P(r, "Room/Inputs/Damper")] < 99, 2400,
                   "settled: CO2 between 800 and 1000, damper below fully open")
    t.log(f"  duct pressure set value {s.get('Floor/Reset/P_Reset_SP')} Pa, airflow {s.get(P(r, 'Room/Inputs/Flow'))}")
    rows = t.b.sample(180, [P(r, "Room/Inputs/CO2"), P(r, "Room/Air/VAV_Cmd")])
    t.check(all(800 <= x[P(r, "Room/Inputs/CO2")] <= 1000 for _, x in rows[-6:]), f"CO2 held between 800 and 1000: {rows}")
    restore(t, r)


def t_seq(t, r):
    """Heating -> dead band -> cooling -> dead band -> heating, both valves above 20 % in turn; the controller's own
    latch of 'both valves above 1 % in one cycle' stays false."""
    base(t, r, {P(r, "Room/Set/Latch_Reset"): 1})
    t.b.set({P(r, "Room/Set/Latch_Reset"): 0, P(r, "Sim/Test/People"): 2, "Floor/Env/OT": -10})
    t.wait(lambda s: s[P(r, "Room/Ctrl/HV_Cmd")] > 20, 900, "heating valve above 20 %")
    t.b.set({"Floor/Env/OT": 35, P(r, "Sim/Test/Gain_W"): 120 * RM[r]["area"]})
    t.wait(lambda s: s[P(r, "Room/Ctrl/HV_Cmd")] < 1 and s[P(r, "Room/Ctrl/CV_Cmd")] < 1, 1200,
           "dead band: both valves shut")
    t.wait(lambda s: s[P(r, "Room/Ctrl/CV_Cmd")] > 20, 1500, "cooling valve above 20 %")
    t.b.set({"Floor/Env/OT": -10, P(r, "Sim/Test/Gain_W"): 0})
    t.wait(lambda s: s[P(r, "Room/Ctrl/HV_Cmd")] < 1 and s[P(r, "Room/Ctrl/CV_Cmd")] < 1, 1500,
           "dead band again: both valves shut")
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/HV_Cmd")] > 20, 1500, "heating valve above 20 % again")
    t.check(s.get(P(r, "Room/Ctrl/Both_Open_Latch")) == 0, f"latch 'both open' still false: {s.get(P(r, 'Room/Ctrl/Both_Open_Latch'))}")
    restore(t, r)


def t_standby(t, r):
    base(t, r)
    t.b.set({P(r, "Room/Set/PIR_Delay"): 60, P(r, "Sim/Test/People"): 3})
    t.wait(lambda s: s[P(r, "Room/Ctrl/Mode")] == 1, 40, "occupied")
    t.b.set({P(r, "Sim/Test/People"): 0}); t0 = t.b.event()
    ok, s = t.wait(lambda s: s[P(r, "Room/Inputs/PIR")] == 0, 30, "PIR off")
    rows = t.b.sample(35, [P(r, "Room/Ctrl/Occ"), P(r, "Room/Ctrl/Occ_T")])
    t.check(all(x[P(r, "Room/Ctrl/Occ")] == 1 for _, x in rows), f"still occupied for 35 s of the 60 s off-delay: {rows}")
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/Mode")] == 2, 90, "standby after the off-delay")
    t.took(t0, 55, 120, "standby (off-delay 60 s, trace every 10 s)")
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/H_SP")] == 19 and s[P(r, "Room/Ctrl/C_SP")] == 26, 20, "standby set values 19 / 26")
    t.log(f"  H_SP / C_SP {s.get(P(r, 'Room/Ctrl/H_SP'))} / {s.get(P(r, 'Room/Ctrl/C_SP'))}")
    restore(t, r)


def t_alarms(t, r):
    base(t, r, {P(r, "Room/Set/Sens_Alm_Delay"): 120})
    t.b.set({P(r, "Room/Set/CO2_Alm_Delay"): 240,
             P(r, "Sim/Test/People"): 3 * RM[r]["people"]})
    ok, s = t.wait(lambda s: s[P(r, "Room/Alarms/CO2_Above")] == 1, 1500, "CO2 above 1200 ppm")
    # judged on the controller's own timer (delay_proof); 240 s: run 6 had the timer stand still in the trace for
    # ~30-55 s, which can hide the whole late window of a 120 s delay
    s = delay_proof(t, P(r, "Room/Alarms/CO2_High"), P(r, "Room/Alarms/CO2_High_T"), 240, 420, "CO2 alarm (delay 240 s)")
    ok, s = t.wait(lambda s: s[P(r, "Room/Alarms/CO2_High")] == 1 and s[P(r, "Room/Alarms/Alm_CO2")] in (1, 2), 90,
                   "alarm object in alarm")
    t.b.set({P(r, "Sim/Test/People"): 0})
    t.wait(lambda s: s[P(r, "Room/Alarms/CO2_High")] == 0, 1500, "CO2 alarm clears after the room empties")
    # sensor fault: safe valve positions after the 5 s debounce, alarm after 30 s, bumpless back
    t.b.set({P(r, "Sim/Test/T_Broken"): 1})
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/T_Bad")] == 1, 40, "temperature fault seen (debounce 5 s)")
    # the trace publishes on change: the valve's new value can arrive a few seconds after T_Bad's
    t.wait(lambda s: abs(s[P(r, "Room/Ctrl/HV_Cmd")] - 30) < 0.5 and s[P(r, "Room/Ctrl/CV_Cmd")] == 0, 20,
           "heating valve at its fault position 30 %, cooling shut")
    s = delay_proof(t, P(r, "Room/Alarms/Sens_Fault"), P(r, "Room/Alarms/Sens_Fault_T"), 120, 300,
                    "sensor fault alarm (delay 120 s)")
    # alarm object states: 0 normal, 1 alarm, 2 acknowledged, 3 reset (cause gone, not acknowledged: run 6 read 3,
    # left from cond_alarm earlier in the run), 4 disabled, 5 fault. Active = 1 or 2.
    t.check(s.get(P(r, "Room/Alarms/Alm_Sensor")) in (1, 2) and s.get(P(r, "Room/Alarms/Alm_Cond")) not in (1, 2)
            and s.get(P(r, "Room/Ctrl/Cond_Alarm")) == 0,
            f"one alarm: sensor fault, no condensation alarm on top (Alm_Sensor {s.get(P(r, 'Room/Alarms/Alm_Sensor'))}, "
            f"Alm_Cond {s.get(P(r, 'Room/Alarms/Alm_Cond'))}, Cond_Alarm {s.get(P(r, 'Room/Ctrl/Cond_Alarm'))})")
    # the fault clears with the room ABOVE its heating set value: the loop takes over from the fault position without a
    # step up and shuts the valve, at the latest by the release rule (600 s without demand). An earlier form of this test asked
    # for 0 in the same message; the rebuilt loops go down at their integral's pace when the room was cold before the fault
    t.b.set({P(r, "Sim/Test/Gain_W"): 120 * RM[r]["area"]})
    t.wait(lambda s: s[P(r, "Sim/Model/T_Room")] > s[P(r, "Room/Ctrl/H_SP")] + 1, 1200, "room 1 K above its heating set value")
    t.b.set({P(r, "Sim/Test/T_Broken"): 0})
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/T_Bad")] == 0, 40, "fault cleared")
    t.check(s.get(P(r, "Room/Ctrl/HV_Cmd"), 99) <= 30.5,
            f"heating at or below the fault position when the fault clears (room {s.get(P(r, 'Room/Inputs/T'))} degC, heating set value "
            f"{s.get(P(r, 'Room/Ctrl/H_SP'))}): HV {s.get(P(r, 'Room/Ctrl/HV_Cmd'))}")
    t.wait(lambda s: s[P(r, "Room/Ctrl/HV_Cmd")] == 0, 660, "heating shut")
    restore(t, r)


def t_override_interlock(t, r):
    base(t, r, {P(r, "Room/Set/Latch_Reset"): 1})
    t.b.set({P(r, "Room/Set/Latch_Reset"): 0, P(r, "Room/Set/HV_Man"): 60, P(r, "Room/Set/CV_Man"): 60})
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/HV_Cmd")] == 60, 40, "operator: heating 60 %")
    t.check(s.get(P(r, "Room/Ctrl/CV_Cmd")) == 0, f"operator's cooling 60 % refused: cooling {s.get(P(r, 'Room/Ctrl/CV_Cmd'))}")
    t.check(s.get(P(r, "Room/Ctrl/Interlock")) == 1, "interlock flag on (shown on the page)")
    t.b.set({P(r, "Room/Set/HV_Man"): 0})
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/CV_Cmd")] == 60, 40, "heating forced shut: the operator's cooling goes through")
    t.check(s.get(P(r, "Room/Ctrl/Both_Open_Latch")) == 0, "latch 'both open' false")
    restore(t, r)


def t_interlock_hold(t, r):
    """The interlock mark stays while the situation lasts: heating forced open by the operator, room hot, cooling
    in auto blocked. (A mark taken from the blocked loop's command faded after about a minute: the loop tracks
    its command down to 0.)"""
    base(t, r)
    t.b.set({P(r, "Sim/Test/People"): 2, P(r, "Room/Set/HV_Man"): 60, "Floor/Env/OT": 35,
             P(r, "Sim/Test/Gain_W"): 20 * RM[r]["area"]})
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/Mode")] == 1 and s[P(r, "Room/Inputs/T")] > s[P(r, "Room/Ctrl/C_SP")] + 0.5,
                   1500, "heating forced 60 %, room above its cooling set value")
    # the mark follows T_Good, not the raw T: run 6 saw it 34 s after the raw T crossed (the room heats ~6 K/min
    # here, T_Good holds while a jump is judged); the lag is measured and reported, the hold is what is tested
    t1 = t.b.at
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/Interlock")] == 1 and s[P(r, "Room/Ctrl/CV_Cmd")] == 0, 90,
                   "interlock mark on, cooling shut")
    t.log(f"  mark seen {t.b.at - t1:.0f} s after the raw T was seen above C_SP + 0.5; T_Good "
          f"{s.get(P(r, 'Room/Ctrl/T_Good'))}, C_SP {s.get(P(r, 'Room/Ctrl/C_SP'))}, Cool_Want {s.get(P(r, 'Room/Ctrl/Cool_Want'))}")
    rows = t.b.sample(int(os.environ.get("ILK_S", 180)), [P(r, "Room/Ctrl/Interlock"), P(r, "Room/Ctrl/CV_Cmd"),
                                                               P(r, "Room/Ctrl/CV_Req"), P(r, "Room/Inputs/T"),
                                                               P(r, "Room/Ctrl/T_Good")])
    t.check(all(x[P(r, "Room/Ctrl/Interlock")] == 1 and x[P(r, "Room/Ctrl/CV_Cmd")] == 0 for _, x in rows),
            f"still shown after {rows[-1][0] if rows else 0:.0f} s of the same situation: {rows}")
    t.b.set({P(r, "Room/Set/HV_Man"): -1})
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/Interlock")] == 0 and s[P(r, "Room/Ctrl/CV_Cmd")] > 0, 300,
                   "heating back to auto: mark off, cooling opens")
    restore(t, r)


def t_link(t, r):
    """Damper feedback and airflow over a dead link read out of range: bad, never a plausible
    value; no airflow judgement, the room left out of the reset (rogue), the link alarm after its delay; back
    when the link returns."""
    base(t, r, {P(r, "Room/Set/Sens_Alm_Delay"): 240})
    t.b.set({P(r, "Sim/Test/People"): 2})
    t.wait(lambda s: s[P(r, "Room/Ctrl/Mode")] == 1, 60, "room occupied")
    t.b.set({P(r, "Sim/Test/Link_Broken"): 1})
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/Link_Bad")] == 1, 60, "damper and airflow links dead: Link_Bad")
    s = delay_proof(t, P(r, "Room/Alarms/Link_Fault"), P(r, "Room/Alarms/Link_Fault_T"), 240, 420, "link fault alarm (delay 240 s)")
    t.check(s.get(P(r, "Room/Alarms/Rogue")) == 1 and s.get(P(r, "Room/Alarms/Flow_Dev")) == 0
            and s.get(P(r, "Room/Alarms/Damper_Pinned")) == 0 and s.get(P(r, "Room/Alarms/Alm_Link"), 0) in (1, 2),
            f"left out of the reset (rogue), no airflow / pinned-damper judgement, link alarm: rogue {s.get(P(r, 'Room/Alarms/Rogue'))}, "
            f"flow dev {s.get(P(r, 'Room/Alarms/Flow_Dev'))}, pinned {s.get(P(r, 'Room/Alarms/Damper_Pinned'))}")
    t.b.set({P(r, "Sim/Test/Link_Broken"): 0})
    t.wait(lambda s: s[P(r, "Room/Ctrl/Link_Bad")] == 0 and s[P(r, "Room/Alarms/Rogue")] == 0, 60, "links back: clears")
    restore(t, r)


def t_cond_alarm(t, r):
    """The guard without a cooling request is an indication only; the alarm comes when it
    holds a wanted cooling back."""
    base(t, r)
    t.b.set({P(r, "Room/Set/CHW_T"): 8, P(r, "Sim/Test/RH_Add"): 45})
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/Cond_Risk")] == 1, 1500, "empty cool room, moist: guard on")
    rows = t.b.sample(90, [P(r, "Room/Ctrl/Cool_Want"), P(r, "Room/Ctrl/Cond_Risk"), P(r, "Room/Alarms/Alm_Cond")])
    t.check(all(x[P(r, "Room/Ctrl/Cool_Want")] == 0 and x[P(r, "Room/Alarms/Alm_Cond")] not in (1, 2) for _, x in rows),
            f"no cooling wanted: indication only, no alarm: {rows}")
    t.b.set({P(r, "Room/Set/CV_Man"): 50})
    t.wait(lambda s: s[P(r, "Room/Alarms/Alm_Cond")] in (1, 2) and s[P(r, "Room/Ctrl/CV_Cmd")] == 0, 90,
           "operator asks cooling 50 %: held back, condensation alarm")
    restore(t, r)


def t_override_enum(t, r):
    base(t, r)
    t.b.set({P(r, "Room/Set/Mode_Ovr"): 7})
    ok, s = t.wait(lambda s: s[P(r, "Room/Set/Mode_Ovr")] == 7, 30, "override value 7 written")
    t.check(s.get(P(r, "Room/Ctrl/Ovr_Valid")) == 0 and s.get(P(r, "Room/Ctrl/Mode")) == s.get(P(r, "Room/Ctrl/Mode_Auto"), 2),
            f"7 is not an override: mode stays auto ({s.get(P(r, 'Room/Ctrl/Mode'))})")
    t.b.set({P(r, "Room/Set/Mode_Ovr"): 3, P(r, "Room/Set/Ovr_Time"): 60})
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/Mode")] == 3 and s[P(r, "Room/Ctrl/Ovr_Active")] == 1, 30, "override 3: unoccupied")
    # the trace can bring the start late: anchor on the controller's own override timer
    t0 = t.b.at - (s.get(P(r, "Room/Ctrl/Ovr_T")) or 0)
    t.log(f"  override timer at {t.b.at - t0:.0f} s when seen")
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/Ovr_Active")] == 0, 120, "override expires after Ovr_Time 60 s")
    t.took((t0, t0), 50, 100, "expired")
    t.check(s.get(P(r, "Room/Ctrl/Mode")) == 2, f"back to the automatic mode (standby): {s.get(P(r, 'Room/Ctrl/Mode'))}")
    restore(t, r)


def t_crowded(t, r):
    """Three times the seats for a long time is a crowded room, not a sensor fault: maximum
    airflow throughout, the CO2-high alarm, no sensor fault, the room still counted on the floor."""
    base(t, r)
    t.b.set({P(r, "Room/Set/CO2_Alm_Delay"): 120, P(r, "Sim/Test/People"): 3 * RM[r]["people"]})
    ok, s = t.wait(lambda s: s[P(r, "Room/Air/VAV_Cmd")] >= RM[r]["q_max"] - 0.5, 1200, "crowded: airflow at the room maximum")
    t.wait(lambda s: s[P(r, "Room/Alarms/CO2_High")] == 1, 900, "CO2-high alarm")
    rows = t.b.sample(int(os.environ.get("CROWDED_S", 1800)), [P(r, "Room/Air/VAV_Cmd"), P(r, "Room/Ctrl/CO2_Bad"), P(r, "Room/Alarms/CO2_High"), P(r, "Room/Ctrl/CO2_OK"),
                       P(r, "Room/Inputs/CO2"), P(r, "Room/Ctrl/Mode")])
    bad = [(k, x) for k, x in rows if not (x[P(r, "Room/Air/VAV_Cmd")] >= RM[r]["q_max"] - 0.5 and
           x[P(r, "Room/Ctrl/CO2_Bad")] == 0 and x[P(r, "Room/Alarms/CO2_High")] == 1 and x[P(r, "Room/Ctrl/CO2_OK")] == 1)]
    t.check(not bad, f"held: maximum airflow, alarm on, no sensor fault, counted ({len(rows)} samples; off: {bad[:6]})")
    restore(t, r)


def t_flat(t, r):
    """A value that stands still while OCCUPIED is a maintenance warning after Flat_Time of occupied time (8 h;
    bench: 120 s, restored), nothing else: no fault, still counted, airflow unchanged; clears when it moves."""
    base(t, r)
    t.b.set({P(r, "Room/Set/Flat_Time"): 120, P(r, "Sim/Test/People"): 2})
    t.wait(lambda s: s[P(r, "Room/Ctrl/Mode")] == 1, 60, "room occupied")
    rows = t.b.sample(150, [P(r, "Room/Ctrl/Flat_Warn")])
    t.check(all(x[P(r, "Room/Ctrl/Flat_Warn")] == 0 for _, x in rows), "a live (dithering) sensor gives no warning")
    s0 = t.b.snap(); q0 = s0[P(r, "Room/Air/VAV_Cmd")]
    t.b.set({P(r, "Sim/Test/Freeze"): 1}); t0 = t.b.event()
    rows = t.b.sample(90, [P(r, "Room/Ctrl/Flat_Warn")])
    t.check(all(x[P(r, "Room/Ctrl/Flat_Warn")] == 0 for _, x in rows), "no warning 90 s into the 120 s")
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/CO2_Flat")] == 1 and s[P(r, "Room/Ctrl/T_Flat")] == 1, 120,
                   "values standing still: flat-line warning")
    t.took(t0, 110, 220, "flat (Flat_Time 120 s)")
    rows = t.b.sample(60, [P(r, "Room/Ctrl/T_Bad"), P(r, "Room/Ctrl/CO2_Bad"), P(r, "Room/Ctrl/CO2_OK"),
                               P(r, "Room/Ctrl/T_OK"), P(r, "Room/Alarms/Sens_Fault"), P(r, "Room/Air/VAV_Cmd")])
    t.check(all(x[P(r, "Room/Ctrl/T_Bad")] == 0 and x[P(r, "Room/Ctrl/CO2_Bad")] == 0 and x[P(r, "Room/Ctrl/CO2_OK")] == 1
                and x[P(r, "Room/Ctrl/T_OK")] == 1 and x[P(r, "Room/Alarms/Sens_Fault")] == 0
                and abs(x[P(r, "Room/Air/VAV_Cmd")] - q0) < 2 for _, x in rows),
            f"warning only: no fault, still counted, no sensor alarm, airflow unchanged from {q0:.1f}: {rows}")
    t.b.set({P(r, "Sim/Test/Freeze"): 0})
    t.wait(lambda s: s[P(r, "Room/Ctrl/CO2_Flat")] == 0 and s[P(r, "Room/Ctrl/T_Flat")] == 0, 300, "moves again: clears")
    restore(t, r)


def t_steady(t, r):
    """A steady value in STANDBY (no people) gives no fault and no warning (2 h; bench: Flat_Time
    120 s and 600 s standing still, i.e. five times the warning time, restored)."""
    base(t, r)
    t.b.set({P(r, "Room/Set/Flat_Time"): 120, P(r, "Sim/Test/Freeze"): 1})
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/Mode")] == 2, 60, "standby, values standing still")
    rows = t.b.sample(int(os.environ.get("STEADY_S", 600)), [P(r, "Room/Ctrl/Flat_Warn"), P(r, "Room/Ctrl/Sensor_Bad"), P(r, "Room/Ctrl/T_OK")])
    t.check(all(x[P(r, "Room/Ctrl/Flat_Warn")] == 0 and x[P(r, "Room/Ctrl/Sensor_Bad")] == 0 and x[P(r, "Room/Ctrl/T_OK")] == 1
                for _, x in rows), f"no warning, no fault ({len(rows)} samples)")
    restore(t, r)


def t_status(t, r):
    """A bad status from the source (each of T, CO2, RH) for 10 s -> fault; CO2 / RH
    fault while occupied -> fixed airflow minimum + half the span; temperature fault -> safe valve positions."""
    base(t, r)
    t.b.set({P(r, "Sim/Test/People"): 2})
    t.wait(lambda s: s[P(r, "Room/Ctrl/Mode")] == 1, 60, "room occupied")
    want = RM[r]["q_occ"] + 0.5 * (RM[r]["q_max"] - RM[r]["q_occ"])
    for n in ("CO2", "RH", "T"):
        t.b.set({P(r, f"Sim/Test/{n}_StBad"): 1})
        ok, s = t.wait(lambda s: s[P(r, f"Room/Ctrl/{n}_Bad")] == 1 and s[P(r, f"Room/Ctrl/{n}_OK")] == 0, 30,
                       f"{n} status bad: fault, out of the aggregates")
        if n in ("CO2", "RH"):
            t.wait(lambda s: abs(s[P(r, "Room/Air/VAV_Cmd")] - want) < 1.5, 30,
                   f"{n} faulted, occupied: fixed airflow {want:.0f}")
        else:
            t.wait(lambda s: abs(s[P(r, "Room/Ctrl/HV_Cmd")] - 30) < 0.5 and s[P(r, "Room/Ctrl/CV_Cmd")] == 0, 30,
                   "T faulted: heating 30 %, cooling shut")
        t.b.pass_time(10)
        t.b.set({P(r, f"Sim/Test/{n}_StBad"): 0})
        t.wait(lambda s: s[P(r, f"Room/Ctrl/{n}_Bad")] == 0 and s[P(r, f"Room/Ctrl/{n}_OK")] == 1, 30, f"{n} status good: clears")
    restore(t, r)


def t_spike(t, r):
    """A 3 s spike of -40 degC (shorter than the 5 s debounce) moves no valve by more than 2 %."""
    base(t, r, {"Floor/Env/OT": -5})
    t.b.set({P(r, "Sim/Test/People"): 2})
    t.wait(lambda s: s[P(r, "Room/Ctrl/HV_Cmd")] > 5, 900, "heating in control")
    HV, TG = P(r, "Room/Ctrl/HV_Cmd"), P(r, "Room/Ctrl/T_Good")
    def steady(_s):                                 # moved less than 0.5 % in 60 s and 8 % in 5 min: past the start, at a turning point of what swing there is
        v = [x[HV] for _, x in t.b.series([HV], t.b.at - 300)]
        return len(v) >= 28 and abs(v[-1] - v[-7]) < 0.5 and max(v) - min(v) < 8 and v[-1] < 95      # at its end stop it stands still too, and then moves
    t.wait(steady, 3600, "heating settled (less than 0.5 % in 60 s, 8 % in 5 min)")
    # the loop's own movement in the 60 s before the spike: the spike's effect is the deviation from this trend
    pre = [(st - t.b.at, x) for st, x in t.b.series([HV, TG], t.b.at - 60)]
    rate = (pre[-1][1][P(r, "Room/Ctrl/HV_Cmd")] - pre[0][1][P(r, "Room/Ctrl/HV_Cmd")]) / max(1, pre[-1][0] - pre[0][0])
    t.log(f"  trend before the spike {rate * 60:+.2f} %/min")
    h0 = pre[-1][1][P(r, "Room/Ctrl/HV_Cmd")]; tg0 = pre[-1][1][P(r, "Room/Ctrl/T_Good")]; ts = t.b.at
    t.b.pulse(P(r, "Sim/Test/Spike"), 3)
    rows = t.b.sample(60, [P(r, "Room/Ctrl/HV_Cmd"), P(r, "Room/Ctrl/T_Bad"), P(r, "Room/Ctrl/T_Good")])
    tk = t.b.start - ts
    dev = [x[P(r, "Room/Ctrl/HV_Cmd")] - (h0 + rate * (k + tk)) for k, x in rows]
    t.check(all(abs(d) <= 2 for d in dev) and all(x[P(r, "Room/Ctrl/T_Bad")] == 0 for _, x in rows),
            f"heating within 2 % of its own trend from {h0:.1f} (deviations {[round(d, 2) for d in dev]}), no fault: {rows}")
    t.check(all(abs(x[P(r, "Room/Ctrl/T_Good")] - tg0) < 0.5 for _, x in rows), f"the loops never saw the spike (T_Good near {tg0:.2f})")
    restore(t, r)


def t_condensation(t, r):
    base(t, r)
    t.b.set({P(r, "Room/Set/HV_Man"): 0, P(r, "Room/Set/CV_Man"): 50, P(r, "Room/Set/CHW_T"): 25})
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/Cond_Risk")] == 0 and s[P(r, "Room/Ctrl/CV_Cmd")] == 50, 40,
                   "dry room: operator cooling 50 % goes through")
    t.b.set({P(r, "Room/Set/CHW_T"): 8, P(r, "Sim/Test/RH_Add"): 45})
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/Cond_Risk")] == 1, 1500, "dew point within 2 K of the chilled water: risk")
    t.check(s.get(P(r, "Room/Ctrl/CV_Cmd")) == 0, f"cooling shut although the operator asks 50 %: {s.get(P(r, 'Room/Ctrl/CV_Cmd'))}")
    t.check(s.get(P(r, "Room/Alarms/Alm_Cond"), 0) in (1, 2), "condensation alarm")
    t.check(s.get(P(r, "Room/Ctrl/Dew_Point"), 0) > 6, f"dew point {s.get(P(r, 'Room/Ctrl/Dew_Point'))} degC")
    restore(t, r)


def t_demands(t, r):
    """Offset, cooling assist and RH demand."""
    base(t, r)
    t.b.set({P(r, "Sim/Test/People"): 2, P(r, "Room/Set/Offset"): 2})
    t.wait(lambda s: s[P(r, "Room/Ctrl/H_SP")] == 23 and s[P(r, "Room/Ctrl/C_SP")] == 26, 40, "offset +2 K: 23 / 26")
    t.b.set({P(r, "Room/Set/Offset"): 5})
    t.wait(lambda s: s[P(r, "Room/Ctrl/H_SP")] == 24, 40, "offset +5 K limited to +3 K: 24")
    t.b.set({P(r, "Room/Set/Offset"): 0, P(r, "Room/Set/HV_Man"): 0, P(r, "Room/Set/CV_Man"): 90})
    want = RM[r]["q_occ"] + 0.5 * (RM[r]["q_max"] - RM[r]["q_occ"])
    t.wait(lambda s: abs(s[P(r, "Room/Air/VAV_Cmd")] - want) < 1.5, 40, f"cooling valve 90 %: airflow {want:.0f} (cooling assist)")
    t.b.set({P(r, "Room/Set/CV_Man"): -1, P(r, "Room/Set/HV_Man"): -1, P(r, "Sim/Test/RH_Add"): 40})
    t.wait(lambda s: s[P(r, "Room/Inputs/RH")] > 62 and s[P(r, "Room/Air/F_RH")] > 0.15, 1500, "RH above 60 %: RH demand raises the airflow")
    restore(t, r)


def steps(rows, key):
    v = [x[key] for _, x in rows if x.get(key) is not None]
    return max([b - a for a, b in zip(v, v[1:])] or [0]), v


def too_fast(v, rate=2.0):
    """The rises between neighbouring samples (ROUND_S apart) that are above the opening rate: 10 % and one cycle of the program are allowed on top."""
    lim = rate * (ROUND_S * 1.1 + 1)
    return [(i + 1, round(p, 1), round(q, 1)) for i, (p, q) in enumerate(zip(v, v[1:])) if q - p > lim]


def ramp_check(t, key, seconds, what, before):
    """A valve does not STEP open: no rise between two neighbouring samples of the server is above what the opening rate of the program (OPEN_RATE in
    make_room.py, 2 % per s) gives in the time between two samples. `before`: the time of the last sample before the switch, the start value. The
    time of a sample is the server's, not its arrival: the server sends late and in bunches when it is busy, and a valve that opened at exactly
    2 % per s then looked four times too fast. Returns the values."""
    t.b.pass_time(max(ROUND_S, before + seconds + 2 * ROUND_S - t.b.cur))
    v = [x[key] for _, x in t.b.series([key], before)]
    n = seconds / ROUND_S
    t.check(n * 0.9 <= len(v) - 1 <= n + 4, f"{what}: {len(v) - 1} samples in {seconds} s (one every {ROUND_S} s, none lost or doubled)")
    bad = too_fast(v)
    t.check(len(v) > 2 and not bad, f"{what}: no step, every rise within the opening rate (sample, from, to): too fast {bad}; all {[round(x, 1) for x in v]}")
    return v


def t_guard_release(t, r):
    """Guard on (GUARD_S, default 600 s) with the room above its cooling set value; guard off ->
    the cooling valve opens from 0 at the opening rate at most, no step."""
    base(t, r)
    # extra gain 20 W/m2 (run 6 used 120: the room passed 50 degC with the cooling held, T went out of range,
    # the fault took over the guard and it never released - a test stage outside the sensor range)
    t.b.set({P(r, "Sim/Test/People"): 2, "Floor/Env/OT": 35, P(r, "Sim/Test/Gain_W"): 20 * RM[r]["area"]})
    t.wait(lambda s: s[P(r, "Room/Ctrl/CV_Cmd")] > 10, 1500, "cooling in control")
    # the guard trips when the dew point comes within 2 K of the chilled water: cold water + moist room (as in
    # condensation); run 4 set the water to 30 degC, which moves it away from the dew point (test bug)
    t.b.set({P(r, "Room/Set/CHW_T"): 8, P(r, "Sim/Test/RH_Add"): 45})
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/Cond_Risk")] == 1 and s[P(r, "Room/Ctrl/CV_Cmd")] == 0, 1500,
                   "guard on (chilled water 8 degC, moist room): cooling shut")
    hold = int(os.environ.get("GUARD_S", 600))
    rows = t.b.sample(hold, [P(r, "Room/Inputs/T"), P(r, "Room/Ctrl/C_SP"), P(r, "Room/Ctrl/CV_Cmd"),
                                 P(r, "Room/Ctrl/Interlock")])
    t.check(all(x[P(r, "Room/Ctrl/CV_Cmd")] == 0 and x[P(r, "Room/Ctrl/C_SP")] < x[P(r, "Room/Inputs/T")] < 45 for _, x in rows),
            f"{hold} s: cooling held shut, room above its cooling set value and inside the sensor range (< 45)")
    t.check(all(x[P(r, "Room/Ctrl/Interlock")] == 1 for _, x in rows), f"interlock mark shown the whole {hold} s: {rows}")
    # release: chilled water well above the dew point (the simulator does not use CHW_T, only the guard does; the
    # hot moist room's dew point is near 28 degC, run 5: 30 did not release)
    t.b.set({P(r, "Room/Set/CHW_T"): 40}); off = t.b.event()[0]
    ok, s = t.wait(lambda s: s[P(r, "Room/Ctrl/Cond_Risk")] == 0, 180, "guard off (chilled water 40 degC, 60 s off-delay)")
    t.log(f"  dew point {s.get(P(r, 'Room/Ctrl/Dew_Point'))} degC")
    n0 = max([off] + [st for st, x in t.b.series([P(r, "Room/Ctrl/CV_Cmd")], off) if x[P(r, "Room/Ctrl/CV_Cmd")] == 0])     # from the last shut sample on
    v = ramp_check(t, P(r, "Room/Ctrl/CV_Cmd"), 240, "guard off: cooling opens from 0", n0)
    t.check(v[0] == 0 and v[-1] > 5, f"from shut, and it does open: {v[0]} -> {v[-1]}")
    restore(t, r)


def t_manual_auto(t, r):
    """Heating valve in manual, back to auto. At the value the settled loop had: the valve stays there (the integral followed it). Far below what the
    loop asks for: no step, but it does open, at the opening rate at most (the integral does not go below 0, so the proportional part alone is above)."""
    HV, HM = P(r, "Room/Ctrl/HV_Cmd"), P(r, "Room/Set/HV_Man")
    base(t, r, {"Floor/Env/OT": -5})
    t.b.set({P(r, "Sim/Test/People"): 2})
    t.wait(lambda s: s[HV] > 5, 900, "heating in control")
    def still():
        v = [x[HV] for _, x in t.b.series([HV], t.b.at - 80)]
        return len(v) >= 8 and max(v) - min(v) <= 3 and v[-1] > 20
    t_end = t.b.at + 2400
    while not still() and t.b.at < t_end:
        t.b.pass_time(20)
    t.need(still(), "loop settled: the valve moved by 3 % at most in 80 s, and is open by more than 20 % (within 2400 s)")
    for what, man in (("at its present value", round(t.b.snap()[HV])), ("far below", 10)):
        t.b.set({HM: man})
        t.wait(lambda s: s[HV] == man, 90, f"manual {man} %, {what}")
        t.b.pass_time(120)
        t.b.set({HM: -1}); n0 = t.b.event()[0]
        t.wait(lambda s: s[HM] == -1, 90, "back to auto (read back)")
        v = ramp_check(t, HV, 120, f"manual {man} % -> auto", n0)
        if man != 10:
            t.check(all(abs(b - a) <= 5 for a, b in zip(v, v[1:])), f"and no change above 5 % between two samples: largest {max(abs(b - a) for a, b in zip(v, v[1:])):.1f} %")
        else:
            t.check(v[-1] > 20, f"and it does open: {v[0]} -> {v[-1]:.1f}")
    restore(t, r)


def t_inhibits(t, r):
    """Airflow deviation (lower bound of its delay; not while the AHU is stopped; not for 5 min after
    its start), temperature deviation held off after a mode change, then raised."""
    RUN = "AHU01/AHU/Operation/Run"
    base(t, r, {P(r, "Room/Set/Flow_Alm_Delay"): 120, "Floor/Sched/Run_On": 60, P(r, "Room/Set/Mode_Ovr"): 1})
    t.wait(lambda s: s[RUN] == 1 and s[P(r, "Room/Alarms/AHU_Settled")] == 1, 600, "AHU running and settled")
    t.b.set({P(r, "Sim/Test/VAV_Fail"): 1})
    s = delay_proof(t, P(r, "Room/Alarms/Flow_Dev"), P(r, "Room/Alarms/Flow_Dev_T"), 120, 300,
                    "airflow deviation alarm (delay 120 s)")
    t.wait(lambda s: s[P(r, "Room/Alarms/Alm_VAV")] in (1, 2), 30, "airflow alarm object in alarm")
    t.b.set({P(r, "Room/Set/Mode_Ovr"): 3, "Floor/Sched/Sched_Ovr": 2})
    t.wait(lambda s: s[RUN] == 0, 400, "AHU stops (schedule closed, no room occupied, run-on 60 s)")
    rows = t.b.sample(120, [P(r, "Room/Alarms/Flow_Dev"), P(r, "Room/Air/VAV_Cmd"), P(r, "Room/Inputs/Flow")])
    t.check(all(x[P(r, "Room/Alarms/Flow_Dev")] == 0 for _, x in rows), f"AHU stopped: no airflow alarm: {rows}")
    t.b.set({P(r, "Room/Set/Mode_Ovr"): 1})
    ok, s = t.wait(lambda s: s[RUN] == 1, 300, "room forced occupied: AHU starts"); t0 = t.b.event()
    rows = t.b.sample(250, [P(r, "Room/Alarms/Flow_Dev"), P(r, "Room/Alarms/AHU_Settled")])
    t.check(all(x[P(r, "Room/Alarms/Flow_Dev")] == 0 for _, x in rows), f"no airflow alarm in the first 250 s after the start: {rows}")
    # settled = AHU running AND duct pressure above P_Duct_Min for 300 s (run 6: raised 677 s after the start,
    # the pressure took its time; the old 360 s window from the start was a test bug)
    ok, s = t.wait(lambda s: s[P(r, "Room/Alarms/AHU_Settled")] == 1, 900, "AHU settled (pressure above its minimum for 300 s)")
    t.took(t0, 300, None, "settled after the start of the AHU")
    delay_proof(t, P(r, "Room/Alarms/Flow_Dev"), P(r, "Room/Alarms/Flow_Dev_T"), 120, 300,
                "airflow deviation alarm once settled (delay 120 s)")
    t.b.set({P(r, "Sim/Test/VAV_Fail"): 0})
    # temperature deviation: cold room, mode change unoccupied -> occupied, hold 120 s + delay 30 s
    t.b.set({P(r, "Room/Set/Mode_Ovr"): 3, P(r, "Room/Set/HV_Man"): 0, "Floor/Env/OT": -10,
             P(r, "Room/Set/Mode_Hold"): 120, P(r, "Room/Set/Temp_Alm_Delay"): 120})
    t.wait(lambda s: s[P(r, "Room/Inputs/T")] < 18, 1800, "room cooled below 18 degC")
    t.b.set({P(r, "Room/Set/Mode_Ovr"): 1}); t0 = t.b.event()
    rows = t.b.sample(110, [P(r, "Room/Alarms/Temp_Dev"), P(r, "Room/Alarms/Since_Mode"), P(r, "Room/Inputs/T")])
    t.check(all(x[P(r, "Room/Alarms/Temp_Dev")] == 0 for _, x in rows), f"mode just changed: no deviation alarm for 110 s: {rows}")
    s = delay_proof(t, P(r, "Room/Alarms/Temp_Dev"), P(r, "Room/Alarms/Temp_Dev_T"), 120, 300,
                    "temperature deviation alarm after the hold-off (delay 120 s)", ev=(t.b.at, t.b.at))
    t.took(t0, 230, None, "raised after the mode change (hold-off 120 + delay 120 s)")
    t.check(s.get(P(r, "Room/Alarms/Alm_Temp"), 0) in (1, 2), "alarm object in alarm")
    restore(t, r)


TESTS.update({"link": t_link, "cond_alarm": t_cond_alarm, "interlock_hold": t_interlock_hold, "co2": t_co2, "seq": t_seq, "standby": t_standby, "alarms": t_alarms,
              "override_interlock": t_override_interlock, "override_enum": t_override_enum, "crowded": t_crowded, "flat": t_flat, "spike": t_spike,
              "condensation": t_condensation, "demands": t_demands, "guard_release": t_guard_release,
              "manual_auto": t_manual_auto, "inhibits": t_inhibits,
              "steady": t_steady, "status": t_status})


# ============================================================== floor tests (every room of the deployed floor)
def rooms_on():
    return json.load(open(os.path.join(HERE, "floor.json")))["rooms"]


def base_floor(t, extra=None):
    v = dict(BASE_FLOOR)
    for r in rooms_on():
        v.update({P(r, k): x for k, x in BASE_ROOM.items()}); v[P(r, "Room/Set/PIR_Delay")] = 1
    v.update({"Floor/Reset/Step_T": 120, "Floor/Reset/Settle_T": 300})
    v.update(extra or {})
    t.b.set(v)
    t.b.ahu_reset()
    t.wait(lambda s: all(s[P(r, "Room/Ctrl/Occ")] == 0 for r in rooms_on()), 120, "start: every room empty")
    t.j0 = t.b.stamp()
    # the rooms stay on the 1 s off-delay for the test (as in base()): 900 s written back here re-occupied every
    # room that had people in the test before (last motion less than 900 s ago: floor run 12, two_rooms counted 6)


def restore_floor(t):
    t.j1 = t.b.stamp()
    v = dict(BASE_FLOOR); v.update({"Floor/Reset/Step_T": 120, "Floor/Reset/Settle_T": 300})
    for r in rooms_on():
        v.update({P(r, k): x for k, x in BASE_ROOM.items()})
    t.b.set(v)
    ok, s = t.b.wait(lambda s: all(abs(s[P(r, k)] - BASE_ROOM[k]) < 1e-6 for r in rooms_on() for k in CHECK_FLOOR_ROOM)
                     and all(abs(s[k] - BASE_FLOOR[k]) < 1e-6 for k in CHECK_FLOOR) and s["Floor/Reset/Step_T"] == 120
                     and s["Floor/Reset/Settle_T"] == 300, 120)
    t.check(ok, "floor restore read back (every room's test values, schedule override, OT, reset step and settle times)")


def agg_check(t, s, label):
    rs = rooms_on()
    for q, okk in (("T", "T_OK"), ("CO2", "CO2_OK"), ("RH", "RH_OK")):
        vals = [s[P(r, f"Room/Inputs/{q}")] for r in rs if s[P(r, f"Room/Ctrl/{okk}")] == 1]
        if not vals:
            t.check(s[f"Floor/Agg/N_{q}"] == 0, f"{label}: no good {q}: count 0"); continue
        exp = (sum(vals) / len(vals), min(vals), max(vals))
        got = (s[f"Floor/Agg/{q}_Avg"], s[f"Floor/Agg/{q}_Min"], s[f"Floor/Agg/{q}_Max"])
        # the rooms' values and the floor's results reach the trace up to 30 s apart while CO2 and RH still move
        # with the people just set (floor run 11: CO2 max 747.8 against 756.0): loose bounds, the count is exact
        tol = {"T": 0.2, "CO2": 15.0, "RH": 0.5}[q]
        t.check(all(abs(a - b) <= tol for a, b in zip(exp, got)) and s[f"Floor/Agg/N_{q}"] == len(vals),
                f"{label}: {q} avg/min/max expected {[round(x, 2) for x in exp]} got {got}, counted "
                f"{s[f'Floor/Agg/N_{q}']} of {len(rs)}")


def f_aggregates(t):
    rs = rooms_on()
    base_floor(t)
    t.b.set({P(r, "Sim/Test/People"): i % 3 for i, r in enumerate(rs)})
    t.b.pass_time(120)
    s = t.b.snap(); agg_check(t, s, "all good")
    bad = rs[min(4, len(rs) - 1)]
    t.b.set({P(bad, "Sim/Test/T_Broken"): 1})
    ok, s = t.wait(lambda s: s[P(bad, "Room/Ctrl/T_OK")] == 0, 60, f"{bad} temperature faulted")
    t.b.pass_time(20); s = t.b.snap()
    agg_check(t, s, f"{bad} faulted")
    t.check(s["Floor/Agg/T_Min"] > 0, f"the faulted -40 degC is not the floor's lowest: {s['Floor/Agg/T_Min']}")
    restore_floor(t)


def f_two_rooms(t):
    rs = rooms_on(); a, b = rs[0], rs[-1]
    base_floor(t)
    t.b.set({P(a, "Sim/Test/People"): 6, P(b, "Sim/Test/People"): 2})
    ok, s = t.wait(lambda s: s["Floor/Agg/Occupied"] == 2, 60, "two rooms occupied, counted 2")
    t.check(all(s[P(r, "Room/Ctrl/Mode")] == 2 for r in rs if r not in (a, b)), "only those two: the others standby")
    restore_floor(t)


def f_night(t):
    """Schedule closed, a room forced occupied starts the AHU; run-on after."""
    rs = rooms_on(); r = rs[0]
    base_floor(t, {"Floor/Sched/Sched_Ovr": 2, "Floor/Sched/Run_On": 120})
    t.wait(lambda s: s["AHU01/AHU/Operation/Run"] == 0 and s["Floor/Sched/AHU_Request"] == 0, 300,
           "schedule closed, nobody in: AHU stopped")
    t.b.set({P(r, "Room/Set/Mode_Ovr"): 1})
    ok, s = t.wait(lambda s: s["Floor/Sched/AHU_Request"] == 1 and s["Floor/Sched/After_Hours"] == 1, 60,
                   f"{r} forced occupied at night: AHU request, after hours")
    t.wait(lambda s: s["AHU01/AHU/Operation/Run"] == 1, 300, "AHU runs")
    t.b.set({P(r, "Room/Set/Mode_Ovr"): 0}); t0 = t.b.event()
    rows = t.b.sample(90, ["Floor/Sched/AHU_Request"])
    t.check(all(x["Floor/Sched/AHU_Request"] == 1 for _, x in rows), "request held during the run-on (120 s)")
    t.wait(lambda s: s["Floor/Sched/AHU_Request"] == 0, 120, "request ends after the run-on")
    t.took(t0, 110, 230, "end of the request")
    restore_floor(t)


def f_reset(t):
    """Trim and respond: steps of at most 4 Pa, down on an empty floor, up with full rooms; held with the AHU off."""
    rs = rooms_on()
    base_floor(t, {"Floor/Reset/Step_T": 20, "Floor/Reset/Settle_T": 30})
    t.wait(lambda s: s["Floor/Reset/Reset_Hold"] == 0, 300, "AHU running and settled: reset active")
    rows = t.b.sample(240, ["Floor/Reset/P_Reset_SP", "Floor/Agg/Damper_Max_Used"])
    p = [x["Floor/Reset/P_Reset_SP"] for _, x in rows]
    t.check(all(abs(b - a) <= 4.01 for a, b in zip(p, p[1:])), f"no step above 4 Pa: {p}")
    t.check(p[-1] < p[0] or p[-1] <= 50.01, f"empty floor (dampers {rows[-1][1]['Floor/Agg/Damper_Max_Used']:.0f} %): trimmed down {p[0]} -> {p[-1]}")
    t.b.set({P(r, "Sim/Test/People"): 3 * RM[r]["people"] for r in rs})
    ok, s = t.wait(lambda s: s["Floor/Agg/Damper_Max_Used"] > 90, 1200, "full rooms: a damper above 90 %")
    p0 = s["Floor/Reset/P_Reset_SP"]
    rows = t.b.sample(120, ["Floor/Reset/P_Reset_SP"])
    p = [p0] + [x["Floor/Reset/P_Reset_SP"] for _, x in rows]
    t.check(p[-1] > p0 and all(abs(b - a) <= 4.01 for a, b in zip(p, p[1:])), f"responds upwards, steps <= 4 Pa: {p}")
    t.b.set({P(r, "Sim/Test/People"): 0 for r in rs}); t.b.set({P(r, "Room/Set/PIR_Delay"): 1 for r in rs})
    t.b.set({"Floor/Sched/Sched_Ovr": 2, "Floor/Sched/Run_On": 60})     # 900 s of run-on outlasted the wait (floor run 12)
    ok, s = t.wait(lambda s: s["AHU01/AHU/Operation/Run"] == 0, 600, "AHU stopped")
    pf = s["Floor/Reset/P_Reset_SP"]
    rows = t.b.sample(90, ["Floor/Reset/P_Reset_SP", "Floor/Reset/Reset_Hold"])
    t.check(all(x["Floor/Reset/P_Reset_SP"] == pf and x["Floor/Reset/Reset_Hold"] == 1 for _, x in rows),
            f"held at {pf} Pa while the AHU is stopped")
    restore_floor(t)


def f_reset_stop(t):
    """The last stage of `reset` alone: AHU stopped -> the set value stands still, Reset_Hold 1."""
    base_floor(t, {"Floor/Reset/Step_T": 20, "Floor/Reset/Settle_T": 30, "Floor/Sched/Run_On": 60})
    t.wait(lambda s: s["Floor/Reset/Reset_Hold"] == 0, 300, "AHU running and settled: reset active")
    t.b.set({"Floor/Sched/Sched_Ovr": 2})
    ok, s = t.wait(lambda s: s["AHU01/AHU/Operation/Run"] == 0, 600, "AHU stopped")
    t.b.pass_time(30)
    rows = t.b.sample(120, ["Floor/Reset/P_Reset_SP", "Floor/Reset/Reset_Hold", "AHU01/AHU/Operation/Run"])
    pf = rows[0][1]["Floor/Reset/P_Reset_SP"]        # the reference is the first sample (a single read before gave 50.0 once)
    t.check(all(x["AHU01/AHU/Operation/Run"] == 0 for _, x in rows), "AHU stopped in every sample")
    t.check(all(x["Floor/Reset/P_Reset_SP"] == pf and x["Floor/Reset/Reset_Hold"] == 1 for _, x in rows),
            f"held at {pf} Pa while the AHU is stopped: {[(x['Floor/Reset/P_Reset_SP'], x['Floor/Reset/Reset_Hold']) for _, x in rows]}")
    restore_floor(t)


def f_rogue(t):
    rs = rooms_on(); r = rs[0]
    # the pressure set value held at its lowest: the model's damper follows from the duct pressure, and above about 57 Pa it does not stay over 95 %
    # even at full request (measured on the server: 84 Pa left by the test before, the damper sank from 100 to 75 % and the room was never pinned)
    base_floor(t, {P(r, "Room/Set/Rogue_Time"): 180, P(r, "Room/Set/Flow_Alm_Delay"): 30, "Floor/Reset/P_Max": 50})
    t.wait(lambda s: s["AHU01/AHU/Operation/Run"] == 1 and s["Floor/Reset/P_Reset_SP"] <= 50.01 and 30 < s["AHU01/AHU/Inputs/PE1"] < 54, 3000,
           "duct pressure at the lowest set value, 50 Pa")
    # one person and no air: the model's CO2 settles near 3000 ppm, above the limit (full airflow asked) and inside
    # the sensor range. A full room without air runs past 5000 ppm in a minute: sensor fault, fallback airflow,
    # the damper leaves 95 % and the room is a rogue zone by the fault, not by the pinned damper (first try).
    t.wait(lambda s: 200 <= s[P(r, "Room/Inputs/CO2")] < 800 and s[P(r, "Room/Alarms/Damper_Pinned")] == 0, 1500,
           f"{r}: CO2 below its set value and the damper not pinned before the test (the model's room air lags 300 s)")
    t.b.set({P(r, "Sim/Test/People"): 1, P(r, "Sim/Test/VAV_Fail"): 1}); people = t.b.event()[0]
    # the clock starts when the damper is above 95 %, not at the command: the CO2 needs about 130 s to ask for that much air, and the alarm
    # came 310 s after the command by the trace, seen at 320 s, with a limit of 300 s (second try; the program's delay was 180 s in the trace)
    t.wait(lambda s: s[P(r, "Room/Inputs/Damper")] > 95, 600, f"{r}: CO2 has opened the damper above 95 %")
    delay_proof(t, P(r, "Room/Alarms/Damper_Pinned"), P(r, "Room/Alarms/Damper_Pinned_T"), 180, 1200,
                f"{r}: damper above 95 % (rogue time 180 s)")
    both = [x for _, x in t.b.series([P(r, "Room/Inputs/Damper"), P(r, "Room/Alarms/Damper_Pinned")], people)]
    n = samples_held([x[P(r, "Room/Inputs/Damper")] > 95 for x in both], [x[P(r, "Room/Alarms/Damper_Pinned")] == 1 for x in both])
    t.check(n is not None and 17 <= n <= 20, f"{r}: from the damper above 95 % to the alarm {n} samples of {ROUND_S} s (17 to 20 for 180 s)")
    ok, s = t.wait(lambda s: s[P(r, "Room/Alarms/Rogue")] == 1, 420, f"{r}: damper stuck open without air -> rogue zone")   # the airflow alarm waits for the AHU to be settled (300 s after base_floor's Reset)
    t.check(s["Floor/Agg/Rogue_Zones"] >= 1, "floor counts the rogue zone")
    t.check(s["Floor/Agg/Damper_Max_Used"] < s["Floor/Agg/Damper_Max"] or s["Floor/Agg/Damper_Max"] < 95,
            f"left out of the reset: used {s['Floor/Agg/Damper_Max_Used']} of all {s['Floor/Agg/Damper_Max']}")
    t.b.set({P(r, "Room/Set/Rogue_Time"): 1800, P(r, "Room/Set/Flow_Alm_Delay"): 300, "Floor/Reset/P_Max": 150})
    restore_floor(t)
    ok, s = t.b.wait(lambda s: s[P(r, "Room/Set/Rogue_Time")] == 1800 and s["Floor/Reset/P_Max"] == 150, 60)
    t.check(ok, f"{r}: rogue time read back 1800 s: {s.get(P(r, 'Room/Set/Rogue_Time'))}, highest pressure set value 150 Pa: {s.get('Floor/Reset/P_Max')}")


def f_startup(t):
    """The first minute after the deploy, as each room program recorded it (Start_*_Max): no
    fault position, no step: the valves stay shut for 20 s, then open by at most 2 % per s, and never further than
    the law gives with its integral starting at 0: Gain * largest error * (1 + 40 s / Ti) (+2 %, one cycle)."""
    s = t.b.snap()
    for r in rooms_on():
        hv, cv, e, up = (s.get(P(r, f"Room/Ctrl/{k}")) for k in ("Start_HV_Max", "Start_CV_Max", "Start_E_Max", "Up_T"))
        lim = min(40 * 2, 20 * max(0, e or 0) * (1 + 40 / 300)) + 2
        t.check(None not in (hv, cv, e, up) and up > 60 and hv <= lim and cv <= lim,
                f"{r}: first minute heating max {hv}, cooling max {cv}, largest error {e} K -> limit {lim:.1f} % (up {up} s)")


def f_schedule(t):
    rs = rooms_on()
    base_floor(t, {"Floor/Sched/Sched_Ovr": 2, "Floor/Sched/Run_On": 60})   # the 900 s run-on would outlast the wait (first try)
    ok, s = t.wait(lambda s: all(s[P(r, "Room/Ctrl/Mode")] == 3 for r in rs) and s["AHU01/AHU/Operation/Run"] == 0,
                   600, "schedule closed: every room unoccupied, AHU stopped")
    t.b.set({"Floor/Sched/Sched_Ovr": 1})
    t.wait(lambda s: all(s[P(r, "Room/Ctrl/Mode")] == 2 for r in rs) and s["AHU01/AHU/Operation/Run"] == 1, 600,
           "in use: every room standby, AHU runs")
    restore_floor(t)


def f_supply(t):
    """A supply air change of the AHU is seen in at least three rooms: its set value curve 4 K lower, the rooms' supply air follows and their heating
    valves open further. Means over 15 min on both sides: with its heating valve nearly shut the AHU's supply air swings by 4.5 K, one swing in 10 to 13 min,
    and does not stop (../ahu01/README.md), so two single reads compare two places in the swing."""
    rs = rooms_on()
    base_floor(t, {"Floor/Env/OT": -5})
    s0 = t.b.snap(); y1, y2 = s0["AHU01/AHU/ST/SP_Y1"], s0["AHU01/AHU/ST/SP_Y2"]
    keys = [P(r, k) for r in rs for k in ("Room/Inputs/T_Sup", "Room/Ctrl/HV_Cmd")]
    def means():
        rows = t.b.sample(900, keys)
        t.log("  supply air of " + rs[0] + f" over 15 min: {min(x[keys[0]] for _, x in rows):.1f} .. {max(x[keys[0]] for _, x in rows):.1f} degC")
        return {k: sum(x[k] for _, x in rows) / len(rows) for k in keys}
    t.b.set({P(r, "Sim/Test/People"): 1 for r in rs})
    t.b.pass_time(1800); m0 = means()
    t.b.set({f"{SRVP}/AHU01/AHU/ST/SP_Y1": y1 - 4, f"{SRVP}/AHU01/AHU/ST/SP_Y2": y2 - 4})
    t.b.pass_time(900); m1 = means()
    seen = [r for r in rs if m1[P(r, "Room/Inputs/T_Sup")] < m0[P(r, "Room/Inputs/T_Sup")] - 2 and m1[P(r, "Room/Ctrl/HV_Cmd")] > m0[P(r, "Room/Ctrl/HV_Cmd")] + 2]
    show = lambda m, k: {r: round(m[P(r, k)], 1) for r in rs}
    t.log(f"T_Sup {show(m0, 'Room/Inputs/T_Sup')} -> {show(m1, 'Room/Inputs/T_Sup')}; HV {show(m0, 'Room/Ctrl/HV_Cmd')} -> {show(m1, 'Room/Ctrl/HV_Cmd')}")
    t.check(len(seen) >= min(3, len(rs)), f"supply air down by more than 2 K and heating up in {seen} (means)")
    t.b.set({f"{SRVP}/AHU01/AHU/ST/SP_Y1": y1, f"{SRVP}/AHU01/AHU/ST/SP_Y2": y2})
    t.wait(lambda s: s["AHU01/AHU/ST/SP_Y1"] == y1 and s["AHU01/AHU/ST/SP_Y2"] == y2, 60, "AHU set values restored")
    restore_floor(t)


FLOOR_TESTS = {"startup": f_startup, "aggregates": f_aggregates, "two_rooms": f_two_rooms, "night": f_night, "reset": f_reset, "reset_stop": f_reset_stop,
               "rogue": f_rogue, "schedule": f_schedule, "supply": f_supply}

if __name__ == "__main__":
    names = args or list(TESTS)
    if names == ["floor"]:
        names = list(FLOOR_TESTS)
    if SIM:
        if "STALL" in os.environ:
            d, ev = (float(x) for x in os.environ["STALL"].split("/")); BenchSim.stall = staticmethod(lambda x: x % ev < d)
        if "LOSE" in os.environ:
            a, d = (float(x) for x in os.environ["LOSE"].split("/")); BenchSim.lose = staticmethod(lambda x: a <= x < a + d)
    res = {}
    for i, n in enumerate(names):
        if not SIM:                                  # a fresh trace file per test
            print("trace:", Bench.start_trace()); time.sleep(15)
        t = T(n)
        try:
            TESTS[n](t, ROOM) if n in TESTS else FLOOR_TESTS[n](t)
        except Fail as e:
            t.log(f"stopped: {e}")
        except Exception as e:                       # noqa: BLE001
            t.ok = False; t.log(f"error: {e!r}")
        t.save(); res[n] = t.lines[-1].split(": ")[-1]
    print(" ".join(f"{k}:{v}" for k, v in res.items()))
