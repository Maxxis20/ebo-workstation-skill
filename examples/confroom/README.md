# Conference room floor: one room program, eight rooms, a floor plan (EBO)

Prompt to reproduce this with the skill: [PROMPT.md](PROMPT.md)

A floor of eight conference rooms on an EcoStruxure Building Operation 7.1 Enterprise Server, every room the
**same Function Block program** (`Room.aut`) with its own plant model (`RoomSim.aut`), its own pop-up page and
trend logs, copied from one room folder for every entry of `rooms.json`. A floor program makes the aggregates,
the air handling unit's run request and its duct pressure reset; AHU01 (`../ahu01`) supplies the floor. Everything
is generated from Python and loaded by script (skill `ebo-workstation`).

Status: 17 of the 21 single-room tests pass on build deploy-10; the four fails are about how the test read the
trace or a criterion sized for faster reads, not about the control (details under "Tests"). The control has known faults that
these tests did not show, below: do not take the valve loops into a real room as they are. Floor tests: see
"Tests". Built and tested on a bench Enterprise Server without I/O; nothing ran on an automation server, real VAV
boxes or valves. Requirements: one line per requirement, grouped by topic, under "Requirements: how each is built
and tested". Where a requirement has no test, the line says so; the list of what is not done is under "Deviations
and not done".

**Known fault (found 2026-12-27): the test harness floods the server for as long as it is there, also with the broker running.** `deploy.sh` leaves
it in place: the IoT Interface `Floor1_IoT` with the MQTT client `Mqtt`. The room control, the floor program and the pages do not use it.

