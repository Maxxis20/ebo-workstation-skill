# Conference room floor: one room program, eight rooms, a floor plan (EBO)

Prompt to reproduce this with the skill: [PROMPT.md](PROMPT.md)

A floor of eight conference rooms on an EcoStruxure Building Operation 7.1 Enterprise Server, every room the
**same Function Block program** (`Room.aut`) with its own plant model (`RoomSim.aut`), its own pop-up page and
trend logs, copied from one room folder for every entry of `rooms.json`. A floor program makes the aggregates,
the air handling unit's run request and its duct pressure reset; AHU01 (`../ahu01`) supplies the floor. Everything
is generated from Python and loaded by script (skill `ebo-workstation`).

Status: all 21 single-room tests and all 9 floor tests pass on the program as it is here, with the rebuilt valve loops, on the server (run 10, 2026-12-31), read with a bench that judges every round by the server's own time and refuses answers of other calls. In run 9 (2026-12-30 and 31), on the bench before, `supply` was not judged, its trace had two holes. Four of the tests failed at first in run 9, `rogue` twice, by faults of the tests, which
were repaired (details under "Tests"). Built and tested on a bench Enterprise Server without I/O; nothing ran on an automation server, real VAV
boxes or valves. Requirements: one line per requirement, grouped by topic, under "Requirements: how each is built
and tested". Where a requirement has no test, the line says so; the list of what is not done is under "Deviations
and not done".

**Repaired (2026-12-30): the test harness flooded the server for as long as it was there, also with the broker running.** `deploy.sh` leaves
it in place: the IoT Interfaces `Floor1_IoT` and `Floor1_IoT2`, with the client `Mqtt` for the commands and `Trace1` to `Trace5` for the trace. The room control,
the floor program and the pages do not use it.

- *What happened.* The trace groups were event driven and published every point of the group whenever one of them changed. The room models change values in every
  cycle, so one client was asked for far more than it can send, and the server dropped the rest ("Publish MQTT message failed: Buffer full, dropping new message" in its
  `trace.log`, about every five minutes with a count): about 1300 a second with the floor trace on 2026-12-27, hourly means between 1100 and 2700 over ten days of server time before that (the server's own log, read on 2026-12-30; those lines are not in `results/`),
  and more than 2000 with the trace of one room (2026-12-28). For each dropped message
  the server writes an event and alarm records: 12 000 small writes and 11 MB a second to the disk, day and night, and the event log of the WHOLE server reached
  back less than two hours.
- *What it is now.* Every group goes out as a whole every 10 s, not on change, with at most 60 points per client and one group per client.
- *Measured on the server* on 2026-12-30 (`results/harness-trace.txt`, which carries no date itself). One room, 161 points on three clients: every point arrived in every round, no dropped message in 44 min, tests
  included. Eight rooms and the floor, 295 points on five clients: every point arrived, none dropped in 11 min. The interval alone was not enough: with all 161 points on one client
  about 1750 messages were still dropped every five minutes, always the same points, and five tests failed on values that never came.
- *Stalls and the backup, a property of this bench server.* The new form loses nothing to full buffers, but about once an hour the server sends nothing for 26 to 45 s, on nearly all points at once, and then
  every sample of that time. The cause was not found (nothing in its logs). And EBO's own **scheduled backup** locks the server while it copies the configuration: here every **Sunday at 03:00** (its `trace.log`, which writes UTC:
  "Scheduled backup requested", "Backing up configuration, locking transactions"), for 72, 98 and 112 s on the last three Sundays. In the last of them 80 s of samples never came (the cause by the times; not
  tried a second time). Look up the hour of the backup on your server (Backup and Restore, the backup rule) and run no test across it.
- **The bench was changed on 2026-12-31, after the traces kept until then had been searched for such holes.** *Before:* a test looked at the newest value at its arrival. During a stall it was blind for up to 47 s, and it took the end of the
  stall for the moment of the event. *Now:* every sample carries the server's own time stamp, and every round is judged in order with its own time, late or not (`trace_rows.py`); a delay counts from the round in which the program shows the
  write, not from when the test meant to write. *Unchanged:* the limit of 25 s (a round of 10 s and an observation of 15 s). If a group of points is without a complete round for longer than that in the time a test judges, the result is `NOT JUDGED`,
  neither passed nor failed: a hole can hide a fault as well as make one. One lost round is allowed, two are not.
- **The live results below are from the bench after the change (run 10, 2026-12-31, measured on the server).** All 30 tests were run; in the time each judges no group of points was without a complete round for more than 25 s. The results of run 9, from the bench before, are replaced: 29 of its
  30 tests had passed, `supply` was not judged (`results/supply-not-judged-1.txt`). Before that the bench ran on made-up traces (`trace_rows_test.py`) and on a made-up server (`test.py --live-sim`: floor, rooms and air handling unit in an offline interpreter, NOT EBO; `results/live-sim/`): all 30 tests pass there, without a stall and
  with stalls of 26 to 45 s every 433 to 1300 s (16 patterns). With 60 s of samples lost (from 200, 400, 700 or 1000 s on) every test that had the loss in the time it judges is `NOT JUDGED`, 52 of 120 runs; in the other 68 the loss lay outside it.
- *What it costs.* A test sees a value up to 10 s late. An interval below 10 s is refused by the server.
- *A floor deployed before the repair* still has the old harness: run `./set_trace.sh floor`, which deletes it and imports the new one. The event and disk load was not
  measured again; that it is gone follows from the dropped messages being gone.
- *Known fault: `deploy_add.sh` deletes only the first interface.* Before you add a room with it, delete `Floor1_IoT2` in WorkStation by hand (and `Floor1_IoT3`, if there is one); what the import
  does with the old one still there was not tried. `deploy.sh` and `set_trace.sh` delete the first two; a third one comes only with more than seven trace clients (420 points) and must always be deleted by hand.

**Repaired (2027-01-01), offline: an integral time of 0 gave the FASTEST integral.** A server gives `X/0` = `X` (7.1.1, measured), so with `Ti` at 0 the integral moved by gain x error in every cycle, as with 1 s. Now a time of 0, a negative one and one that is no number
stop the integral, and the P part works on. Offline (`ti_zero.py`, [results/ti-zero.txt](results/ti-zero.txt), all loops of this kind in the examples): with `Set/Ti` at 0 the version before swung between 0 and 100 %, heating and cooling; now the
valve is the P part of the error to 0.1 % and swings with the sensor only, 3.6 % and 3.2 %. Written back, it goes on without a jump. Not run on a server; the program compiles there.

### The valve loops: repaired, and measured on the server beside a plain law (2026-12-28)

**What was wrong.** Until 2026-12-27 a loop started each cycle from the final valve command. Everything that acted on the valve for one cycle, a limit
or the release rule, wiped out what the loop had found. In a room with a time constant of 30 min or more the valve swung between shut and nearly open
for good, and one wrong reading inside the sensor range left it far off.

**What it is now.** `u = G*e + I`, clamped 0..100, with an integral of its own (`Heat_I`, `Cool_I`). The integral follows the valve only for a named cause:
manual and sensor fault, for cooling also the condensation guard and a heating valve open for more than 120 s. The release rule (0.3 K past the set
value for 600 s), the opening rate (2 % per s) and the changeover wait (a shut valve opens only when the other has been shut for `Change_Wait`, 30 to 120 s) act on the valve
and leave the integral alone. After a restart both valves are shut for 20 s and the integrals start from 0.

**On the server.** Ten hours in real time on an Enterprise Server 7.1, three heating loops side by side, each with its own copy of the room model: this program, the one
before, and a plain PI law; once with the 300 s room and once with a 30 min room, outdoor 0 degC (`twin/`, `results/twin-server.txt`). Largest differences to the
plain law, lowest .. highest:

| 30 min room | This program, room | valve % | The program before, room | valve % |
|---|---|---|---|---|
| settled, nothing happens | 0.00 K | 77 to 82, the same | -1.64 .. +0.23 K | 0 to 100 for good |
| 10 K too high for 3 s | -0.06 .. +0.05 K | -57 .. +3 % off | -1.64 .. +0.25 K | 0 to 100 |
| 100 % by hand for 3 min | -0.03 .. +0.44 K | -74 .. +20 % off | -1.68 .. +0.30 K | 0 to 100 |
| outdoor +17 degC for 2 h | -0.20 .. +0.16 K | -14 .. +9 % off, at the end 20 to 25, the same | -1.45 .. +0.34 K | 20 to 25 |

How long this program's valve is off, from the trace (one row in 10 s):

- *After the 3 s of wrong reading* it is shut and opens again at 2 % per s: 57 to 59 % too far shut at first, less than 10 % after about 30 s, then up to 3 % (30 min room) or 8 % (300 s room) too far open. More than 1 %
  off for 12 min in the 30 min room, 4.5 min in the 300 s room.
- *After the 3 min by hand* it stays up to 20 % too far open for some minutes, while the plain law has gone back. In the 30 min room it then shuts, 10 min after the room has become too warm (the release rule, by the timing): 74 % too
  far shut, more than 10 % for about a minute. There it comes and goes by more than 1 % over 38 min.

In the 300 s room this program stays within -0.29 .. +0.70 K; the one before was up to 2.68 K too cold after 3 s of wrong reading.
Both valves were never open together. The record carries the date but no fingerprint of the program that ran; `Room.aut` was changed once since, on 2026-12-30 (the changeover wait became an operator value).

**The version of 2026-12-30 on the server**, 14 h on 2026-12-30 and 31 ([results/twin-server-20261230.txt](results/twin-server-20261230.txt), with the sha256 of `Room.aut`; the fingerprints in `results/` are of the files as they were loaded: with CRLF line ends, unless the record says LF; the file here has LF), the same three loops in rooms of 300 s (wait 30 s) and 30 min (wait 120 s). The rows above come out
the same within 0.01 K in the 30 min room. New is the change to cooling and back, 3000 W switched on for 2 h and off again: after the switch-off the room is at most 0.91 K colder than with the plain law in the 300 s room and 0.10 K in the 30 min room.
The server comparison of the wait is against the plain law only: the older program in that run is the one before 27 December, and the version before that one, with its fixed 120 s, was compared offline only.
**4 of its 16 rows are not judged**, because the trace has a hole there: "one reading 10 K too low" and "3000 W on", in both rooms. Offline they gave ([results/twin-offline-20261230.txt](results/twin-offline-20261230.txt)): 0.01 K and 0.85 K too warm at most in the 300 s room, 0.00 K and 0.11 K in the 30 min room.

**The present program on the server**, 14 h on 2027-01-01 beside the version before and a plain law, both programs with the same wait ([results/twin-server-20270101.txt](results/twin-server-20270101.txt)): the same three loops, no hole, all 16 rows judged.
The two programs do the same: the room never differs by more than 0.012 K, the valve by at most 0.3 %, except in 8 rounds of 10 s: 2 % in 7 of them and 14 % in one, where a release or a shut-off came earlier in one program than in the other ([results/twin-server-20270101-rounds.txt](results/twin-server-20270101-rounds.txt) lists them; `twin/judge.py --rounds trace.txt` made it, the trace itself is not shipped).
The two rows missing above, against the plain law: one reading 10 K too low, 0.01 K and 0.00 K; 3000 W on, 1.07 K and 0.12 K too warm at most (offline 0.85 and 0.11 K). The wrong readings at a take-over, which the new start was made for, are not in this run.

The ten hours of the first run above in the offline interpreter (`results/twin-offline.txt`) give the same room temperatures within 0.02 K. Cooling (but for the 3000 W of the 14 h run), sensor fault and restart were run offline only:

- `loop_events.py`: sun, heating to cooling and back, sensor fault and restart in rooms of 300 s to 24 h: 0 of 20 cases fail. With the program before 10 fail: 8 swing between shut and open for good
  (30 min and 1 h rooms), and 2 (300 s and 15 min rooms) only break the NEW rule that a changeover waits 120 s; they are no fault of that program.
- `slow_room.py`: settles like the plain law at 300 s to 2 h, heating and cooling. `wrong_value.py`: 4 of 120 cases more than 1 % off the plain law (1.3 % too far shut), 90 before.

**What it costs.**

- *The changeover wait.* A valve that is shut opens only when the other one has been shut for `Change_Wait` seconds, an operator value of every room, default 120 s, written from `change_wait` in
  `rooms.json`. A real change between heating and cooling comes later by that time. **Rule: time constant of the room / 10, not below 30 s, not above 120 s.** The rooms of this example have a model of 300 s, so they
  get 30 s. Largest difference of the room to a plain law without a wait, 3000 W switched on and off, warmer / colder in K (offline, `changeover.py`,
  [results/changeover.txt](results/changeover.txt)); the wait of the rule in bold:

  | Room | Program before 27 December | No wait | 15 s | 30 s | 60 s | 90 s | 120 s = the version before this one |
  |---|---|---|---|---|---|---|---|
  | 300 s | 0.56 / 0.44 | 0.11 / 0.12 | 0.52 / 0.40 | **1.32 / 0.89** | 2.89 / 1.89 | 4.37 / 2.87 | 5.74 / 3.82 |
  | 10 min | 0.62 / 0.48 | 0.02 / 0.04 | 0.09 / 0.10 | 0.23 / 0.19 | **0.57 / 0.45** | 1.09 / 0.81 | 1.82 / 1.27 |
  | 15 min | 0.67 / 0.47 | 0.01 / 0.02 | 0.04 / 0.04 | 0.09 / 0.08 | 0.26 / 0.19 | **0.50 / 0.35** | 0.76 / 0.55 |
  | 30 min | 2.10 / 1.70 (swung) | 0.00 / 0.03 | 0.00 / 0.03 | 0.00 / 0.03 | 0.02 / 0.03 | 0.07 / 0.05 | **0.12 / 0.09** |

  The version before this one (public from 30 December 2026) had a fixed wait of 120 s; run beside this one it gives the 120 s column in every row (column "fixed 120 s" of the record).
  *The price that stays:* a 300 s room with 30 s is still worse at a real change than with the program before 27 December, 1.32 K against 0.56 K.
  ***Worse than the version before this one: a reading 10 K too high that lasts longer than the shorter wait and up to 120 s.*** Worst case of all lengths tried, 120 s, heating at 0 °C outside, no such opening with the version before:

  | Room, wait | Cooling valve opens to | Room too cold by | Version before this one |
  |---|---|---|---|
  | **300 s, 30 s (the rooms of this example)** | **100 %** | **6.3 K** | 0 %, 3.5 K |
  | 10 min, 60 s | 100 % | 3.6 K | 0 %, 2.0 K |
  | 15 min, 90 s | 60 % | 2.5 K | 0 %, 1.4 K |
  | 30 min, 120 s | 0 % | 0.8 K | the same |

  In the 300 s room it begins above 30 s: 45 s open the valve to 30 % (2.4 K too cold against 1.5 K), 90 s to 100 % (4.8 against 2.7 K). From 130 s on both versions open the valve, and this one is at most 0.5 K colder.
  *Why 30 s all the same:* a real change between heating and cooling can come every day and costs 1.3 K in place of 5.7 K in the test above; the other case needs a sensor that is 10 K wrong for one or two minutes and then right again. Where that is the likelier one, write 120.
  *What a wait buys:* heating, and a reading 10 K too high opens the cooling valve only when it lasts longer than the wait. With 120 s: 120 s of it do nothing, 130 s open the valve to 20 %, 180 s to 82 % in the 300 s room and to
  100 % in the 15 min room. With 30 s: 30 s do nothing, 60 s open it to 60 % (300 s room 3.1 K too cold; 1.9 K with a wait of 60 s or more, because the heating valve shuts either way). The program before 27 December opened it to 100 % after
  2 s. With 30 s the heating valve of the model (60 s lag) is also still about 60 % of its way open when the cooling valve starts.
  *A spoiled value:* below 30 s, above 120 s or not a number counts as 120 s (`Ctrl/Wait_Used` shows the one in use). Without that check a written 0 or -1 takes the protection away, and 1E9 keeps the cooling valve shut
  for good (offline, `change_wait.py`, [results/change-wait.txt](results/change-wait.txt): 0 of 12 cases fail, without the check 9; not on a server).
- *The release delay.* A valve without demand may stay partly open for up to 10 min. With 0 or 2 min a fast room (150 and 300 s) never settled: each overshoot shut the valve.
- *After a sensor fault in a room that has become warm*: the program before shut the valve in the first cycle. Now the loop goes down from the fault position at its own pace: 30 % to
  0 in 7.4 min with the room 1 K above the set value (offline, [results/changeover.txt](results/changeover.txt), table 3), if the room was cold when the sensor failed.
- *After a restart* the integral starts from 0: up to 2.8 K too cold in the 300 s room, 1.4 K in a 1 h room, against a plain law that keeps its integral.

**The other tests.** The single-room tests have been run on the rebuilt program (`results/`, table under "Tests"). In the first minute after a start the heating valve reached 40 %,
the opening rate allows 44 % (`results/startup-rebuilt.txt`, one room). The floor tests ran on it as well, with all eight rooms (table under "Floor").

**Repaired (2027-01-01), offline: a valve loop started from ONE temperature reading.** If exactly that reading was wrong, the loop started from a wrong place. Now a sensor fault ends with the third good reading in a row (`Ctrl/T_Good_N`), the loop waits for that with its valve
where it stands, and its start error is that of the middle one of these three (`Ctrl/T_Mid`). Nothing read before the fault takes part. The release rule judges the middle one too: before, one wrong reading began its 10 min anew. What is held through a fault is the middle one of the last three, not the last one.

- *Measured offline* (`loop_starts.py`, [results/loop-starts.txt](results/loop-starts.txt)): all loops of this example and of `../apartments`, one wrong reading before, at or after the take-over, both signs, after a short and a long sensor loss, from hand, at a start, each beside a plain PI
  law and the version before. 480 cases: in 12 the valve is more than 2 % further off than with the plain law or than the same reading costs at any other time, all 12 in this
  example from hand to automatic; with the version before in 81, by up to 61 %, 12 min and 2.5 K.
- *What is left.* From hand to automatic one reading that shuts the valve still costs the opening rate of 2 % per s, as it does at any other time: the valve up to 56 % off for up to 2.5 min in heating, 37 % and up to 9 min in cooling, the room up to 0.2 and 0.7 K. **Here this program is slower than the version before:** the valve is off by as much, but longer. Worst case, cooling, the 2nd reading 10 K too low: 522 s against 480 s; the largest difference, the 4th reading 10 K too low: 513 s against 464 s; heating, the 2nd reading 3 K too high: 141 s against 126 s.
- **Still a known property: the last reading before a sensor fault.** A failing sensor often gives a wild value just before it leaves its range. The loop acts on it in that one second. Offline, outdoor -15 degC, valve at 100 %, last reading 10 K too high: the valve shuts and
  opens again at 2 % per s. With a long outage that lasts 4 s, then `HV_FaultPos` ends it; when the sensor is back after 3 s the valve is more than 1 % off for 49 s and the room up to 0.9 K too cold (the version before: 52 s, 1.0 K).
- *Two wrong readings* out of the first three still count as real (`python3 wrong_start.py`, table in `results/wrong-start.txt`): from hand, two readings 10 K too high, 32 % off for 50 s (the version before: 28 %, 48 s).
- *The price:* after a fault the loop begins two seconds later.
- These cases have not run on a server. What has, is the program beside the version before in 14 h of other events: the same to 0.012 K in the room ("The present program on the server", above). The single-room and floor results below are those of the version before.

**Known properties, by reading, not measured: what manual heating and a valve fault do not do.**

- *Manual heating (`HV_Man`) goes before everything on the heating side*: before the fault position of a broken temperature sensor, before the release rule and before the 20 s
  start hold. It has no time limit, unlike the mode override: a forgotten 100 % stays until somebody sets -1.
- *There is no high limit of the room temperature.* Nothing shuts the heating valve in a room that is too hot when it is in manual; the temperature alarm comes only in occupied and standby mode.
- *A valve fault (`HV_Fault`, `CV_Fault`) only raises an alarm.* The command stays as it is, and the valve on the other side is not held back.
- Manual cooling (`CV_Man`) does not go past the interlock and the condensation guard: both act after it.

| File | What |
|---|---|
| `rooms.json` | the floor: schedule and holidays, AHU hooks, model environment, default bindings, one entry per room (name, label, size, seats, area, airflow limits `q_max` / `q_occ` / `q_stby` / `q_unocc`, `change_wait` in s, `plan` rectangle, bindings that differ) |
| `make_room.py` -> `Room.aut`, `RoomSim.aut`, `room_io.json` | the room control program and the room's plant model |
| `make_floor.py [--only CR103]` -> `Floor.aut`, `Floor-objs.xml`, `floor.json`, `floor_io.json` | floor program (aggregates, schedule override, AHU request, pressure reset), schedules and holiday calendar, every binding as data |
| `roomlib.py` | helpers over the skill's `aut.py`: checked expressions, timers whose times are operator values, lags with a start value |
| `make_iot.py` -> `Floor1-iot.xml`, `RoomLogs.xml`, `iot.json` | the MQTT test harness (commands in, trace out, at most 60 points per client) and the room's trend logs |
| `make_hmi.py` -> `Plan.tgml`, `Popup.tgml`, `plan_binds.json`, `popup_binds.json` | floor plan page and the room pop-up (`HMI_NOTES.md`) |
| `clone.py`, `make_binds.py`, `keep_values.py` | copy the template room per entry; all bindings for `ebox.py bind`; carry operator values over a reload |
| `deploy.sh [--only CR103]`, `deploy_add.sh CR109` | the whole floor onto a server; add rooms to a running floor without touching the others |
| `wrong_value.py` | offline check of the two valve loops with a wrong temperature inside the sensor range |
| `slow_room.py` | offline check of the two valve loops in rooms slower than the model, after manual, standby and a restart |
| `loop_events.py` | offline check of both valve loops through real events beside a plain law |
| `twin/` | the server run beside a plain law and an older program: `make_twin.py` (its head says how to load it), `run.ps1` (trace), `judge.py` |
| `wrong_start.py` | offline check of the PI loops of this and the neighbouring examples with one and more wrong readings at the release |
| `loop_starts.py`, `ti_zero.py` | offline checks beside the version before: one wrong reading around every take-over, beside a plain law too; an integral time of 0, negative or no number |
| `trace_rows.py`, `trace_rows_test.py` | the trace as rounds with their own time, holes, late samples; the check of it on made-up traces |
| `open_inputs.py` | which program inputs no binding feeds, and what a value written there does (offline) |
| `trace_holes.py`, `trace_holes_test.py` | the search for holes in a trace without time stamps (the results of run 9) |
| `benchlib.py`, `test.py`, `set_trace.sh` | scripted tests (results in `results/`); `set_trace.sh` switches the harness trace between one room and the floor |