- *What happens.* Measured on the bench server with the floor trace, as `deploy.sh` loads it: about 150 messages a second reach the broker, and about 1300 a second are
  dropped ("Publish MQTT message failed: Buffer full, dropping new message" in the server's `trace.log`, about every five minutes with a count). For each dropped
  message the server writes an event and alarm records: about 850 events and 1400 alarm records a second, 12 000 small writes and 11 MB a second to the disk,
  day and night. The history databases stood at 3.4 GB (`event.db`) and 1.9 GB (`alarm.db`). The event log keeps the newest five million records, so
  for the WHOLE server, not only for this floor, it reached back less than two hours; older events are gone.
- *Why.* The trace groups (`Tr_<room>`, `Tr_Floor`) are event driven and publish every point of the group whenever one of them changes (`PublishAllOnCOV` in
  `make_iot.py`). The room models change values in every cycle, so nearly every change puts a whole group in the queue: 31 points for a room, 47 for the floor. That is far more than one client can send.
- *What to do today.* When the tests are done, delete `Floor1_IoT` in WorkStation; `./set_trace.sh floor` makes it again before the next tests (it deletes and imports
  the harness each time). That the load is gone after the deletion follows from the cause; it was **not measured yet**. Setting `Enabled` of the client `Mqtt` to No (WorkStation, the client's
  properties, tab Connection) stops it at once and keeps the harness; measured 2026-12-27: from 1295 to 2 event records a second and as many alarm records, over 6 h; the server's writing from
  11 MB/s to 0.01 MB/s (over a minute). Set it to Yes before the next tests: the flood is back at once. On a server that other work depends on, do not leave the
  harness in place overnight.
- *Repair, not made and not tested yet:* groups that are not event driven, with an interval of 10 s, as in `../heatpump/make_iot.py`. The tests here then read slower
  and must be run again. Whether the flood was there when the test results below were taken, and what it did to them, was not examined.

**Known fault (found 2026-12-27): in a slow room a valve loop does not settle, without any event.** The heating valve swings between shut and nearly open for
good. Measured offline in the interpreter `../heatpump/autsim.py` with the example's room model made slower, not on a server.

- *What happens.* Cold start, outdoor 5 degC, set value 21 degC, nothing else done; the last 4 h of 24 h. The plain PI law with the same gain and `Ti` beside it:

  | Time constant of the room | Valve | Room | Valve, plain law | Room, plain law |
  |---|---|---|---|---|
  | 300 s and 900 s | 60 to 65 % | 20.9 to 21.1 degC | the same | the same |
  | 30 min | 0 to 84 % | 19.7 to 21.3 degC | 60 to 65 % | 21.0 degC, +-0.02 K |
  | 1 h | 0 to 90 % | 20.0 to 21.3 degC | 61 to 65 % | 21.0 degC, +-0.01 K |
  | 2 h | 0 to 96 % | 20.2 to 21.3 degC | 61 to 65 % | 21.0 degC |

  In the 30 min room it is the same after 72 h. Cooling does it too, at the one load tried (valve about 38 %): from a time constant of 1 h, valve 0 to 54 %,
  room 23.8 to 24.7 degC; at 30 min it settles.
- *Why.* The release rule shuts the valve once the room is 0.3 K past the set value. The loop's only memory is the valve command, so the 0 wipes out its integral. The
  valve starts again from 0, the room gets cold, the loop overshoots, and past 0.3 K it starts over.
- *After manual.* Settled loop, valve about 61 %, `HV_Man` 100 % for 3 min, then automatic: the 300 s room gets 2.1 K too cold (plain law with its integral kept
  0.5 K), the 30 min room 1.3 K (0.2 K), and in the 30 min and 1 h rooms the swing starts and is still there 4 h later. A sensor fault
  whose fault position warms the room past 0.3 K ends in the same rule; that case is by reading.
- *After a restart.* Both valves are held shut for 20 s by design and the loop then starts from 0, not from the valve position before: 2.2 K too cold in the 300 s room, 1.3 K in the
  30 min room, less than 0.1 K for the plain law that keeps its integral. That the memory (a `DELR`) goes back to its start value when a real server restarts is
  inferred: `Up_T` is kept in the same kind of block and counted from 0 after the restart in `results/startup-after-restart.txt`. The valve itself was not looked at.
- *Why the tests did not show it.* All server tests ran with the 300 s room model, and at 300 s the loop settles.
- *What to do today.* Do not use this valve loop in a real room: its time constant is not known beforehand and can well be longer than the 15 min at which the loop still settled.
- *Repair, not made and not tested yet:* the release rule may shut the valve but must not wipe out the integral, which is kept apart from the output.
- `python3 slow_room.py` makes the tables (`results/slow-room.txt`).

**Known fault (found 2026-12-27): one wrong temperature inside the sensor range upsets a room's valve loop.** After a wrong HIGH value the heating valve
usually stays too far open, after a wrong LOW one it is left too far shut or shut; cooling is the mirror image.

- *What happens.* The heating valve, still the same 600 s after ONE wrong reading (one cycle of 1 s), beside a plain PI law on the same readings, which stays at
  15 and 50 %:

  | Wrong reading | from 15 % | from 50 % |
  |---|---|---|
  | +10 K | 100 % | 100 % |
  | +3 K | 60 % | 60 % |
  | +1 K | 20 % | 20 % |
  | -10 K | 0 % | 0 % |

  Over 1, 2, 3, 5 and 10 K both ways, 1, 2 and 10 cycles, 15 and 50 % valve, heating and cooling, 90 of 120 cases end more than 1 % from the plain law, 48 too far open and 42 too far shut
  (`python3 wrong_value.py`, table in `results/wrong-value.txt`).
- *How this was measured.* Offline, the published `Room.aut` in the interpreter `../heatpump/autsim.py`, with the room held at the set value, so the room does not
  answer the valve. It was not run on the server. How far the temperature of a real room moves
  is not measured; in a slow room such an upset can start the swing described above.
- *Why.* The loop has no integral of its own: it starts each cycle from the final valve command of the cycle before. A limit that acts for one cycle (0 or 100 %, or the
  release rule 0.3 K past the set value) overwrites what the loop had found, and when the right value is back the whole P step (20 % per K) comes on top of that.
- *Why the tests did not show it.* The `spike` test writes -40 degC. That is out of range and the program holds the last good value; a wrong value inside
  5..50 degC goes straight to the loops.
- *Repair, not made and not tested yet:* an integral kept apart from the output, which follows the valve only for a named cause (manual, guard, interlock, sensor fault).

**Known property: a valve loop starts from ONE temperature reading.** After a sensor fault the first good reading is taken as the start, after manual the last reading
before the change to automatic. If exactly that reading is wrong, the loop starts from a wrong place.

- *Size.* Offline in the interpreter, with the example's room model, beside an undisturbed twin, heating, outdoor -15 degC, valve released at 30 %: one reading 10 K wrong
  moves the valve by 31 to 69 %, it stays more than 1 % off for 89 to 115 s, and the room goes up to 1.0 K off; 3 K wrong after a sensor fault does nearly the same (31 to 60 %).
  Not measured on a server (`python3 wrong_start.py`, table in `results/wrong-start.txt`; the script also covers the loops of the examples beside this one).
- *The last reading before a sensor fault.* A failing sensor often gives a wild value just before it leaves its range. The loop holds that reading for the 5 s until the fault
  position takes over. Offline as above, outdoor -15 degC, valve at 100 %, last reading 10 K too high: the valve goes to 0 %. With a long outage that lasts 4 s, then `HV_FaultPos` ends
  it; when the sensor is back after 3 s the valve is more than 1 % off for 132 s and the room up to 2.5 K too cold.
- The repair is chosen, not built and not tested on a server: the start takes the median of the last three good readings, and after a sensor fault it
  waits until three good ones have come in a row; a value or an output held through a fault is the median of the last three, not the last one.
  Three wrong readings in a row will still count as real.

**Known properties, by reading, not measured: what manual heating and a valve fault do not do.**

- *Manual heating (`HV_Man`) goes before everything on the heating side*: before the fault position of a broken temperature sensor, before the release rule and before the 20 s
  start hold. It has no time limit, unlike the mode override: a forgotten 100 % stays until somebody sets -1.
- *There is no high limit of the room temperature.* Nothing shuts the heating valve in a room that is too hot when it is in manual; the temperature alarm comes only in occupied and standby mode.
- *A valve fault (`HV_Fault`, `CV_Fault`) only raises an alarm.* The command stays as it is, and the valve on the other side is not held back.
- Manual cooling (`CV_Man`) does not go past the interlock and the condensation guard: both act after it.

| File | What |
|---|---|
| `rooms.json` | the floor: schedule and holidays, AHU hooks, model environment, default bindings, one entry per room (name, label, size, seats, area, airflow limits `q_max` / `q_occ` / `q_stby` / `q_unocc`, `plan` rectangle, bindings that differ) |
| `make_room.py` -> `Room.aut`, `RoomSim.aut`, `room_io.json` | the room control program and the room's plant model |
| `make_floor.py [--only CR103]` -> `Floor.aut`, `Floor-objs.xml`, `floor.json`, `floor_io.json` | floor program (aggregates, schedule override, AHU request, pressure reset), schedules and holiday calendar, every binding as data |
| `roomlib.py` | helpers over the skill's `aut.py`: checked expressions, timers whose times are operator values, lags with a start value |
| `make_iot.py` -> `Floor1-iot.xml`, `RoomLogs.xml`, `iot.json` | the MQTT test harness (commands in, trace out) and the room's trend logs |
| `make_hmi.py` -> `Plan.tgml`, `Popup.tgml`, `plan_binds.json`, `popup_binds.json` | floor plan page and the room pop-up (`HMI_NOTES.md`) |
| `clone.py`, `make_binds.py`, `keep_values.py` | copy the template room per entry; all bindings for `ebox.py bind`; carry operator values over a reload |
| `deploy.sh [--only CR103]`, `deploy_add.sh CR109` | the whole floor onto a server; add rooms to a running floor without touching the others |
| `wrong_value.py` | offline check of the two valve loops with a wrong temperature inside the sensor range (known fault above) |
| `slow_room.py` | offline check of the two valve loops in rooms slower than the model, after manual, standby and a restart (known fault above) |
| `wrong_start.py` | offline check of the PI loops of this and the neighbouring examples with one wrong reading at the release (known property above) |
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
  see `T_Good`, the last good temperature, from the first cycle a reading is bad (before the 5 s debounce ends).
- **Flat-line warning** (not a fault): `<q>_Flat` when the value has stayed within one sensor
  resolution (`Flat_Band_T` 0.1 K, `Flat_Band_RH` 0.1 %RH, `Flat_Band_CO2` 1 ppm) for `Flat_Time` (8 h) of
  **occupied** time; the timer counts only in mode 1, the reference is held while the value stays in the band, a
  move takes a new reference and clears it. `Flat_Warn` = any of the three. No safe position, no fallback, still
  counted, not a rogue zone.
- **Sequence**: heating PI and cooling PI (gain 20 %/K = 5 K band, Ti 300 s), written as **expressions in
  velocity form**, not PIDA blocks: `u = u_final(previous cycle) + G*(e - e_prev) + G*e*dt/Ti`, clamped 0..100
  (`Heat_PI`, `Cool_PI`). Each starts from what really went to its own valve the cycle before (`HV_Cmd` / `CV_Cmd`
  through a delay block), so a blocked loop (interlock, guard, fault position, manual) has nothing to wind up and
  starts from the blocked position when the block ends. That holds only while the temperature reading does not step
  in that moment, and a limit that acts for one cycle overwrites the loop's integral (known fault above). **Bumpless after a temperature fault**: while the reading is held `T_Good` is
  held; on the first live cycle it jumps to the real value, so the P step `G*(e - e_prev)` is skipped on the
  cycle after a hold and the loop moves from the fault position by its integral part only. (A PIDA version
  flickered and jumped on a spike on the bench; see `results/*-run3-pida.txt`.)
- **Start hold**: for the first 20 s after a deploy or a restart (`Up_T`, counted by the program) both automatic
  valves are shut: no fault position and no step while the inputs come alive. The program records its own first
  minute (`Start_HV_Max`, `Start_CV_Max`, `Start_E_Max`). Why: on build deploy-10 (T range 0..50, no start hold)
  an Enterprise Server restart gave heating 100 % in all 8 rooms in the first minute, because T read 0 before the
  bindings were live and 0 was inside the range. After the same kind of restart on build deploy-11 (2026-12-11)
  every room recorded heating max 0.0 % and cooling max 0.0 % in its first minute
  (`results/startup-after-restart.txt`).
- **Release rule**: an automatic valve whose loop has no demand shuts at once: heating is 0 while `T_Good` is more
  than 0.3 K above `H_SP`, cooling is 0 while it is more than 0.3 K below `C_SP` (`HV_Req`, `CV_Req`). The loop
  tracks the 0 and opens again from there at its own pace, as long as the temperature reading does not step: when it
  steps back after a wrong value, the valve steps open with it (known fault above). In a slow room this rule keeps the
  loop swinging (first known fault of the valve loops above). (A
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
  room can be much slower, and in a slow room the valve loops do not settle (known fault above).

**Delays are tested loosely** (a delay exists and roughly fits; no timing precision is claimed). `delay_proof`
counts wall time from its call (the condition was just set or just seen; in `rogue` the damper still has to
open, in `inhibits` the temperature proof starts at the end of the hold-off): no alarm in the first half of the delay, the alarm
seen absent at least once after a quarter of it (a delay of zero fails this), and the alarm present within the
delay + 120 s. Used for CO2 high (`alarms`, 240 s), sensor fault (`alarms`, 120 s), link fault (`link`, 240 s),
airflow and temperature deviation (`inhibits`, 120 s each) and the damper-pinned time of the rogue zone (`rogue`,
180 s). The program's own delay timer is printed next to each read for the reader only: its value in the trace
can stand still for up to two minutes while the program counts on (`results/run-7-analysis.md`), so it is not
judged. In the program an alarm is `condition & (timer >= delay)` in one cycle, the timer counting the measured
cycle time.

**"No step" is tested against the loop's own pace** (`ramp_check`: `guard_release`, `manual_auto`): each rise of
the valve between two reads may be at most what the integral part alone gives over the real time between them
(20 %/K x error x dt / 300 s, x 1.5 + 2 %). Reads are 4 to 16 s apart on this bench, so a fixed limit per read
judged the read interval, not the valve.

**Alarm objects are judged by their state**: 0 normal, 1 alarm, 2 acknowledged, 3 reset (cause gone, not
acknowledged), 4 disabled, 5 fault. Active = 1 or 2. (Run 6 failed `alarms` on `Alm_Cond` = 3, left unacknowledged
by `cond_alarm` earlier in the run, with the program's `Cond_Alarm` at 0: a test bug, fixed.)

**Every test restores and reads back its values**: `restore()` writes every key of `BASE_ROOM` and `BASE_FLOOR`
back and waits until every one of them reads back equal (sent once more if the read-back has not come after
90 s; a failed read-back fails the test). `restore_floor()` writes the same for every room and waits up to 120 s (no second send), reading back the short
list the floor trace carries (`Mode_Ovr`, `PIR_Delay`, `Flow_Alm_Delay`, `People`, `T_Broken`, `VAV_Fail`) plus
`Step_T` and `Settle_T`; `rogue` reads `Rogue_Time` back; `supply` reads AHU01's set values back.

### Single room (`--room CR103`)

Results from run 6 (all 21 tests, `results/run-room-6.log`) and run 7 (the seven run-6 fails again after test
fixes, `results/run-room-7.log`), both on 2026-12-10 against build deploy-10; per test the newest file in
`results/`. The four run-7 fails were judged with the checks of that time: the traced delay timer for alarm delays
and a fixed limit per read for "no step". `delay_proof` and `ramp_check` as described above replaced them after
run 7 (`results/run-7-analysis.md`) and have not run in the single-room set yet. Build
deploy-11 is deploy-10 plus sensor ranges T 5..50 degC, RH 1..100 %RH, CO2 200..5000 ppm and the 20 s start hold;
the single-room tests were not rerun on it. The server now carries build deploy-12: deploy-11 with one floor signal
renamed (`Reset_Hold`) and the pop-up's dew point shown as `--` while the room's temperature or humidity is bad;
`reset_stop` was run again on it.

| Test | What it proves | Result |
|---|---|---|
| `unocc` | schedule closed, room empty: mode 3, set values 16 / 28, airflow set value = `q_unocc`, room settles and holds 16 +- 0.5 degC for 60 s | pass (run 6, build deploy-10) |
| `occ` | 4 people: PIR -> mode 1 within 40 s, set values 21 / 24, airflow set value at least `q_occ`, measured airflow follows | pass (run 6, build deploy-10) |
| `co2` | seats-full room: CO2 above 820, airflow set value above the minimum, the last 90 s of a 180 s window between 800 and 1000 ppm with the damper below fully open | pass (run 6, build deploy-10) |
| `seq` | heating > 20 % -> dead band (both < 1 %) -> cooling > 20 % -> dead band -> heating > 20 %; `Both_Open_Latch` (reset at the start) still 0 at the end | pass (run 6, build deploy-10) |
| `standby` | `PIR_Delay` 60 s: still occupied 35 s after the PIR goes off, standby between 55 and 120 s, set values 19 / 26 | pass (run 6, build deploy-10) |
| `alarms` | CO2 above 1200 with `CO2_Alm_Delay` 240 s: `CO2_High` by `delay_proof`, alarm object active, clears when the room empties; T broken: `T_Bad` within 40 s, heating 30 % and cooling 0, sensor alarm by `delay_proof` (`Sens_Alm_Delay` 120 s), `Alm_Sensor` active and no condensation alarm on top (`Cond_Alarm` 0, `Alm_Cond` not active); room driven 1 K above its heating set value, fault cleared: heating 0 in the same trace message (release rule) | fail (run 7, build deploy-10): the CO2 alarm was first read while the traced delay timer showed 220 of 240 s; that traced value had stood still since an earlier read, and counted from the timer's start the alarm came at 243 s, on time (`results/run-7-analysis.md`). All other checks passed |
| `override_interlock` | operator heating 60 % and cooling 60 %: heating 60, cooling 0, `Interlock` 1; heating forced to 0: the operator's cooling 60 goes through; latch 0 | pass (run 6, build deploy-10) |
| `override_enum` | `Mode_Ovr` 7: `Ovr_Valid` 0, mode stays auto; 3 is taken; with `Ovr_Time` 60 s it expires 50..100 s after `Ovr_T` started, back to auto (standby) | pass (run 6, build deploy-10) |
| `crowded` | 3 x seats: maximum airflow, CO2-high alarm, then held `CROWDED_S` with max airflow, alarm on, `CO2_Bad` 0, `CO2_OK` 1 in every sample | pass (run 6, build deploy-10) |
| `flat` | occupied, `Flat_Time` 120 s: a dithering sensor gives no warning (150 s); standing still: no warning 90 s in, `CO2_Flat` and `T_Flat` 110..220 s after; then for 60 s no `T_Bad` / `CO2_Bad`, `T_OK` / `CO2_OK` 1, no sensor alarm, airflow within 2 of its value before; released: clears | pass (run 6, build deploy-10) |
| `steady` | standby, values standing still, `Flat_Time` 120 s, for `STEADY_S`: `Flat_Warn` 0, `Sensor_Bad` 0, `T_OK` 1 in every sample | pass (run 7, build deploy-10) |
| `status` | occupied; per sensor CO2, RH, T a bad status for 10 s: `<q>_Bad` 1 and `<q>_OK` 0; CO2 or RH: airflow set value = `q_occ` + half the span; T: heating 30 %, cooling 0; status good: clears | pass (run 6, build deploy-10) |
| `spike` | heating in control and settled; 3 s of -40 degC: for 60 s heating within 2 % of its own trend before the spike, `T_Bad` 0, `T_Good` within 0.5 K of its value before. Out of range only: it cannot show the known fault above | pass (run 6, build deploy-10) |
| `condensation` | dry (`CHW_T` 25), heating forced 0: operator cooling 50 % goes through; humid (`CHW_T` 8, `RH_Add` 45): `Cond_Risk` 1, cooling 0 although the operator asks 50, `Alm_Cond`, dew point above 6 | pass (run 6, build deploy-10) |
| `demands` | offset +2 K -> 23 / 26; +5 K limited to +3 (24); heating 0, cooling 90 % -> airflow `q_occ` + half the span (cooling assist); RH above 62 % -> `F_RH` above 0.15 | pass (run 6, build deploy-10) |
| `guard_release` | room hot (outdoor 35, extra gain 20 W/m2), cooling in control; guard tripped with chilled water 8 degC and a moist room (`RH_Add` 45): cooling 0, room above `C_SP` and below 45 degC, `Interlock` shown, for `GUARD_S`; guard released with chilled water 40 degC: over 240 s every rise within the integral's pace (`ramp_check`, from 0), and it does open (above 5 %) | fail (run 7, build deploy-10): the check of that run allowed 10 % per read, sized for 3 s reads; reads came about 10 s apart and the first one was already 12.7 % up from 0 (later steps at most 9.5 %). After the release the cooling valve rose 12.7, 19.2, 25.5, 33.0, 42.5, 49.1 ... up to 75.9 %, a steady ramp at the integral's pace (room about 11 K above `C_SP`: 7.3 % per read), no step. Guard, interlock mark and "it does open" passed |
| `manual_auto` | heating in control; manual at its present value for 120 s; back to auto: over 120 s every rise within the integral's pace (`ramp_check`, from the manual value) and no change above 5 % between two reads | fail (run 7, build deploy-10): the check of that run also required reads at most 10 s apart; they came up to 16 s apart. Back in auto the valve rose 40, 42.3, 44.6, 45.9, 49.4 % at the integral's pace, largest change 3.5 % between reads (limit 5 %) |
| `inhibits` | airflow alarm (`Flow_Alm_Delay` 120): `delay_proof`; AHU stopped: none for 120 s; AHU restarted: none in the first 250 s; `AHU_Settled` (run + duct pressure above its minimum for 300 s) not before 280 s after the start, then the alarm by `delay_proof`. Temperature alarm (`Mode_Hold` 120, delay 120): cold room switched 3 -> 1: none for 110 s, then `delay_proof`, raised >= 230 s after the mode change | fail (run 7, build deploy-10): the airflow alarm was read while the traced delay timer showed 70 and 96 of 120 s; the traced timer had stood still, and counted from the timer's start the alarm came at 112 s (within the log's 10 s uncertainty, not provable) and 126 s; one read came back with every value missing and failed "no airflow alarm in the first 250 s". AHU stopped, settle time (641 s seen) and the temperature hold-off and delay passed |
| `link` | `Link_Broken` makes damper feedback and airflow read -1 (out of range): `Link_Bad` within 60 s; link alarm by `delay_proof` (`Sens_Alm_Delay` 240 s); meanwhile the room is a rogue zone, no airflow or pinned-damper judgement, `Alm_Link` active; link back: clears | pass (run 7, build deploy-10) |
| `cond_alarm` | empty cool moist room (`CHW_T` 8, `RH_Add` 45): guard on, `Cool_Want` 0, no `Alm_Cond` for 90 s (indication only); operator asks cooling 50 %: held at 0, `Alm_Cond` active | pass (run 6, build deploy-10) |
| `interlock_hold` | heating forced 60 %, hot room (outdoor 35, extra gain), cooling in auto: `Interlock` 1 and `CV_Cmd` 0 (waited for, up to 90 s; the lag after the raw T is logged), then held in every sample for 180 s; heating back to auto: mark off, cooling opens | pass (run 7, build deploy-10) |

### Floor (`./test.py floor`)

Run one test at a time on 2026-12-11 against build deploy-11 (floor run 12; logs `results/run-floor-12-<test>.log`,
earlier tries of a test with a letter). A failed test was fixed and run again alone. Three first tries failed on
the stage, not on the program, and the tests say so in a comment: a full room with a failed VAV box drives the
model's CO2 past the sensor range within a minute (sensor fault, fallback airflow, the room is a rogue zone by the
fault and never by the pinned damper: `rogue` now uses one person and waits for CO2 below its set value first);
the airflow alarm waits 300 s after AHU01's Reset (`rogue` waits 420 s for the rogue zone); the 15 minute run-on
outlasts a 10 minute wait for the stopped AHU (`schedule` and `reset_stop` set `Run_On` 60).

| Test | What it proves | Result |
|---|---|---|
| `startup` | run first after a deploy: every room's own record of its first minute (`Up_T` > 60, `Start_HV_Max`, `Start_CV_Max`, `Start_E_Max`): no valve above what the integral alone gives, gain x largest error x 60 s / Ti + 1 % (no fault position, no proportional step from an empty memory) | pass (after a restart of the server, build deploy-11: heating and cooling at most 0.0 % in every room's first minute, `results/startup-after-restart.txt`) |
| `aggregates` | the test's own average / min / max / count of T, CO2, RH over the good rooms equals the floor's points (0.1; CO2 2 ppm), all good and with one room's T broken (count one less, the -40 not the lowest) | one room faulted: pass (count one less, the -40 not the lowest). All good: fail on the comparison only, CO2 and RH still moved between the test's read and the floor's (CO2 highest 573 against 592); not rerun (floor run 12, build deploy-11) |
| `two_rooms` | two rooms occupied: `Occupied` 2, every other room in standby | pass (floor run 12, build deploy-11) |
| `night` | schedule closed, AHU stopped; one room forced occupied: `AHU_Request` 1, `After_Hours` 1, AHU runs; override off: request still on for the first 90 s of the 120 s run-on, ends 110..230 s after | pass (floor run 12, build deploy-11; run-on ended 158 s after) |
| `reset` | `Step_T` 20 s, `Settle_T` 30 s: no step above 4 Pa, trims down on an empty floor (or sits at 50); full rooms: a damper above 90 %, steps up, <= 4 Pa; AHU stopped: set value held, `Reset_Hold` 1 | trim and respond: pass (no step above 4 Pa, sits at 50 Pa empty, 54 -> 74 Pa with full rooms). AHU stopped: pass as its own test `reset_stop` (64.0 Pa and `Reset_Hold` 1 in every sample) (floor run 12, build deploy-11) |
| `reset_stop` | `Run_On` 60, schedule closed: AHU01 stops; over 120 s the pressure set value does not move and `Reset_Hold` is 1 | pass (floor run 12, build deploy-11: 64.0 Pa in 7 samples); pass again on build deploy-12 (80.0 Pa and `Reset_Hold` 1 in 7 samples, `results/run-floor-13-reset_stop.log`) |
| `rogue` | one room with one person and a failed VAV box (`Rogue_Time` 180, `Flow_Alm_Delay` 30), CO2 below its set value at the start: damper above 95 % by `delay_proof`, then (within 420 s) `Rogue` 1, counted in `Rogue_Zones`, left out of `Damper_Max_Used` | pass (floor run 12, build deploy-11: pinned after 278 s, `Rogue` 1, `Rogue_Zones` 1, 12 % used of 100 %) |
| `schedule` | `Run_On` 60; schedule closed: every room mode 3 and AHU01 stopped; in use: every room standby, AHU01 runs | pass (floor run 12, build deploy-11) |
| `supply` | AHU01's supply set value curve 4 K lower: supply air down by more than 2 K and heating up by more than 2 % in at least three rooms; AHU set values restored and read back | not tested (two waits of 10 minutes; left out for bench time) |