## Build, deploy and run the tests

What it needs: an EBO 7.1 Enterprise Server and WorkStation that the `ebo-workstation` skill can drive (its
`ebo.sh` and `ebox.py`, looked up at `../../scripts`), the AHU01 example deployed
first (`../ahu01`), and a Mosquitto broker on the EBO machine with the server's MQTT interface for the test
harness. The server path comes from `EBO_SERVER_PATH` (default `/Server 1`); the floor is `Floor1` below it.

1. Edit `rooms.json` if needed (rooms, airflow limits, plan rectangles, bindings).
2. `./deploy.sh` builds and loads the whole floor: it runs the generators (`make_room.py`, `make_floor.py`,
   `make_iot.py`, `make_hmi.py`), deletes and recreates `Floor1`, makes the first room through the Function Block
   editor, exports it as the template, copies it per room (`clone.py`), writes every binding into one export
   (`make_binds.py`, `ebox.py bind`), imports it, binds AHU01's inputs to the floor and imports the MQTT harness.
   `./deploy.sh --only CR103` builds a floor of that one room (test a room alone before copying it). `deploy.sh`
   replaces the floor; on a running floor use `./deploy_add.sh <room>` (see "Bindings").
3. Floor tests: the harness carries the floor trace after a deploy. `./test.py startup` first (it reads each room's
   record of its first minute), then `./test.py floor` for the floor set.
4. Single-room tests: `./set_trace.sh CR103` (that room's full trace), then `./test.py --room CR103` for the whole
   set or `./test.py --room CR103 alarms seq` for some. `./set_trace.sh floor` switches back.
5. Each test writes `results/<test>.txt` and prints PASS / FAIL per check; it restores what it changed.

On this bench `deploy.sh` stopped at the import of the bound floor ("Unrecognized error") in both of the last
builds; the floor was on the server afterwards and the
steps after it (AHU01 bindings, harness) were run separately. So the script has not
run end to end on these two builds.

## How it is built on EBO

- **One room = one folder** `Floor1/<room>` holding program `Room`, program `Sim` (the model), graphic `Popup` and
  folder `Logs` (trend logs of T and CO2, a chart). The first room is made the normal way (programs loaded through
  the Function Block editor and compiled), exported in Special mode as the template, and `clone.py` writes one copy
  per room with its own airflow limits and area. The copies share the compiled program: no copy-paste of logic, and
  a change to the room is one regenerate and one deploy. Inside a room everything is bound relative to the folder,
  so the copies keep their own wiring; the bindings to the outside (AHU, schedule, floor) come from `floor.json`.
- **Alarms** are ALARM blocks in the program: the server makes the alarm objects below `Room/Alarms` by itself.
- **Operator values** are public, writable, backed-up parameters (PVR, flag 7) of the program, changed in
  WorkStation, on the pop-up or by the test harness.

## The room program (`Room`)

Modules: `Inputs` (T, RH, CO2, their status inputs `T_St`, `RH_St`, `CO2_St`, Flow, Damper, T_Sup, P_Duct, PIR,
Sched, AHU_Run, HV_Fault, CV_Fault), `Meas` (public copies of the measurements for readers outside), `Set`
(operator values), `Ctrl`, `Air`, `Alarms`, `Outputs` (VAV_SP, HV, CV).

- **Mode**: `Occ` = PIR held by an off-delay (`PIR_Delay` 900 s); occupied (1) while held, standby (2) while the
  building schedule says in use, unoccupied (3) otherwise. A PIR outside the schedule gives the occupied mode too.
  Operator override `Mode_Ovr`: only 1, 2, 3 are taken (`Ovr_Valid`), any other value is auto; it expires after
  `Ovr_Time` (4 h, 0 = never), counted by the program's own timer `Ovr_T`; `Ovr_Active` shows it. `Mode_Occ`
  (mode 1, by PIR or forced) is the room's AHU request.
- **Set values** heating / cooling: occupied 21 / 24, standby 19 / 26, unoccupied 16 / 28 degC; offset +-3 K
  (limited), not in unoccupied; the cooling set value stays 1 K above the heating one.
- **Sensor fault**: a value is faulted (`T_Bad`, `RH_Bad`, `CO2_Bad`) only when its status input is
  bad, or it is out of the physical range (T 5..50 degC, RH 1..100 %RH, CO2 200..5000 ppm: 0 is outside, because
  an input reads 0 before its binding is live), for 5 s (`<q>_Raw_Bad` -> on-delay). The range checks are written
  `!((A>=lo)&(A<=hi))`, so a not-a-number reading (every comparison false) counts as out of range. `T_OK`,
  `CO2_OK`, `RH_OK` say whether the room counts in the floor aggregates (not faulted and not raw-bad). The loops
  see `T_Good` from the first cycle a reading is bad (before the 5 s debounce ends): the middle one of the last three good temperatures.
- **Flat-line warning** (not a fault): `<q>_Flat` when the value has stayed within one sensor
  resolution (`Flat_Band_T` 0.1 K, `Flat_Band_RH` 0.1 %RH, `Flat_Band_CO2` 1 ppm) for `Flat_Time` (8 h) of
  **occupied** time; the timer counts only in mode 1, the reference is held while the value stays in the band, a
  move takes a new reference and clears it. `Flat_Warn` = any of the three. No safe position, no fallback, still
  counted, not a rogue zone.
- **Two valve loops as expressions**, not PIDA blocks: `u = G*e + I` with an integral of their own each (section "The valve loops" above). **Bumpless
  after a temperature fault**: while the reading is held `T_Good` is held and the integral follows the fault position; when three
  good readings in a row have come it is set once more with the middle one of them, so the valve goes on from where it stands. (A PIDA version flickered and jumped on a spike on the bench; see
  `results/*-run3-pida.txt`.)
- **Start hold**: for the first 20 s after a deploy or a restart (`Up_T`, counted by the program) both automatic
  valves are shut: no fault position and no step while the inputs come alive. The program records its own first
  minute (`Start_HV_Max`, `Start_CV_Max`, `Start_E_Max`). Why: on build deploy-10 (T range 0..50, no start hold)
  an Enterprise Server restart gave heating 100 % in all 8 rooms in the first minute, because T read 0 before the
  bindings were live and 0 was inside the range. After the same kind of restart on build deploy-11 (2026-12-11)
  every room recorded heating max 0.0 % and cooling max 0.0 % in its first minute
  (`results/startup-after-restart.txt`).
  **What proves the restart** (added 2027-01-01): that record alone does not. It shows that every room's program had started 178 to 196 s
  before it was read, and a deploy does that too. The server's own log does (`results/startup-server-log.txt`): down at 07:47:16, running again
  at 07:47:40, the last import three and a half hours earlier; by its file time the record was written at 07:51 on that clock. The record of the first restart, which
  failed, lies beside it (`results/startup-before-start-hold.txt`: heating 100 % in all 8 rooms). `test.py startup` itself does not check
  what started the program: after a restart read the server's log as well.
- **Release rule**: an automatic valve whose loop has no demand shuts: heating is 0 when `T_Good` has been more than 0.3 K above `H_SP` for 600 s, cooling
  is 0 when it has been more than 0.3 K below `C_SP` for 600 s (`Heat_Release`, `Cool_Release`). The integral is not touched by it. (A
  first version cut at the middle of the dead band; the cooling loop then opened below its set value,
  `results/seq-run4.txt`.)
- **Interlock on the final commands**: the operator level (`HV_Man` / `CV_Man`, any negative value = auto) comes first, then
  `CV_Cmd` is 0 while `HV_Cmd` is above 0.5 % (heating wins: frost side), while `Cond_Risk` is on, or while the
  temperature is faulted (heating then at `HV_FaultPos` 30 %). `Interlock` shows a wanted cooling (`Cool_Want`) refused by an
  open heating valve or by the real dew guard; a refusal by a T / RH fault is the fault state and is not marked
  as interlock; `Both_Open_Latch` latches if both final commands are ever above 0.5 % in one cycle (`Latch_Reset`
  clears it); `Valve_Manual` shows a valve in manual. "Open" is above 0.5 % everywhere.
- **Condensation guard**: dew point (Magnus, `Dew_Point`) within 2 K of the chilled water `CHW_T` (15 degC)
  (`Dew_Near`, off again at 2.5 K: 0.5 K hysteresis), 60 s on and off (`Dew_On`, `Dew_Off`, `Dew_Guard`);
  `Cond_Risk` = guard or `T_Bad` or `RH_Bad` (fails to the safe side, without the 60 s once the fault is
  declared). Alarm `Alm_Cond` from `Cond_Alarm`: only while the real guard holds back a wanted cooling (`Cool_Want`:
  the operator's manual cooling open, or in auto the room above its cooling set value) and T and RH are good; the
  guard alone is an indication.
- **Airflow**: `VAV_Cmd` = the mode minimum `Q_Min` plus the span to `Q_Max` times the largest of CO2 demand
  `F_CO2` (ramp from `CO2_SP` 800 to `CO2_Lim_Used`, the limit kept at least 50 ppm above the set value), cooling
  assist `F_Cool` (cooling valve 80 .. 100 %) and RH demand `F_RH` (`RH_Lim` 60 .. 70 %RH), limited 0..1
  (`Demand`). A faulted CO2 or RH sensor sets its own demand to half the span while occupied and to 0 otherwise (the
  other demands still count). A crowded room
  at or above the CO2 limit is not a fault: maximum airflow and the alarm.
- **Alarms** (priority 1 fault, 2 comfort): CO2 high (`CO2_Above`: above 1200 ppm, back below 1150, never while
  `CO2_Bad`; `CO2_High` after `CO2_Alm_Delay` 10 min, timer `CO2_High_T`); temperature deviation (`Temp_Dev`: 2 K
  outside the set values of the mode in force, not unoccupied, held off `Mode_Hold` 60 min after a mode change
  (`Since_Mode`), 15 min delay); sensor fault (`Sens_Fault`, 30 s); airflow deviation (`Flow_Dev`: 20 % or 10 l/s,
  5 min, only while `AHU_Settled` = AHU running and duct above `P_Duct_Min` 30 Pa for 5 min); heating / cooling
  valve fault placeholders; condensation (`Cond_Alarm`, above); link fault (`Link_Fault`: airflow, damper, supply
  air or duct pressure out of range, after `Sens_Alm_Delay`, priority 1). `Temp_Dev` is blocked while `T_Bad`,
  `Flow_Dev` while the airflow reading is bad, `AHU_Settled` while the duct pressure reading is bad. `Rogue`:
  damper above 95 % for `Rogue_Time` 30 min (`Damper_Pinned`, not while the damper reading is bad) with the
  airflow alarm, or a sensor fault (not a flat-line warning), or a bad airflow or damper reading. `Any_Alarm` for the floor.

## The room model (`Sim`)

Heat balance per room (outdoor losses 2 W/K per m2, people 100 W, light 10 W/m2 while in, radiator 60 W/m2 and
cooling 80 W/m2 at 100 %, supply air at AHU01's temperature), first order with 300 s (shortened so a test takes
minutes); CO2 from people diluted by the airflow; the VAV box passes 1.25 `Q_Max` fully open at 80 Pa, square root
of the duct pressure. **Humidity follows the moisture content**: `RH_20` is the RH the room's moisture (base +
people / airflow + test moisture) would give at 20 degC; the room's RH is `RH_20` times the Magnus ratio of the
saturation pressures at 20 degC and at the room temperature. A room that warms keeps its dew point and its RH
falls. Sensors carry a slow dither (0.1 K, 0.5 %RH, 5 ppm). Test inputs in `Sim/Test`: `People`, `Gain_W`,
`RH_Add`, `Link_Broken` (damper and airflow read -1), `T_Broken` (-40 degC), `Freeze` (flat line), `Spike` (-40 degC while on), `VAV_Fail`, and a bad status
per sensor `T_StBad`, `RH_StBad`, `CO2_StBad` (to `Model/<q>_St`, bound to the room's status inputs).

## The floor program (`Floor`) and AHU01

- **Aggregates**: average, lowest, highest of T, CO2, RH over the rooms whose `<q>_OK` is 1 only, with the count
  (`N_T` of `N_Rooms`); occupied rooms, rooms in alarm, rogue zones, total airflow measured and set (sums of the
  rooms), most open damper (all, and `Damper_Max_Used` without rogue zones), mean damper opening. With no good
  room the program holds 0 and the floor card shows "no value" (it reads the count).
- **Schedule**: `Schedules/Building` (Mon-Fri 07:00-18:00) with an exception "Holidays closed" that references the
  calendar `Schedules/Holidays` (New Year, May Day, 24-26 Dec as a range, every year). `Sched_Ovr` 0 auto, 1 in
  use, 2 closed -> `Sched_Eff`. The schedule runs on the server's own clock and time zone.
- **AHU request**: `Sched_Eff`, or any room in occupied mode (PIR or forced) plus a run-on `Run_On` 15 min after the
  last one (`Occ_RunOn`); `After_Hours` while only the rooms ask. With the 15 min PIR hold, the AHU runs on up to
  30 min after the last person leaves (on purpose: 15 min hold + 15 min run-on).
- **Duct pressure reset**, trim and respond: every `Step_T` 120 s the most open damper (rogue zones left out)
  above 90 % -> +4 Pa, below 70 % -> -2 Pa, else hold; never more than 4 Pa a step (`Step`); 50 .. 150 Pa
  (`P_Reset_SP`); held while the AHU is stopped and for `Settle_T` 5 min after its start (`Reset_Hold`); held
  when every zone is rogue (`All_Rogue`).
- **AHU01** got two inputs (`FAN/Supply_Pressure_Ext`, `FAN/Pressure_Reset_En`) and its model one
  (`SIM/IN/Floor_Damper`, bound to `Floor/Agg/Damper_Avg`): the floor's mean damper opening scales the supply
  duct's resistance (factor 1.3 all shut .. 0.7 all open; unbound or 0 = the fitted duct, factor 1), so open
  dampers lower the duct pressure at the same fan speed. Its time program input is bound to the floor's
  `AHU_Request`. What this does not do: see "Deviations", total airflow.

## Bindings

Per room in `rooms.json` over `defaults.bindings`: `sim` = the room's own model point, `none` = unbound,
`floor` = the floor's effective schedule, `ahu:t_sup` / `ahu:p_duct` / `ahu:run` = AHU01's supply air, duct
pressure, run state, or any absolute path (a live sensor). T, RH and CO2 each bring a status input (`T_St`,
`RH_St`, `CO2_St`). `make_floor.py` writes the list into `floor.json`; `make_binds.py` adds the pages;
`ebox.py bind` writes them into one Special export.

**Add a room**: an entry in `rooms.json` (with a `plan` rectangle), then `./deploy_add.sh CR109`: the new room is
copied from an existing one and bound, the floor program is reloaded with its operator values carried over
(`keep_values.py`) and its bindings written again, the plan and the harness are renewed. The other rooms, their
set values, override states and trend history are not touched. Up to 10 rooms per floor. `deploy.sh` replaces
the whole floor and is not for a running floor. Not tested: see "Deviations", added room and restart.

## Pages

Floor plan (`Floor1/Plan`), taken 2026-12-11:

![Floor plan](img/plan.png)

The shared room pop-up, two rooms of different size (the airflow bar runs to each room's own maximum); the second
one with a forced mode, an interlock acting, a sensor fault and a rogue zone, taken 2026-12-11:

![Room pop-up, CR102](img/popup-CR102.png)

![Room pop-up with marks, CR105](img/popup-CR105-marks.png)

Page details and what is new in TGML: `HMI_NOTES.md`.

## Tests

`./test.py [--room CR103] <test ...>` (single room, default CR103; no name = the single-room set) and
`./test.py floor` (the floor set, every room of the deployed floor). Each test sets its own stage with `base()` /
`base_floor()`: every test value at its default, the schedule forced in use (the bench clock sits on a weekend),
the room emptied, AHU01's panel Reset pressed (clears its latches). It drives the model over the MQTT harness, judges pass / fail from the
trace and ends with `restore()` / `restore_floor()` (`startup` only reads the rooms' own first-minute records). Results: `results/<test>.txt`.
The result files and run logs named below are in `results/`.

### Scaled times and restore

Long tests run with scaled times; the program's own defaults stay as stated above, and every test writes them
back at its end (one exception: the schedule override stays at 1 = in use, because the bench clock sits on a
weekend; the program's default is 0 = auto):

- `CROWDED_S` (environment, default 1800 s): how long `crowded` holds three times the seats; the requirement is 2 h
  (`CROWDED_S=7200` runs it).
- `GUARD_S` (default 600 s): how long `guard_release` holds the guard on; this is the required 10 min.
- `ILK_S` (default 180 s): how long `interlock_hold` watches the mark.
- `STEADY_S` (default 600 s): how long `steady` keeps the values standing still in standby, five times the bench
  `Flat_Time`; the requirement is 2 h.
- `Flat_Time` 120 s on the bench (`flat`, `steady`; default 8 h of occupied time).
- Other operator times set by single tests: `PIR_Delay` 1 s while a test runs (set by `base()` so the room
  empties at once; 900 written back at the end) and 60 s (`standby`), `CO2_Alm_Delay` 240 s (`alarms`)
  and 120 s (`crowded`; 600), `Sens_Alm_Delay` 120 s (`alarms`) and 240 s (`link`; 30), `Ovr_Time` 60 s
  (`override_enum`; 14400), `Run_On` 120 s (`night`) and 60 s (`inhibits`; 900), `Flow_Alm_Delay` 120 s
  (`inhibits`) and 30 s (`rogue`; 300), `Rogue_Time` 180 s (`rogue`; 1800), `Mode_Hold` 120 s and
  `Temp_Alm_Delay` 120 s (`inhibits`; 3600 and 900), `Step_T` 20 s and `Settle_T` 30 s (`reset`; 120 and 300).
  The room model's time constants are 300 s (room temperature, CO2, moisture); valves lag 60 s, airflow 20 s. A real
  room can be much slower, so the valve loops were also run with a 30 min room (above).

**Delays are tested loosely** (a delay exists and roughly fits; no timing precision is claimed). `delay_proof`
counts wall time from its call (the condition was just set or just seen; in `inhibits` the temperature proof starts at the end of the hold-off): no alarm in the first half of the delay, the alarm
seen absent at least once after a quarter of it (a delay of zero fails this), and the alarm present within the
delay + 120 s. Used for CO2 high (`alarms`, 240 s), sensor fault (`alarms`, 120 s), link fault (`link`, 240 s),
airflow and temperature deviation (`inhibits`, 120 s each) and the damper-pinned time of the rogue zone (`rogue`,
180 s). The program's own delay timer is printed next to each read for the reader only: its value in the trace
can stand still for up to two minutes while the program counts on (`results/run-7-analysis.md`), so it is not
judged. **The rule of `rogue` was changed after two misses on the server (2026-12-30 and 31), both faults of the test.** First miss: it began at a duct pressure of 84 Pa, where the
model's damper does not stay over 95 % (`results/rogue-miss-1.txt`); it now holds 50 Pa first. Second miss: its clock began at the command, and the CO2 needs about 130 s to open the damper, so the alarm
came 310 s after it by the trace (seen at 320 s) with a limit of 300 s (`results/rogue-miss-2.txt`). Now the clock starts when the damper is above 95 %, and the samples of 10 s from there to the alarm
are counted in the trace: 17 to 20 for the 180 s set. The second miss had 18. In the program an alarm is `condition & (timer >= delay)` in one cycle, the timer counting the measured
cycle time.

**"No step" is tested against the opening rate** (`ramp_check`: `guard_release`, `manual_auto`): the valve may rise by at most 24 % from one sample to the next, which is the opening rate of 2 % per s over 10 s with 10 % and one program cycle on top. The place of a sample in the
trace is its time, not its arrival, and the number of samples is checked, so none is missing or doubled. The rule refuses a step of 40 % and an opening rate of 3 % per s.
**What it does not promise:** after manual the valve goes on from the manual value without a step only as long as that value is above the proportional part. The integral does not go below 0, so from a lower manual value the valve climbs to the proportional part at the
opening rate (10 % manual, then 16, 36, 56 and 68 % in steps of 10 s, in `results/manual_auto.txt`).

**Alarm objects are judged by their state**: 0 normal, 1 alarm, 2 acknowledged, 3 reset (cause gone, not
acknowledged), 4 disabled, 5 fault. Active = 1 or 2. (Run 6 failed `alarms` on `Alm_Cond` = 3, left unacknowledged
by `cond_alarm` earlier in the run, with the program's `Cond_Alarm` at 0: a test bug, fixed.)

**Every test restores and reads back its values**: `restore()` writes every key of `BASE_ROOM` and `BASE_FLOOR`
back and waits until every one of them reads back equal (sent once more if the read-back has not come after
90 s; a failed read-back fails the test). `restore_floor()` writes the same for every room and waits up to 120 s (no second send), reading back the short
list the floor trace carries (`Mode_Ovr`, `PIR_Delay`, `Flow_Alm_Delay`, `People`, `T_Broken`, `VAV_Fail`) plus
`Step_T` and `Settle_T`; `rogue` reads `Rogue_Time` back; `supply` reads AHU01's set values back.

### Single room (`--room CR103`)

Results from run 10, 2026-12-31, room CR103 of the deployed floor of eight rooms; the room program on the server is the one of run 9, which was compared with `Room.aut` here (same blocks and parameters). Every sample carries the server's time, and in the time
each test judges no group of points was without a complete round for more than 25 s. **All 21 pass, at the first try.** Per test the file in `results/`.

- `spike`: the test does not check that its 3 s pulse arrived, and a value read every 10 s can miss it. In run 10 it arrived: one round of the raw trace has the room temperature at -40 (read in the trace afterwards, not a check of the test).
- `guard_release` and `manual_auto` failed in the first pass of run 9 and passed in the second. Both faults were in the test: the server samples every 10 s but may send late and in bunches (four samples within 5 s), so a valve that opened by 20 % per sample
  looked four times too fast when judged by arrival; and `manual_auto` took its manual value before the room had settled.
- Run 8 (2026-12-28), on the program before the changeover wait became an operator value, had 15 of these tests pass under a trace that lost messages. It is replaced and its results are no longer in the table.

Runs 6 and 7 (`results/run-room-6.log`, `results/run-room-7.log`, 2026-12-10) were made on the program before (build deploy-10). Build deploy-11 is deploy-10
plus sensor ranges T 5..50 degC, RH 1..100 %RH, CO2 200..5000 ppm and the 20 s start hold; deploy-12 is deploy-11 with one floor signal renamed
(`Reset_Hold`) and the pop-up's dew point shown as `--` while the room's temperature or humidity is bad. Runs before run 9 used these builds.

**Can each test fail on its own fault? Not proven for any row of this table.** No fault was planted in these programs to see the test catch it. In `../apartments` that was done for ten tests, and one of them could not fail on its own fault.

**Read again on 2026-12-31 with a reader that refuses such answers: all 30 tests pass** (run 10, on the server, same program, same limits). Every call into the server machine carried a number that its answer had to begin with. 196 answers of other calls were refused, 64 in the floor tests and 132 in the room tests;
each stands in the result file of the test it fell into. The paragraph below is about run 9 and earlier and is kept as history.

**Known weakness of the live results up to run 9 (found 2026-12-31): they were read over a path that can give an old answer.** The bench read the server machine through its hypervisor's agent, and that path sometimes hands out the answer of an EARLIER call, without an error. Measured on 2026-12-31 on the same machine, with a number in every call: 7 foreign answers in 250 calls. How often it happened on the days of these tests is not known.
*What it could have done (by reading):* the bench took the newest value of each point from an answer and had no time beside it, so an older full reading would have counted as the present one. A check that waits for a state could then pass on an old reading in which that state stood; a check that a state holds in every sample could fail for nothing. The only guard was a check for short answers. The programs are not concerned, only the proof. No test was found wrong; none had been rerun yet with a reader that refuses such answers. **Take "pass" in results up to run 9 as "passed, read without this protection".** The offline results are not concerned.
On the EBO machine itself, where the published `scripts/ebo.sh` runs, PowerShell is started directly and this path is not used.

| Test | What it proves | Result |
|---|---|---|
| `unocc` | schedule closed, room empty: mode 3, set values 16 / 28, airflow set value = `q_unocc`, room settles and holds 16 +- 0.5 degC for 60 s | pass (run 10, 2026-12-31) |
| `occ` | 4 people: PIR -> mode 1 within 40 s, set values 21 / 24, airflow set value at least `q_occ`, measured airflow follows | pass (run 10, 2026-12-31) |
| `co2` | seats-full room: CO2 above 820, airflow set value above the minimum, the last 90 s of a 180 s window between 800 and 1000 ppm with the damper below fully open | pass (run 10, 2026-12-31) |
| `seq` | heating > 20 % -> dead band (both < 1 %) -> cooling > 20 % -> dead band -> heating > 20 %; `Both_Open_Latch` (reset at the start) still 0 at the end | pass (run 10, 2026-12-31) |
| `standby` | `PIR_Delay` 60 s: still occupied 35 s after the PIR goes off, standby between 55 and 120 s, set values 19 / 26 | pass (run 10, 2026-12-31) |
| `alarms` | CO2 above 1200 with `CO2_Alm_Delay` 240 s: `CO2_High` by `delay_proof`, alarm object active, clears when the room empties; T broken: `T_Bad` within 40 s, heating 30 % and cooling 0, sensor alarm by `delay_proof` (`Sens_Alm_Delay` 120 s), `Alm_Sensor` active and no condensation alarm on top (`Cond_Alarm` 0, `Alm_Cond` not active); room driven 1 K above its heating set value, fault cleared: heating at or below the fault position at once and shut within 660 s (release rule) | pass (run 10, 2026-12-31): CO2 alarm absent for the first half of 240 s, first seen 240 s after the condition; sensor alarm first seen at 110 s of 120 s (the condition is there up to one trace round before the test sees it) |
| `override_interlock` | operator heating 60 % and cooling 60 %: heating 60, cooling 0, `Interlock` 1; heating forced to 0: the operator's cooling 60 goes through; latch 0 | pass (run 10, 2026-12-31) |
| `override_enum` | `Mode_Ovr` 7: `Ovr_Valid` 0, mode stays auto; 3 is taken; with `Ovr_Time` 60 s it expires 50..100 s after `Ovr_T` started, back to auto (standby) | pass (run 10, 2026-12-31) |
| `crowded` | 3 x seats: maximum airflow, CO2-high alarm, then held `CROWDED_S` with max airflow, alarm on, `CO2_Bad` 0, `CO2_OK` 1 in every sample | pass (run 10, 2026-12-31) |
| `flat` | occupied, `Flat_Time` 120 s: a dithering sensor gives no warning (150 s); standing still: no warning 90 s in, `CO2_Flat` and `T_Flat` 110..220 s after; then for 60 s no `T_Bad` / `CO2_Bad`, `T_OK` / `CO2_OK` 1, no sensor alarm, airflow within 2 of its value before; released: clears | pass (run 10, 2026-12-31) |
| `steady` | standby, values standing still, `Flat_Time` 120 s, for `STEADY_S`: `Flat_Warn` 0, `Sensor_Bad` 0, `T_OK` 1 in every sample | pass (run 10, 2026-12-31) |
| `status` | occupied; per sensor CO2, RH, T a bad status for 10 s: `<q>_Bad` 1 and `<q>_OK` 0; CO2 or RH: airflow set value = `q_occ` + half the span; T: heating 30 %, cooling 0; status good: clears | pass (run 10, 2026-12-31) |
| `spike` | heating in control and settled; 3 s of -40 degC: for 60 s heating within 2 % of its own trend before the spike, `T_Bad` 0, `T_Good` within 0.5 K of its value before. Out of range only: wrong values inside the range are in `wrong_value.py` | pass (run 10, 2026-12-31) |
| `condensation` | dry (`CHW_T` 25), heating forced 0: operator cooling 50 % goes through; humid (`CHW_T` 8, `RH_Add` 45): `Cond_Risk` 1, cooling 0 although the operator asks 50, `Alm_Cond`, dew point above 6 | pass (run 10, 2026-12-31) |
| `demands` | offset +2 K -> 23 / 26; +5 K limited to +3 (24); heating 0, cooling 90 % -> airflow `q_occ` + half the span (cooling assist); RH above 62 % -> `F_RH` above 0.15 | pass (run 10, 2026-12-31) |
| `guard_release` | room hot (outdoor 35, extra gain 20 W/m2), cooling in control; guard tripped with chilled water 8 degC and a moist room (`RH_Add` 45): cooling 0, room above `C_SP` and below 45 degC, `Interlock` shown, for `GUARD_S`; guard released with chilled water 40 degC: over 240 s every rise within the opening rate (`ramp_check`, from 0), and it does open (above 5 %) | pass (run 10, 2026-12-31): 0 -> 14, 34, 54, 74, 94, 100 %, one sample every 10 s, no rise above the opening rate |
| `manual_auto` | heating in control and settled; manual at its present value for 120 s; back to auto: over 120 s every rise within the opening rate (`ramp_check`) and no change above 5 % between two samples; then manual 10 %, far below, and back: every rise within the opening rate, and it does open | pass (run 10, 2026-12-31): 72 % in manual, then slowly down, largest change between two samples 0.6 %; from 10 % up to 85 % within the opening rate |
| `inhibits` | airflow alarm (`Flow_Alm_Delay` 120): `delay_proof`; AHU stopped: none for 120 s; AHU restarted: none in the first 250 s; `AHU_Settled` (run + duct pressure above its minimum for 300 s) not before 280 s after the start, then the alarm by `delay_proof`. Temperature alarm (`Mode_Hold` 120, delay 120): cold room switched 3 -> 1: none for 110 s, then `delay_proof`, raised >= 230 s after the mode change | pass (run 10, 2026-12-31): AHU stopped: no alarm; settled 650 s after the start, no alarm in its first 250 s; temperature alarm 240 to 246 s after the mode change |
| `link` | `Link_Broken` makes damper feedback and airflow read -1 (out of range): `Link_Bad` within 60 s; link alarm by `delay_proof` (`Sens_Alm_Delay` 240 s); meanwhile the room is a rogue zone, no airflow or pinned-damper judgement, `Alm_Link` active; link back: clears | pass (run 10, 2026-12-31) |
| `cond_alarm` | empty cool moist room (`CHW_T` 8, `RH_Add` 45): guard on, `Cool_Want` 0, no `Alm_Cond` for 90 s (indication only); operator asks cooling 50 %: held at 0, `Alm_Cond` active | pass (run 10, 2026-12-31) |
| `interlock_hold` | heating forced 60 %, hot room (outdoor 35, extra gain), cooling in auto: `Interlock` 1 and `CV_Cmd` 0 (waited for, up to 90 s; the lag after the raw T is logged), then held in every sample for 180 s; heating back to auto: mark off, cooling opens | pass (run 10, 2026-12-31) |

### Floor (`./test.py floor`)

Run 10, 2026-12-31, all eight rooms on the program as it is here. **All 9 pass, at the first try.** In run 9 `rogue` and `supply` failed at first. `rogue` missed twice by faults of the test (see "Delays are tested loosely"). `supply` lost one point in one read, and it compared two single
reads of a supply air that swings by 4.5 K (`../ahu01/README.md`); now it compares means over 15 min and reads again when a point is missing. The logs `results/run-floor-12-<test>.log` and `run-floor-13-<test>.log` are of older builds (2026-12-11).
Three things of the stage the tests allow for: a full room with a failed VAV box drives the model's CO2 past the sensor range within a minute, so `rogue` uses one person; the airflow alarm waits 300 s after AHU01's Reset; the 15 minute run-on outlasts a 10 minute wait
for the stopped AHU, so `schedule` and `reset_stop` set `Run_On` 60.

**Can each test fail on its own fault? Not proven for any row of this table.** No fault was planted in these programs to see the test catch it. In `../apartments` that was done for ten tests, and one of them could not fail on its own fault.

| Test | What it proves | Result |
|---|---|---|
| `startup` | run first after a deploy: every room's own record of its first minute (`Up_T` > 60, `Start_HV_Max`, `Start_CV_Max`, `Start_E_Max`): no valve above what the opening rate gives in the 40 s after the start hold | pass (after a restart of the server, build deploy-11: heating and cooling at most 0.0 % in every room's first minute, `results/startup-after-restart.txt`; that it was a restart is shown by `results/startup-server-log.txt`); present build after its deploy: 0.0 % in all eight rooms (run 9; run 10 read the record of the same start again, there was no new start); rebuilt loops, one room: heating at most 40.2 % of 44.2 % allowed (`results/startup-rebuilt.txt`) |
| `aggregates` | the test's own average / min / max / count of T, CO2, RH over the good rooms equals the floor's points (0.1; CO2 2 ppm), all good and with one room's T broken (count one less, the -40 not the lowest) | `aggregates` pass (run 10, 2026-12-31): all good and one room faulted, count one less, the -40 not the lowest |
| `two_rooms` | two rooms occupied: `Occupied` 2, every other room in standby | pass (run 10, 2026-12-31) |
| `night` | schedule closed, AHU stopped; one room forced occupied: `AHU_Request` 1, `After_Hours` 1, AHU runs; override off: request still on for the first 90 s of the 120 s run-on, ends 110..230 s after | pass (run 10, 2026-12-31); run-on ended 120 to 123 s after |
| `reset` | `Step_T` 20 s, `Settle_T` 30 s: no step above 4 Pa, trims down on an empty floor (or sits at 50); full rooms: a damper above 90 %, steps up, <= 4 Pa; AHU stopped: set value held, `Reset_Hold` 1 | pass (run 10, 2026-12-31): no step above 4 Pa, sits at 50 Pa empty, 54 -> 70 Pa with full rooms, held at 86 Pa while the AHU is stopped; `reset_stop` pass (run 10, 2026-12-31): 80.0 Pa and `Reset_Hold` 1 in every sample |
| `reset_stop` | `Run_On` 60, schedule closed: AHU01 stops; over 120 s the pressure set value does not move and `Reset_Hold` is 1 | pass (run 10, 2026-12-31): 80.0 Pa and `Reset_Hold` 1 in 12 samples |
| `rogue` | one room with one person and a failed VAV box (`Rogue_Time` 180, `Flow_Alm_Delay` 30), CO2 below its set value at the start: damper above 95 % by `delay_proof`, then (within 420 s) `Rogue` 1, counted in `Rogue_Zones`, left out of `Damper_Max_Used` | pass (run 10, 2026-12-31: alarm 18 samples of 10 s after the damper passed 95 %, `Rogue` 1, `Rogue_Zones` 1, 13 % used of 100 %); two misses in run 9 were faults of the test, see "Delays are tested loosely" |
| `schedule` | `Run_On` 60; schedule closed: every room mode 3 and AHU01 stopped; in use: every room standby, AHU01 runs | pass (run 10, 2026-12-31) |
| `supply` | AHU01's supply set value curve 4 K lower: supply air down by more than 2 K and heating up by more than 2 % in at least three rooms; AHU set values restored and read back | pass (run 10, 2026-12-31): means over 15 min, supply air 16.2 -> 12.7 degC, heating valves up in all eight rooms; run 9 was not judged, two holes in its trace (`results/supply-not-judged-1.txt`) |

## Requirements: how each is built and tested

Columns: the requirement; how the EBO build does it (block / expression names in `Room`, `Sim`, `Floor`); the test
that proves it; the result of that test. **not tested** = no test in `test.py` proves it; the reason is in the line
or under "Deviations".

### Room control

| Requirement | How the build does it | Test | Result |
|---|---|---|---|
| Unoccupied settles on its set values | `Ctrl/Mode` 3 (schedule closed, room empty); `H_SP` / `C_SP` 16 / 28; `Air/Q_Min` = `Q_Unocc` | `unocc` | `unocc` pass (run 10, 2026-12-31) |
| Occupancy -> occupied, set values, airflow minimum | `Ctrl/Occ` (PIR off-delay `PIR_Delay`) -> mode 1, 21 / 24, `Q_Min` = `Q_Occ` | `occ` | `occ` pass (run 10, 2026-12-31) |
| PIR off -> standby after the off-delay | `Ctrl/Occ` off-delay, mode 2, 19 / 26 | `standby` | `standby` pass (run 10, 2026-12-31) |
| CO2 raises airflow, held between set value and limit | `Air/F_CO2` ramp `CO2_SP` -> `CO2_Lim_Used`, `VAV_Cmd` | `co2` | `co2` pass (run 10, 2026-12-31) |
| Heating -> cooling, never both open, dead band; interlock latched, driven heating -> dead band -> cooling -> dead band -> heating | `Heat_PI`, `Cool_PI`, release rule, interlock on `HV_Cmd` / `CV_Cmd`, `Ctrl/Both_Open_Latch`, `Latch_Reset` | `seq` | `seq` pass (run 10, 2026-12-31) |
| Blocked loop does not wind up; guard off -> cooling opens from 0, no step above 10 % | while the guard holds the valve at 0 the integral `Cool_I` follows the 0; after it the valve opens at 2 % per s at most | `guard_release` | `guard_release` pass (run 10, 2026-12-31) |
| Manual -> automatic without a step | `HV_Man` / `CV_Man` before the interlock; in manual the integral follows the manual value | `manual_auto` | `manual_auto` pass (run 10, 2026-12-31) |
| Release rule: may step closed without demand, never steps open; conditional integration | `Heat_Release` / `Cool_Release`: 0.3 K past the set value for 600 s; opening rate 2 % per s; `Heat_I` / `Cool_I` clamped 0..100 and not moved further into a limit | indirect: `seq` (dead band with both shut), `guard_release`, `manual_auto` (no rising step). "Steps closed at once" has no test of its own | `seq` pass (run 10, 2026-12-31), `guard_release` pass (run 10, 2026-12-31), `manual_auto` pass (run 10, 2026-12-31) |
| Release rule on the way back from the fault position and after a deploy | the loop goes down from the fault position at its own pace, shut after 600 s without demand at the latest; both valves shut for the first 20 s after a start (start hold); T / RH / CO2 ranges exclude the 0 an input reads before its binding is live; the program records its first minute (`Up_T`, `Start_*_Max`) | `alarms` (fault clears 1 K above `H_SP`: heating at or below the fault position, shut within 660 s); `startup` (first minute after a restart of the server) | `alarms` pass (run 10, 2026-12-31), pass (after a restart of the server, build deploy-11: heating and cooling at most 0.0 % in every room's first minute, `results/startup-after-restart.txt`); present build after its deploy: 0.0 % in all eight rooms (run 9; run 10 read the record of the same start again, there was no new start); rebuilt loops, one room: heating at most 40.2 % of 44.2 % allowed (`results/startup-rebuilt.txt`) |
| Room humidity follows temperature | `Sim/Model/RH_20` (moisture content) and the Magnus ratio -> `RH_Room` | no test of its own; `seq` and `guard_release` (room above its cooling set value without the guard latching itself) depend on it | `seq` pass (run 10, 2026-12-31), `guard_release` pass (run 10, 2026-12-31) |

### Floor and air handling unit

| Requirement | How the build does it | Test | Result |
|---|---|---|---|
| Two rooms occupied, only they respond, aggregates follow | each room on its own model; `Floor/Agg/Occupied` counts `Ctrl/Mode_Occ` | `two_rooms`, `aggregates` | pass (run 10, 2026-12-31); `aggregates` pass (run 10, 2026-12-31): all good and one room faulted, count one less, the -40 not the lowest |
| Faulted sensor never in an aggregate; "N of M"; aggregates asserted, all good and one faulted | `Ctrl/T_OK`, `CO2_OK`, `RH_OK` gate every sum / min / max in `Floor/Agg`; `N_T` / `N_CO2` / `N_RH` of `N_Rooms` on the card | `aggregates` (one room `T_Broken`: one less, min not -40); `status` (`<q>_OK` 0 on a bad status) | `aggregates` pass (run 10, 2026-12-31): all good and one room faulted, count one less, the -40 not the lowest; `status` pass (run 10, 2026-12-31) |
| Schedule closed -> all unoccupied, AHU stops | `Floor/Sched/Sched_Eff` -> every room's `Inputs/Sched`; `AHU_Request` -> AHU01 | `schedule` | pass (run 10, 2026-12-31) |
| Clock: DST, weekday across the 1st and midnight, empty holiday list, range across a month end; holiday calendar | schedule and calendar objects of the server, on its own clock and time zone; Christmas as a range | not tested (deviation) | - |
| AHU request follows the mode; occupied outside the schedule gets air; run-on 15 min stated; "after hours" | `Ctrl/Mode_Occ` (PIR or forced) -> `Floor/Agg/Occupied` -> `Sched/Occ_RunOn` (`Run_On`) -> `AHU_Request`; 15 min hold + 15 min run-on = 30 min, on purpose; `After_Hours` on the card | `night` (forced occupied). Occupied by PIR at night: same `Mode_Occ`, not tested | pass (run 10, 2026-12-31); run-on ended 120 to 123 s after |
| Reset trims down empty, up with full rooms | `Floor/Reset/Step`, `P_Reset_SP` | `reset` | pass (run 10, 2026-12-31): no step above 4 Pa, sits at 50 Pa empty, 54 -> 70 Pa with full rooms, held at 86 Pa while the AHU is stopped; `reset_stop` pass (run 10, 2026-12-31): 80.0 Pa and `Reset_Hold` 1 in every sample |
| Reset slow, limits, held, rogue zone left out and named | `Floor/Reset/Step` <= 4 Pa per `Step_T`, 50..150 Pa, `Reset_Hold` (`AHU_Settled` = run + `Settle_T`); `Alarms/Rogue`, `Damper_Max_Used`, `Rogue_Zones`, a chip per rogue room on the card | `reset`, `rogue`. Settle period after a start not asserted; card naming the room: `img/plan.png` only | pass (run 10, 2026-12-31): no step above 4 Pa, sits at 50 Pa empty, 54 -> 70 Pa with full rooms, held at 86 Pa while the AHU is stopped; `reset_stop` pass (run 10, 2026-12-31): 80.0 Pa and `Reset_Hold` 1 in every sample; `rogue` pass (run 10, 2026-12-31: alarm 18 samples of 10 s after the damper passed 95 %, 13 % used of 100 %) |
| Supply air change -> the rooms' valves respond | rooms' `Inputs/T_Sup` and model bound to AHU01's supply air | `supply` (three rooms or more) | pass (run 10, 2026-12-31): means over 15 min, supply air 16.2 -> 12.7 degC, heating valves up in all eight rooms; run 9 was not judged, two holes in its trace (`results/supply-not-judged-1.txt`) |
| Total airflow is what the AHU delivers | AHU01's model takes `Floor/Agg/Damper_Avg` as duct resistance: its duct pressure follows the dampers | not tested; partly built (deviation) | - |

### Sensors and faults

| Requirement | How the build does it | Test | Result |
|---|---|---|---|
| Fault only from bad status, out of range, not-a-number | `<q>_Raw_Bad` = `<q>_Range` or `Inputs/<q>_St`, on-delay 5 s -> `<q>_Bad`; flat is not in it | `status` (status bad 10 s -> fault, all three), `alarms` (out of range), `flat` / `steady` (flat is no fault). Stale by last-update time: not built (deviation) | `status` pass (run 10, 2026-12-31), `alarms` pass (run 10, 2026-12-31), `flat` pass (run 10, 2026-12-31), `steady` pass (run 10, 2026-12-31) |
| Every bound sensor value brings its status | `Inputs/T_St`, `RH_St`, `CO2_St`, bound in `defaults.bindings` to the model's `Model/<q>_St` | `status` drives each of the three | `status` pass (run 10, 2026-12-31) |
| Flat line a warning only, while occupied, band one resolution, 8 h; a steady value in standby gives none | `<q>_Flat_T` counts in mode 1 only; `Flat_Band_T` / `_RH` / `_CO2` 0.1 K / 0.1 %RH / 1 ppm; `Flat_Time` 8 h; `Flat_Warn`; not in `Sensor_Bad`, `Rogue`, `<q>_OK` | `flat` (`Flat_Time` 120 s: warning, no fault, counted, airflow unchanged; valve positions not read), `steady` (`STEADY_S` 600 s, `Flat_Time` 120 s: none in standby) | `flat` pass (run 10, 2026-12-31), `steady` pass (run 10, 2026-12-31) |
| Crowded room is not a sensor fault | no "stuck high" rule (a value that does not move is handled by the flat-line warning); max airflow and `CO2_High` for as long as it lasts; `CO2_OK` stays 1 | `crowded` (held `CROWDED_S` 1800 s, not 2 h) | `crowded` pass (run 10, 2026-12-31) |
| Temperature fault after 5 s, bumpless return | `T_Bad` = on-delay 5 s of `T_Raw_Bad`; `T_Good` held; the loop goes on from the fault position, at most at the opening rate | `alarms` (30 % / 0 %; fault cleared above the set value: heating shut within 660 s), `spike` (3 s: no fault) | `alarms` pass (run 10, 2026-12-31), `spike` pass (run 10, 2026-12-31) |
| Loops never see a bad value | `T_Good` = last good value from the first raw-bad cycle, before the 5 s debounce | `spike` (out of range only; a wrong value inside the range is seen, `wrong_value.py`) | `spike` pass (run 10, 2026-12-31) |
| CO2 / RH fault -> fixed airflow | `Air/F_CO2` / `F_RH` = 0.5 occupied, 0 otherwise while `CO2_Bad` / `RH_Bad` | `status` (occupied: `q_occ` + half the span, CO2 and RH). Standby / unoccupied fallback: not tested | `status` pass (run 10, 2026-12-31) |
| No fallback value on a linked input; a dead link reads bad | every linked analog input (T, RH, CO2, airflow, damper, supply air, duct pressure) has a range check written `!((A>=lo)&(A<=hi))` (not-a-number fails it) with a 5 s on-delay; T / RH / CO2 also take their status input. `Link_Bad` = any of `Flow_Bad`, `Damper_Bad`, `T_Sup_Bad`, `P_Duct_Bad` -> `Link_Fault` after `Sens_Alm_Delay` -> `Alm_Link`. What each input does: table below | `link` (damper and airflow out of range), `status` (sensor status), `alarms` (T out of range). Duct pressure, supply air and the AHU run state over a dead link: not tested; what a **real** dead EBO binding reads: not measured (below) | `link` pass (run 10, 2026-12-31), `status` pass (run 10, 2026-12-31), `alarms` pass (run 10, 2026-12-31) |
| One room on a live sensor | not built: every room is on its model; the binding scheme takes an absolute path for it | not tested (deviation) | - |

### Overrides, interlocks and the condensation guard

| Requirement | How the build does it | Test | Result |
|---|---|---|---|
| Interlock against every command source, shown | `HV_Man` / `CV_Man` before the interlock on `HV_Cmd` / `CV_Cmd`; `Ctrl/Interlock` on plan and pop-up | `override_interlock` | `override_interlock` pass (run 10, 2026-12-31) |
| Interlock on the final commands, one threshold 0.5 % | `CV_Cmd` from final `HV_Cmd` > 0.5; latch and `Interlock` at > 0.5 | `override_interlock`, `seq`. A WorkStation force of the final signal past the program: not tried (deviation) | `override_interlock` pass (run 10, 2026-12-31), `seq` pass (run 10, 2026-12-31) |
| The plan says what is true: fault is not INTERLOCK, one mark per cause, manual valve on the plan | `Interlock` = cooling wanted (`Cool_Want`) and refused by an open heating valve or the real dew guard; a guard held by a T / RH fault does not count (that is the fault state). One chip per cause on each room card (forced, interlock, rogue, ALARM, manual), each its own signal (`Ovr_Active`, `Interlock`, `Rogue`, `Any_Alarm`, `Valve_Manual`); a sensor fault shows as "fault" in the value and a grey fill | `interlock_hold` (mark held 3 min); `alarms` (T fault: no condensation alarm on top); chips: `img/popup-CR105-marks.png` / `img/plan.png` only | `interlock_hold` pass (run 10, 2026-12-31), `alarms` pass (run 10, 2026-12-31) |
| Override an enumeration, marked on the plan, expires (0 = never) | `Ctrl/Ovr_Valid` (1..3), `Ovr_T`, `Ovr_Active`; "forced" chip on the plan | `override_enum` (7 refused, 3 taken, expiry). `Ovr_Time` 0: not tested; plan mark: `img/plan.png` only | `override_enum` pass (run 10, 2026-12-31) |
| Operator-proof guards | `Air/CO2_Lim_Used` >= `CO2_SP` + 50; range checks `!((A>=lo)&(A<=hi))` catch not-a-number; `Floor/Reset/All_Rogue` -> `Step` 0; no good room: the card shows "no value" | not tested (deviation) | - |
| Condensation guard, Magnus, 2 K from `CHW_T`, alarm | `Ctrl/Dew_Point`, `Dew_Near`, `Dew_Guard`, `Cond_Risk`, `Alarms/Alm_Cond` | `condensation` | `condensation` pass (run 10, 2026-12-31) |
| Guard fails safe, 0.5 K hysteresis, 60 s on and off | `Cond_Risk` = `Dew_Guard` or `T_Bad` or `RH_Bad`; `Dew_Near` 2 / 2.5 K; `Dew_On` / `Dew_Off` 60 s | on and off: `condensation`, `guard_release`; cooling shut on a T fault: `alarms`, `status`. RH-fault path, hysteresis and the 60 s: not tested | `condensation` pass (run 10, 2026-12-31), `guard_release` pass (run 10, 2026-12-31), `alarms` pass (run 10, 2026-12-31), `status` pass (run 10, 2026-12-31) |
| Condensation alarm only when the guard holds a wanted cooling back | `Cond_Alarm` = `Dew_Guard` and `Cool_Want` and not (`T_Bad` or `RH_Bad`) -> `Alm_Cond`; the guard itself stays fail-safe (`Cond_Risk` = guard or T / RH fault) | `cond_alarm` (no request: indication only; operator cooling: alarm), `alarms` (T fault: none) | `cond_alarm` pass (run 10, 2026-12-31), `alarms` pass (run 10, 2026-12-31) |

### Alarms and delays

| Requirement | How the build does it | Test | Result |
|---|---|---|---|
| CO2-high and sensor-fault alarms | `Alarms/CO2_High` -> `Alm_CO2`; `Sens_Fault` -> `Alm_Sensor` | `alarms` | `alarms` pass (run 10, 2026-12-31) |
| Alarm inhibits: airflow (AHU stopped, duct below minimum, 5 min after start); temperature (60 min after a mode change, mode's set values); CO2 (50 ppm hysteresis, never from a faulted value) | `Alarms/AHU_Settled` gates `Flow_Dev`; `Since_Mode` >= `Mode_Hold` gates `Temp_Dev`, judged on `H_SP` / `C_SP` in force; `CO2_Above` on > 1200, held > 1150, off while `CO2_Bad` | `inhibits` (AHU stopped, 5 min after start, temperature hold-off). Duct below minimum, CO2 hysteresis and faulted-value: not tested | `inhibits` pass (run 10, 2026-12-31) |
| Alarm delays with a lower bound: every delay has a test that a delay of zero fails | operator delay times on on-delays; `delay_proof`, loose (see "Delays are tested loosely"): absent in the first half, present after; no timing precision is claimed | `delay_proof`: CO2 and sensor fault `alarms`, link `link`, airflow and temperature deviation `inhibits`, rogue damper time `rogue`; also flat warning `flat`, PIR off-delay `standby`, override expiry `override_enum` | `alarms` pass (run 10, 2026-12-31), `link` pass (run 10, 2026-12-31), `inhibits` pass (run 10, 2026-12-31), `rogue` pass (run 10, 2026-12-31: alarm 18 samples of 10 s after the damper passed 95 %, 13 % used of 100 %); `flat` pass (run 10, 2026-12-31), `standby` pass (run 10, 2026-12-31), `override_enum` pass (run 10, 2026-12-31) |

### Pages

| Requirement | How the build does it | Test | Result |
|---|---|---|---|
| Nothing cut off in the pop-up's trend | no trend element in TGML: a button opens the room's `Logs/Chart` | not tested (deviation) | - |
| Bars scaled to the room | `bar_scaled` 0..the room's own `Set/Q_Max`, plan and pop-up | `img/popup-CR102.png` / `img/popup-CR105-marks.png` (two room sizes); no scripted test | - |
| Text at least 11 px, readable contrast | `make_hmi.py` refuses text under 11 px; dark ink on light tints | generator check, not in `test.py` | - |
| Plan shows forced mode, interlock, sensor fault, rogue zone | chips by `Ovr_Active`, `Interlock`, `Rogue`, `Any_Alarm`; `value_or_fault` shows "fault" by `<q>_Bad`; grey fill on `T_Bad` | `img/plan.png`, `img/popup-CR105-marks.png`; no scripted test | - |
| Shared pop-up cannot write into the wrong room | one copy of `Popup` per room folder, every binding relative to it: no selection value to share between stations | by construction; `img/popup-CR102.png` / `img/popup-CR105-marks.png` show two rooms. No write test | - |
| Screenshots after the last generator change, dated | see "Pages" | 2026-12-11, 2026-12-11 | - |

### Tests, deploy, restart and keeping values

| Requirement | How the build does it | Test | Result |
|---|---|---|---|
| A test for each behaviour | override vs interlock `override_interlock`; night `night`; reset `reset`; rogue `rogue`; CO2 high not pinning `crowded` / `status`; bad override `override_enum`; guard `condensation`; mode override, offset, cooling assist, RH demand `override_enum` / `demands`; supply in three rooms `supply`. Holiday calendar: not tested (deviation) | as listed | `override_interlock` pass (run 10, 2026-12-31), pass (run 10, 2026-12-31); run-on ended 120 to 123 s after; pass (run 10, 2026-12-31): no step above 4 Pa, sits at 50 Pa empty, 54 -> 70 Pa with full rooms, held at 86 Pa while the AHU is stopped; `reset_stop` pass (run 10, 2026-12-31): 80.0 Pa and `Reset_Hold` 1 in every sample; `rogue` pass (run 10, 2026-12-31: alarm 18 samples of 10 s after the damper passed 95 %, 13 % used of 100 %); `crowded` pass (run 10, 2026-12-31), `status` pass (run 10, 2026-12-31), `override_enum` pass (run 10, 2026-12-31), `condensation` pass (run 10, 2026-12-31), `demands` pass (run 10, 2026-12-31), `supply` pass (run 10, 2026-12-31): means over 15 min, supply air 16.2 -> 12.7 degC, heating valves up in all eight rooms; run 9 was not judged, two holes in its trace (`results/supply-not-judged-1.txt`) |
| Tests independent of order, set their own stage; every change restored and read back | `base()` / `restore()`, `base_floor()` / `restore_floor()` with read-back; `base()` forces schedule, test values, empties the room, resets AHU01's model; valve tests set the other valve (`condensation`, `demands`, `override_interlock`) | every test; the floor set reads back a short list per room ("Deviations") | (in every result) |
| Operator values, overrides and trends survive an added room and a restart | `deploy_add.sh` adds rooms without touching the others, `keep_values.py` carries the floor program's values over its reload | not tested (deviation) | - |

**What a dead link does, input by input.** One line per bound input of the room program (`Room/Inputs`, bindings
from `rooms.json` `defaults.bindings` via `make_floor.py`) and of the floor program (`Floor/Rooms`, `Floor/Reset`,
`Floor/Sched`). "Caught" means a range check in the program sees the reading: the input is bad 5 s later and the
line says what follows. The bench drives the out-of-range case (`Link_Broken` sets damper and airflow to -1;
`T_Broken` sets T to -40) and has seen one real case: **an input reads 0 before its binding is live**. After a
restart of the server every room read T = 0 degC; on build deploy-10 (T range 0..50) all 8 heating valves went to
100 % in the first minute. The ranges of T, RH and CO2 now exclude 0, and both valves stay shut for the first 20 s
after a start (`Up_T`); on build deploy-11 the same restart left every valve at 0 % in the first minute. **What a
permanently dead EBO binding reads (its source gone while the server runs) has not been measured.** If it reads 0,
the lines below say what 0 does; if it keeps its last value, no check in either program sees it (a last-update-time
check would, and is not built). Airflow, damper, duct pressure and supply air can really be 0, so 0 is inside
their ranges.

Room program (`Room/Inputs`, the same in every room):

| Input | Bound to | Check | Over a dead link |
|---|---|---|---|
| `T` | room model `Sim/Model/T` (or a sensor) | 5..50 degC, or `T_St` bad | from the first bad cycle the loops see `T_Good` (middle one of the last three good values); after 5 s `T_Bad`: heating at `HV_FaultPos` 30 %, cooling 0, condensation guard on, `T_OK` 0 (out of the floor aggregates), rogue zone, sensor alarm after `Sens_Alm_Delay`, no temperature-deviation alarm. 0 degC is caught |
| `RH` | `Sim/Model/RH` | 1..100 %RH, or `RH_St` bad | after 5 s `RH_Bad`: guard on (cooling 0), RH demand fixed at half the span while occupied (0 otherwise), `RH_OK` 0, rogue zone, sensor alarm. 0 %RH is caught |
| `CO2` | `Sim/Model/CO2` | 200..5000 ppm, or `CO2_St` bad | after 5 s `CO2_Bad`: CO2 demand fixed at half the span while occupied (0 otherwise), no CO2-high alarm, `CO2_OK` 0, rogue zone, sensor alarm. 0 ppm is caught |
| `T_St`, `RH_St`, `CO2_St` | `Sim/Model/<q>_St` | none (binary, 1 = bad) | no check: reads 0 = "good"; the value's own range check is then the only guard |
| `Flow` | `Sim/Model/Flow` | 0..2000 l/s | after 5 s `Flow_Bad` -> `Link_Bad`: no airflow-deviation judgement, rogue zone (left out of the reset), link alarm after `Sens_Alm_Delay`. 0 l/s is not caught: while the AHU is settled and the set value is above 10 l/s it raises the airflow-deviation alarm after `Flow_Alm_Delay` |
| `Damper` | `Sim/Model/Damper` | 0..100 % | after 5 s `Damper_Bad` -> `Link_Bad`: no pinned-damper judgement, rogue zone, link alarm. 0 % is not caught: it counts as a shut damper on the floor (most open damper, mean opening), so the reset may trim down |
| `T_Sup` | AHU01 `AHU/Inputs/TE2` | 0..60 degC | after 5 s `T_Sup_Bad` -> `Link_Bad`: link alarm; the room program only shows it (`Meas/T_Sup`), no loop uses it. 0 degC is not caught |
| `P_Duct` | AHU01 `AHU/Inputs/PE1` | 0..1000 Pa | after 5 s `P_Duct_Bad`: `AHU_Settled` 0, so the airflow alarm stays inhibited, and link alarm. 0 Pa is not caught as a link fault but is below `P_Duct_Min` 30 Pa, so it too keeps the airflow alarm inhibited, without a link alarm |
| `AHU_Run` | AHU01 `AHU/Operation/Run` | none (binary) | no check: reads 0 = stopped, `AHU_Settled` 0, airflow alarm inhibited; control goes on. A stuck 1 with no pressure is covered by the `P_Duct` minimum |
| `Sched` | `Floor/Sched/Sched_Eff` | none (binary) | no check: reads 0 = closed: standby becomes unoccupied (16 / 28 degC, `q_unocc`); a PIR still gives occupied |
| `PIR` | `Sim/Model/PIR` | none (binary) | no check: reads 0 = nobody: the room falls back to standby or unoccupied after `PIR_Delay` and no longer asks for the AHU |
| `HV_Fault`, `CV_Fault` | not bound (`none`, placeholders) | none (binary) | not bound in this build; read 0: no valve alarm. They are the only open inputs of the floor: 16 of 282 (`open_inputs.py`, over the binding list). A 1 that stays there raises the valve alarm and moves neither valve nor airflow (offline, 2 h, `results/open-inputs.txt`; not tried on the server) |

Floor program (`Floor`); the `Rooms` inputs come once per room, bound to that room's `Room` points:

| Input | Bound to | Check | Over a dead link |
|---|---|---|---|
| `Rooms/<room>_T`, `_CO2`, `_RH` | `Room/Meas/T`, `CO2`, `RH` | none of its own; counted only while `<room>_<q>_OK` reads 1 | no check: reads 0 and, while the room's `_OK` input still reads 1, the 0 enters the floor's average and minimum (`T_Min` 0) |
| `Rooms/<room>_T_OK`, `_CO2_OK`, `_RH_OK` | `Room/Ctrl/T_OK`, `CO2_OK`, `RH_OK` | none (binary) | no check: reads 0: the room is left out of that aggregate and the count (`N_T` of `N_Rooms`) drops by one, which the card shows |
| `Rooms/<room>_Flow` | `Room/Meas/Flow` | none | no check: reads 0: `Flow_Total` lower. A room's own -1 or other bad airflow reading is summed too (no `_OK` gate on the totals) |
| `Rooms/<room>_VAV_SP` | `Room/Air/VAV_Cmd` | none | no check: reads 0: `Flow_SP_Total` lower |
| `Rooms/<room>_Damper` | `Room/Meas/Damper` | none | no check: reads 0: a shut damper in `Damper_Max`, `Damper_Max_Used` and `Damper_Avg`; the reset may trim down, and AHU01's model sees a lower mean opening |
| `Rooms/<room>_Occ` | `Room/Ctrl/Mode_Occ` | none (binary) | no check: reads 0: `Occupied` one lower; outside the schedule that room no longer starts AHU01 |
| `Rooms/<room>_Alarm` | `Room/Alarms/Any_Alarm` | none (binary) | no check: reads 0: `In_Alarm` one lower; the room's own alarm objects still raise |
| `Rooms/<room>_Rogue` | `Room/Alarms/Rogue` | none (binary) | no check: reads 0: the room counts as a normal zone, its damper is used by the reset (`Damper_Max_Used`), `Rogue_Zones` one lower |
| `Reset/AHU_Run` | AHU01 `AHU/Operation/Run` | none (binary) | no check: reads 0: `AHU_Settled` 0, `Reset_Hold` 1, the pressure set value holds its last value |
| `Sched/Building` | `Schedules/Building/Value` | none (binary) | no check: reads 0 = closed: with `Sched_Ovr` 0 every room goes unoccupied and AHU01 runs only for occupied rooms; `Sched_Ovr` 1 overrides it |

Not listed: the bound inputs of each room's model (`Sim/Inputs`, test plant) and AHU01's inputs bound to the floor
(`Time_Schedule`, `Supply_Pressure_Ext`, `Pressure_Reset_En`, `SIM/IN/Floor_Damper`), which belong to the AHU01
example.

## Deviations and not done

- **A temperature reading about 10 K too high for 30 to 120 s opens the cooling valve of this example's rooms while they are being heated** (wait 30 s): at worst fully open and the 300 s room 6.3 K too cold, where the version before this one kept it shut (3.5 K). Offline; numbers for the other rooms
  under "What it costs". A wait of 120 s (`Room/Set/Change_Wait`) brings the old behaviour back, and with it up to 5.7 K at a real change.
- **Dead links**: what a dead EBO binding reads has not been measured, only the 0 before a
  binding is live. A link that keeps its last value is not seen by any check. Airflow, damper and supply air
  reading 0 are not caught as link faults, and the floor program's inputs have no checks of their own (table
  "What a dead link does").
- **`deploy.sh` has not run end to end** on builds deploy-10 and deploy-11: it stopped at the import of the bound
  floor and the last steps were run separately.
- **Clock and daylight saving not tested.** EBO has no test clock on a schedule object; the
  only way is to move the server's date, which is not done on a shared bench. The schedule uses the server's own
  clock and time zone, so DST comes from the operating system, not from a fixed offset. Not proven here.
- **Holiday calendar not driven by a test.** The calendar and the "Holidays closed" exception
  import without error; they have not been seen acting. Proposed test: on a weekday inside the hours with
  `Sched_Ovr` 0, add today's date to `Schedules/Holidays`, assert `Sched_Eff` 0 and every room in mode 3, remove
  it, read the calendar back.
- **The bench clock sits on a weekend**, so every test forces the schedule (`Sched_Ovr` 1 or 2) rather than
  following the weekly program.
- **Scaled times**: see "Scaled times and restore". `crowded` holds 30 min, not 2 h; `steady` 10 min, not 2 h;
  `flat` uses a 120 s `Flat_Time`, not 8 h.
- **Read-back on the floor set**: the floor trace carries a short list per room, so
  `restore_floor()` reads back six of the 27 values per room. `manual_auto` forces the heating valve without
  setting the cooling valve; `guard_release` relies on the model's outdoor temperature and gains rather than
  forcing heating shut.
- **Added room and restart**: adding a ninth room with `deploy_add.sh` and a restart of the Enterprise Server have not
  been run against changed set values. `keep_values.py` carries the floor program's values; the rooms' own
  values are not touched by `deploy_add.sh`, which is the claim to prove. Proposed test: change two set values
  and an override, note a trend log's record count, add CR109, read them back, then the same after a restart.
- **Total airflow.** AHU01's model takes the floor's **mean damper opening** as a duct
  resistance factor, so its duct pressure follows the dampers and the fan works for the floor. It does not take
  the floor's total airflow: AHU01's `Supply_Flow` comes from its own fan / pressure model and is not equal to
  `Floor/Agg/Flow_Total` (the sum of the room models' airflows, labelled "Total airflow" on the card); the rooms'
  airflows depend on AHU01's duct pressure only. The factor also steps from 1.0 at exactly 0 % to 1.3 just above
  it (0 = "unbound"). Not tested.
- **Operator guards**: built (CO2 limit, not-a-number in the range checks, all-rogue hold,
  "no value" on the card); none driven by a test. The program itself holds 0 in `*_Avg` / `_Min` / `_Max` with no
  good room; only the page turns it into "no value".
- **Force past the program**: not tried on this example. On the example `ahu01` (2026-12-27, WorkStation 7.1) computed values, as `Ctrl/HV_Cmd` and `CV_Cmd` are, had no
  `Force` button, while a program's inputs and output blocks had one. By reading: with the output blocks `HV` or `CV` forced, interlock and condensation
  guard are lost, because both act before the output. Operators are meant to use `HV_Man` / `CV_Man`.
- **Condensation guard details**: the RH-fault path of the guard, its hysteresis and its 60 s delays are built, not tested.
- **Stale status**: the status inputs are bound to the model's test points. There is no
  last-update-time (stale) check in the program, and a binding to a live point does not bring the source's
  status into `Inputs/<q>_St` by itself; with a live sensor the status input needs its own binding.
- **Flat-line warning on the pages**: `Ctrl/Flat_Warn` is a public signal but is not shown on the plan or the
  pop-up.
- **A live sensor**: every room is bound to its model; no room is bound to a live point.
- **Not asserted by a test**, though built: PIR occupancy at night, airflow alarm with the duct below its
  minimum and the CO2 alarm's hysteresis and faulted-value block, the reset's settle period after a start, the
  standby / unoccupied fallback airflow, `Ovr_Time` 0, the release rule's "step closed" on its own, valve positions
  during a flat-line warning.
- **HMI** (`HMI_NOTES.md`): no trend element in the pop-up (a button opens the room's trend chart; whether the
  chart's own time axis cuts anything off is not checked); the shared pop-up shows the generic title "Conference room", not the room's name (no string value per
  room); several TGML forms new to `tgml.py` (several signals in one component, attributes set by script, a
  Visibility bind on a component, Line coordinates by script, `Stroke="None"` from a ConvertValue,
  `invoke(..., "OpenInNewWindow")` on a graphic): see the screenshots for what WorkStation shows.
- **Not on hardware**: no automation server, no real VAV box, valve or sensor; a sensor status comes from the
  model's test inputs only.