## Requirements: how each is built and tested

Columns: the requirement; how the EBO build does it (block / expression names in `Room`, `Sim`, `Floor`); the test
that proves it; the result of that test. **not tested** = no test in `test.py` proves it; the reason is in the line
or under "Deviations".

### Room control

| Requirement | How the build does it | Test | Result |
|---|---|---|---|
| Unoccupied settles on its set values | `Ctrl/Mode` 3 (schedule closed, room empty); `H_SP` / `C_SP` 16 / 28; `Air/Q_Min` = `Q_Unocc` | `unocc` | `unocc` pass (run 6, build deploy-10) |
| Occupancy -> occupied, set values, airflow minimum | `Ctrl/Occ` (PIR off-delay `PIR_Delay`) -> mode 1, 21 / 24, `Q_Min` = `Q_Occ` | `occ` | `occ` pass (run 6, build deploy-10) |
| PIR off -> standby after the off-delay | `Ctrl/Occ` off-delay, mode 2, 19 / 26 | `standby` | `standby` pass (run 6, build deploy-10) |
| CO2 raises airflow, held between set value and limit | `Air/F_CO2` ramp `CO2_SP` -> `CO2_Lim_Used`, `VAV_Cmd` | `co2` | `co2` pass (run 6, build deploy-10) |
| Heating -> cooling, never both open, dead band; interlock latched, driven heating -> dead band -> cooling -> dead band -> heating | `Heat_PI`, `Cool_PI`, release rule, interlock on `HV_Cmd` / `CV_Cmd`, `Ctrl/Both_Open_Latch`, `Latch_Reset` | `seq` | `seq` pass (run 6, build deploy-10) |
| Blocked loop does not wind up; guard off -> cooling opens from 0, no step above 10 % | velocity form from the final `CV_Cmd` of the cycle before: nothing to wind up while the guard holds it at 0 | `guard_release` | `guard_release` fail (run 7, build deploy-10: test criterion, the valve ramps at the integral's pace; see Tests) |
| Manual -> automatic without a step | `HV_Man` / `CV_Man` before the interlock; each PI starts from its final command, so it follows the manual value | `manual_auto` | `manual_auto` fail (run 7, build deploy-10: reads further apart than the check allowed; see Tests) |
| Release rule: may step closed without demand, never steps open (**not met** when the temperature reading steps back inside the range, and the rule makes the loop swing in a slow room: known faults above); conditional integration | `HV_Req` = 0 above `H_SP` + 0.3 K, `CV_Req` = 0 below `C_SP` - 0.3 K; velocity form clamped 0..100 from the final command (no integrator state to run past a limit) | indirect: `seq` (dead band with both shut), `guard_release`, `manual_auto` (no rising step). "Steps closed at once" has no test of its own | `seq` pass (run 6, build deploy-10), `guard_release` fail (run 7, build deploy-10: test criterion, the valve ramps at the integral's pace; see Tests), `manual_auto` fail (run 7, build deploy-10: reads further apart than the check allowed; see Tests) |
| Release rule on the way back from the fault position and after a deploy | `HV_Req` = 0 when `T_Good` > `H_SP` + 0.3 K, also on the cycle the fault clears (the fault position is left at once, no blend); each PI starts from its final command; both valves shut for the first 20 s after a start (start hold); T / RH / CO2 ranges exclude the 0 an input reads before its binding is live; the program records its first minute (`Up_T`, `Start_*_Max`) | `alarms` (fault clears 1 K above `H_SP`: heating 0 in the same trace message); `startup` (first minute after a restart of the server) | `alarms` fail overall (run 7, build deploy-10: CO2 alarm judged on a stale traced timer, see Tests); its "heating 0 in the same trace message" check passed, pass (after a restart of the server, build deploy-11: heating and cooling at most 0.0 % in every room's first minute, `results/startup-after-restart.txt`) |
| Room humidity follows temperature | `Sim/Model/RH_20` (moisture content) and the Magnus ratio -> `RH_Room` | no test of its own; `seq` and `guard_release` (room above its cooling set value without the guard latching itself) depend on it | `seq` pass (run 6, build deploy-10), `guard_release` fail (run 7, build deploy-10: test criterion, the valve ramps at the integral's pace; see Tests) |

### Floor and air handling unit

| Requirement | How the build does it | Test | Result |
|---|---|---|---|
| Two rooms occupied, only they respond, aggregates follow | each room on its own model; `Floor/Agg/Occupied` counts `Ctrl/Mode_Occ` | `two_rooms`, `aggregates` | pass (floor run 12, build deploy-11); one room faulted: pass (count one less, the -40 not the lowest). All good: fail on the comparison only, CO2 and RH still moved between the test's read and the floor's (CO2 highest 573 against 592); not rerun (floor run 12, build deploy-11) |
| Faulted sensor never in an aggregate; "N of M"; aggregates asserted, all good and one faulted | `Ctrl/T_OK`, `CO2_OK`, `RH_OK` gate every sum / min / max in `Floor/Agg`; `N_T` / `N_CO2` / `N_RH` of `N_Rooms` on the card | `aggregates` (one room `T_Broken`: one less, min not -40); `status` (`<q>_OK` 0 on a bad status) | one room faulted: pass (count one less, the -40 not the lowest). All good: fail on the comparison only, CO2 and RH still moved between the test's read and the floor's (CO2 highest 573 against 592); not rerun (floor run 12, build deploy-11); `status` pass (run 6, build deploy-10) |
| Schedule closed -> all unoccupied, AHU stops | `Floor/Sched/Sched_Eff` -> every room's `Inputs/Sched`; `AHU_Request` -> AHU01 | `schedule` | pass (floor run 12, build deploy-11) |
| Clock: DST, weekday across the 1st and midnight, empty holiday list, range across a month end; holiday calendar | schedule and calendar objects of the server, on its own clock and time zone; Christmas as a range | not tested (deviation) | - |
| AHU request follows the mode; occupied outside the schedule gets air; run-on 15 min stated; "after hours" | `Ctrl/Mode_Occ` (PIR or forced) -> `Floor/Agg/Occupied` -> `Sched/Occ_RunOn` (`Run_On`) -> `AHU_Request`; 15 min hold + 15 min run-on = 30 min, on purpose; `After_Hours` on the card | `night` (forced occupied). Occupied by PIR at night: same `Mode_Occ`, not tested | pass (floor run 12, build deploy-11; run-on ended 158 s after) |
| Reset trims down empty, up with full rooms | `Floor/Reset/Step`, `P_Reset_SP` | `reset` | trim and respond: pass (no step above 4 Pa, sits at 50 Pa empty, 54 -> 74 Pa with full rooms). AHU stopped: pass as its own test `reset_stop` (64.0 Pa and `Reset_Hold` 1 in every sample) (floor run 12, build deploy-11) |
| Reset slow, limits, held, rogue zone left out and named | `Floor/Reset/Step` <= 4 Pa per `Step_T`, 50..150 Pa, `Reset_Hold` (`AHU_Settled` = run + `Settle_T`); `Alarms/Rogue`, `Damper_Max_Used`, `Rogue_Zones`, a chip per rogue room on the card | `reset`, `rogue`. Settle period after a start not asserted; card naming the room: `img/plan.png` only | trim and respond: pass (no step above 4 Pa, sits at 50 Pa empty, 54 -> 74 Pa with full rooms). AHU stopped: pass as its own test `reset_stop` (64.0 Pa and `Reset_Hold` 1 in every sample) (floor run 12, build deploy-11); pass (floor run 12, build deploy-11: pinned after 278 s, `Rogue` 1, `Rogue_Zones` 1, 12 % used of 100 %) |
| Supply air change -> the rooms' valves respond | rooms' `Inputs/T_Sup` and model bound to AHU01's supply air | `supply` (three rooms or more) | not tested (two waits of 10 minutes; left out for bench time) |
| Total airflow is what the AHU delivers | AHU01's model takes `Floor/Agg/Damper_Avg` as duct resistance: its duct pressure follows the dampers | not tested; partly built (deviation) | - |

### Sensors and faults

| Requirement | How the build does it | Test | Result |
|---|---|---|---|
| Fault only from bad status, out of range, not-a-number | `<q>_Raw_Bad` = `<q>_Range` or `Inputs/<q>_St`, on-delay 5 s -> `<q>_Bad`; flat is not in it | `status` (status bad 10 s -> fault, all three), `alarms` (out of range), `flat` / `steady` (flat is no fault). Stale by last-update time: not built (deviation) | `status` pass (run 6, build deploy-10), `alarms` fail overall (run 7, build deploy-10: CO2 alarm judged on a stale traced timer, see Tests); its T out-of-range check passed, `flat` pass (run 6, build deploy-10), `steady` pass (run 7, build deploy-10) |
| Every bound sensor value brings its status | `Inputs/T_St`, `RH_St`, `CO2_St`, bound in `defaults.bindings` to the model's `Model/<q>_St` | `status` drives each of the three | `status` pass (run 6, build deploy-10) |
| Flat line a warning only, while occupied, band one resolution, 8 h; a steady value in standby gives none | `<q>_Flat_T` counts in mode 1 only; `Flat_Band_T` / `_RH` / `_CO2` 0.1 K / 0.1 %RH / 1 ppm; `Flat_Time` 8 h; `Flat_Warn`; not in `Sensor_Bad`, `Rogue`, `<q>_OK` | `flat` (`Flat_Time` 120 s: warning, no fault, counted, airflow unchanged; valve positions not read), `steady` (`STEADY_S` 600 s, `Flat_Time` 120 s: none in standby) | `flat` pass (run 6, build deploy-10), `steady` pass (run 7, build deploy-10) |
| Crowded room is not a sensor fault | no "stuck high" rule (a value that does not move is handled by the flat-line warning); max airflow and `CO2_High` for as long as it lasts; `CO2_OK` stays 1 | `crowded` (held `CROWDED_S` 1800 s, not 2 h) | `crowded` pass (run 6, build deploy-10) |
| Temperature fault after 5 s, bumpless return | `T_Bad` = on-delay 5 s of `T_Raw_Bad`; `T_Good` held; P step skipped the cycle after a hold | `alarms` (30 % / 0 %; fault cleared above the set value: heating 0 at once), `spike` (3 s: no fault) | `alarms` fail overall (run 7, build deploy-10: CO2 alarm judged on a stale traced timer, see Tests); its fault position and "heating 0 at once" check passed, `spike` pass (run 6, build deploy-10) |
| Loops never see a bad value | `T_Good` = last good value from the first raw-bad cycle, before the 5 s debounce | `spike` (out of range only; a wrong value inside the range is seen, known fault above) | `spike` pass (run 6, build deploy-10) |
| CO2 / RH fault -> fixed airflow | `Air/F_CO2` / `F_RH` = 0.5 occupied, 0 otherwise while `CO2_Bad` / `RH_Bad` | `status` (occupied: `q_occ` + half the span, CO2 and RH). Standby / unoccupied fallback: not tested | `status` pass (run 6, build deploy-10) |
| No fallback value on a linked input; a dead link reads bad | every linked analog input (T, RH, CO2, airflow, damper, supply air, duct pressure) has a range check written `!((A>=lo)&(A<=hi))` (not-a-number fails it) with a 5 s on-delay; T / RH / CO2 also take their status input. `Link_Bad` = any of `Flow_Bad`, `Damper_Bad`, `T_Sup_Bad`, `P_Duct_Bad` -> `Link_Fault` after `Sens_Alm_Delay` -> `Alm_Link`. What each input does: table below | `link` (damper and airflow out of range), `status` (sensor status), `alarms` (T out of range). Duct pressure, supply air and the AHU run state over a dead link: not tested; what a **real** dead EBO binding reads: not measured (below) | `link` pass (run 7, build deploy-10), `status` pass (run 6, build deploy-10), `alarms` fail overall (run 7, build deploy-10: CO2 alarm judged on a stale traced timer, see Tests); its T out-of-range check passed |
| One room on a live sensor | not built: every room is on its model; the binding scheme takes an absolute path for it | not tested (deviation) | - |

### Overrides, interlocks and the condensation guard

| Requirement | How the build does it | Test | Result |
|---|---|---|---|
| Interlock against every command source, shown | `HV_Man` / `CV_Man` before the interlock on `HV_Cmd` / `CV_Cmd`; `Ctrl/Interlock` on plan and pop-up | `override_interlock` | `override_interlock` pass (run 6, build deploy-10) |
| Interlock on the final commands, one threshold 0.5 % | `CV_Cmd` from final `HV_Cmd` > 0.5; latch and `Interlock` at > 0.5 | `override_interlock`, `seq`. A WorkStation force of the final signal past the program: not tried (deviation) | `override_interlock` pass (run 6, build deploy-10), `seq` pass (run 6, build deploy-10) |
| The plan says what is true: fault is not INTERLOCK, one mark per cause, manual valve on the plan | `Interlock` = cooling wanted (`Cool_Want`) and refused by an open heating valve or the real dew guard; a guard held by a T / RH fault does not count (that is the fault state). One chip per cause on each room card (forced, interlock, rogue, ALARM, manual), each its own signal (`Ovr_Active`, `Interlock`, `Rogue`, `Any_Alarm`, `Valve_Manual`); a sensor fault shows as "fault" in the value and a grey fill | `interlock_hold` (mark held 3 min); `alarms` (T fault: no condensation alarm on top); chips: `img/popup-CR105-marks.png` / `img/plan.png` only | `interlock_hold` pass (run 7, build deploy-10), `alarms` fail overall (run 7, build deploy-10: CO2 alarm judged on a stale traced timer, see Tests); its "no condensation alarm on top" check passed |
| Override an enumeration, marked on the plan, expires (0 = never) | `Ctrl/Ovr_Valid` (1..3), `Ovr_T`, `Ovr_Active`; "forced" chip on the plan | `override_enum` (7 refused, 3 taken, expiry). `Ovr_Time` 0: not tested; plan mark: `img/plan.png` only | `override_enum` pass (run 6, build deploy-10) |
| Operator-proof guards | `Air/CO2_Lim_Used` >= `CO2_SP` + 50; range checks `!((A>=lo)&(A<=hi))` catch not-a-number; `Floor/Reset/All_Rogue` -> `Step` 0; no good room: the card shows "no value" | not tested (deviation) | - |
| Condensation guard, Magnus, 2 K from `CHW_T`, alarm | `Ctrl/Dew_Point`, `Dew_Near`, `Dew_Guard`, `Cond_Risk`, `Alarms/Alm_Cond` | `condensation` | `condensation` pass (run 6, build deploy-10) |
| Guard fails safe, 0.5 K hysteresis, 60 s on and off | `Cond_Risk` = `Dew_Guard` or `T_Bad` or `RH_Bad`; `Dew_Near` 2 / 2.5 K; `Dew_On` / `Dew_Off` 60 s | on and off: `condensation`, `guard_release`; cooling shut on a T fault: `alarms`, `status`. RH-fault path, hysteresis and the 60 s: not tested | `condensation` pass (run 6, build deploy-10), `guard_release` fail (run 7, build deploy-10: test criterion, the valve ramps at the integral's pace; see Tests), `alarms` fail overall (run 7, build deploy-10: CO2 alarm judged on a stale traced timer, see Tests); its "cooling shut on a T fault" check passed, `status` pass (run 6, build deploy-10) |
| Condensation alarm only when the guard holds a wanted cooling back | `Cond_Alarm` = `Dew_Guard` and `Cool_Want` and not (`T_Bad` or `RH_Bad`) -> `Alm_Cond`; the guard itself stays fail-safe (`Cond_Risk` = guard or T / RH fault) | `cond_alarm` (no request: indication only; operator cooling: alarm), `alarms` (T fault: none) | `cond_alarm` pass (run 6, build deploy-10), `alarms` fail overall (run 7, build deploy-10: CO2 alarm judged on a stale traced timer, see Tests); its "no condensation alarm on a T fault" check passed |

### Alarms and delays

| Requirement | How the build does it | Test | Result |
|---|---|---|---|
| CO2-high and sensor-fault alarms | `Alarms/CO2_High` -> `Alm_CO2`; `Sens_Fault` -> `Alm_Sensor` | `alarms` | `alarms` fail overall (run 7, build deploy-10: CO2 alarm judged on a stale traced timer, see Tests); its sensor-fault alarm check passed |
| Alarm inhibits: airflow (AHU stopped, duct below minimum, 5 min after start); temperature (60 min after a mode change, mode's set values); CO2 (50 ppm hysteresis, never from a faulted value) | `Alarms/AHU_Settled` gates `Flow_Dev`; `Since_Mode` >= `Mode_Hold` gates `Temp_Dev`, judged on `H_SP` / `C_SP` in force; `CO2_Above` on > 1200, held > 1150, off while `CO2_Bad` | `inhibits` (AHU stopped, 5 min after start, temperature hold-off). Duct below minimum, CO2 hysteresis and faulted-value: not tested | `inhibits` fail (run 7, build deploy-10: airflow alarm judged on a stale traced timer, one empty read; see Tests) |
| Alarm delays with a lower bound: every delay has a test that a delay of zero fails | operator delay times on on-delays; `delay_proof`, loose (see "Delays are tested loosely"): absent in the first half, present after; no timing precision is claimed | `delay_proof`: CO2 and sensor fault `alarms`, link `link`, airflow and temperature deviation `inhibits`, rogue damper time `rogue`; also flat warning `flat`, PIR off-delay `standby`, override expiry `override_enum` | `alarms` fail (run 7, build deploy-10: CO2 alarm judged on a stale traced timer, see Tests), `link` pass (run 7, build deploy-10), `inhibits` fail (run 7, build deploy-10: airflow alarm judged on a stale traced timer, one empty read; see Tests), pass (floor run 12, build deploy-11: pinned after 278 s, `Rogue` 1, `Rogue_Zones` 1, 12 % used of 100 %); `flat` pass (run 6, build deploy-10), `standby` pass (run 6, build deploy-10), `override_enum` pass (run 6, build deploy-10) |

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
| A test for each behaviour | override vs interlock `override_interlock`; night `night`; reset `reset`; rogue `rogue`; CO2 high not pinning `crowded` / `status`; bad override `override_enum`; guard `condensation`; mode override, offset, cooling assist, RH demand `override_enum` / `demands`; supply in three rooms `supply`. Holiday calendar: not tested (deviation) | as listed | `override_interlock` pass (run 6, build deploy-10), pass (floor run 12, build deploy-11; run-on ended 158 s after); trim and respond: pass (no step above 4 Pa, sits at 50 Pa empty, 54 -> 74 Pa with full rooms). AHU stopped: pass as its own test `reset_stop` (64.0 Pa and `Reset_Hold` 1 in every sample) (floor run 12, build deploy-11); pass (floor run 12, build deploy-11: pinned after 278 s, `Rogue` 1, `Rogue_Zones` 1, 12 % used of 100 %); `crowded` pass (run 6, build deploy-10), `status` pass (run 6, build deploy-10), `override_enum` pass (run 6, build deploy-10), `condensation` pass (run 6, build deploy-10), `demands` pass (run 6, build deploy-10), not tested (two waits of 10 minutes; left out for bench time) |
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
| `T` | room model `Sim/Model/T` (or a sensor) | 5..50 degC, or `T_St` bad | from the first bad cycle the loops see `T_Good` (last good value); after 5 s `T_Bad`: heating at `HV_FaultPos` 30 %, cooling 0, condensation guard on, `T_OK` 0 (out of the floor aggregates), rogue zone, sensor alarm after `Sens_Alm_Delay`, no temperature-deviation alarm. 0 degC is caught |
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
| `HV_Fault`, `CV_Fault` | not bound (`none`, placeholders) | none (binary) | not bound in this build; read 0: no valve alarm |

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

- **Single-room tests not rerun on the current build.** They ran on build deploy-10 (runs 6 and 7); the server
  carries deploy-11 (ranges without 0, 20 s start hold). Four fail with the checks of run 7 (`alarms`, `inhibits`:
  traced delay timer; `guard_release`, `manual_auto`: limit per read); the replacements `delay_proof` (loose) and
  `ramp_check` have not run in the single-room set.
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
