# AHU01: a generic air handling unit for EBO

Prompt to reproduce this with the skill: [PROMPT.md](PROMPT.md)

Supply and extract fan with duct pressure control, rotary heat recovery, heating coil with pump, cooling coil,
filters, freeze and frost protection, night cooling and night heating. Everything is generated from Python and
loaded into EcoStruxure Building Operation 7.1 by script (skill `ebo-workstation`).

**Repaired (2026-12-27) and measured on the server (2026-12-28, table below): one wrong sample stopped the unit until someone
pressed Reset.** Found by reading. `Freeze_Latch` took bare range checks of TE1 and TE2, and every critical cause latched in its first cycle. Now:

- a critical cause has to stand for 5 s (`Crit_Delay`) before it latches: freeze, supply and exhaust fire temperature, `HN_Pres_In`, `HN_Temp_In`.
  The fire input `FA01` and the stop button `SB01` still latch in their first cycle: that is their duty, and one false cycle of them stops the unit;
- the controllers work on the last good reading of a temperature; a sensor is faulty after 5 s out of range (`Sens_Fault_Delay`);
- `Time_Schedule` has an off-delay of 5 s, so that one cycle without it no longer stops the fans;
- the pre-heat is decided 6 s after the start from an outdoor temperature that has stood on one side of its limit for 5 s, not from ONE reading.

**The price: the device commands wait too, not only the latch.** `Run` falls with `Critical_Alarm`, and that is the OR of the latches, so for 5 s
after a real cause nothing is taken away; a cause shorter than that does not stop the unit at all. Measured in cycles of 1 s from the first wrong one ([results/twin-server.txt](results/twin-server.txt)); critical alarm, end of `Run` and end of the fan command come together:

| Cause | Fans, dampers, valves react | Before |
|---|---|---|
| freeze (TE1, TE2 at or below `Freeze_SP`, or above the sensor range) | 1 to 5 cycles nothing, off in the 6th, `TV1` to 100 % | off in the 1st |
| fire temperature (TE2, TE7) | 1, 4 and 5 cycles nothing, off in the 6th of 10 | off in the 1st |
| heat supply (`HN_Pres_In`, `HN_Temp_In`) | 1 to 5 cycles nothing, off in the 6th | off in the 1st |
| pump P1 without running feedback | after its own `P1_Fdb_Delay` of 30 s (31st cycle), nothing added | the same |
| fire input `FA01`, stop button `SB01` | in the 1st cycle | the same |
| schedule off | 1 and 4 cycles nothing, off after 5 s | off in the 1st |

A value out of the sensor range (150 °C) for 1 or 4 cycles, `HN_Pres_In`, `HN_Temp_In` or the schedule wrong for 1 to 4 cycles
leave `TV1` within -0.5 .. +0.3 % and the supply air within 0.1 K of an undisturbed copy of the unit. A start with three wrong outdoor readings around it decides the pre-heat as the undisturbed copy does,
on a cold and on a warm day; the program before the repair got it wrong both times. The column "Before" is from the run of 2026-12-28 ([results/twin-server.txt](results/twin-server.txt)); the present program ran
again on 2026-12-30, 4.5 h beside the published one before it and an undisturbed copy: 55 of 55 cases pass ([results/twin-server-20261230.txt](results/twin-server-20261230.txt), with the sha256 of both programs, of the file with CRLF line ends as it was loaded; the file here has LF). No I/O, the plant is the model `AHU01-SIM.aut`.

**Repaired (2026-12-30): the 5 s are the sum of the wrong time, not one unbroken stretch.** Before, every good reading started the 5 s again, so a contact that chatters or a temperature that dithers across its limit tripped late or never.
Now the wrong seconds add up, and only 5 good seconds in a row clear the sum. On the server, in cycles from the first wrong one:

| Wrong readings | Now | Before |
|---|---|---|
| 3 wrong, 1 good, 3 wrong | trips at the 7th | no trip |
| every second cycle wrong | trips at the 11th | no trip in 20 |
| every fifth cycle wrong | trips at the 26th | no trip in 30 |
| 1 wrong, 7 good, five times over | no trip | no trip |

*The price:* a disturbance that comes back within 5 s now stops the unit; one wrong reading every 5 s is enough after about 25 s. A temperature that crosses its limit at 0.01 K per s with a dither of +-0.3 K trips -5 to +12 s
around the true crossing, before it was up to 34 s after it (offline, [results/protect-offline.txt](results/protect-offline.txt), 41 runs each). This holds for freeze and fire temperature and for the two contacts of the heat supply.

During the 5 s of a freeze the return water control of the heating coil works on: it is active below about 20 °C return water and opens `TV1` by
itself, on the last good reading if TE1 has left its range. A freeze thermostat or fire function that must not wait belongs in hardware or on `FA01`.

**Repaired (2026-12-30): a not-a-number reading counted as good.** The range check was written `(A<MinTemp)|(A>MaxTemp)`, which is false for not-a-number, so such a value was kept as the last good reading, and ONE of them took the
heating valve `TV1` away until the program started with empty memories. Now it is `!((A>=MinTemp)&(A<=MaxTemp))`, and such a reading is a sensor fault like any other out of range. Offline, twelve temperatures with 1, 3 and 30 such readings: every output stays a number
([results/protect-offline.txt](results/protect-offline.txt)). That a server makes not-a-number and that comparisons with it are false was measured with `LN(-1)` (7.1.1, 2026-12-30); whether a sensor or a binding ever delivers one is not measured.

**Repaired (2027-01-01), offline and for one case on the server: ONE wrong reading inside the sensor range moved the supply air for three quarters of an hour.** The four stage controllers of the supply temperature (rotor, cooling coil heating, heating coil, cooling valve) were PIDA blocks that went on from the final command of the
cycle before: a high reading drove the command to 0, the next good one added the whole jump of the error back, and what the loop had found was gone. Now each is a PI in expressions with an integral of its own (`ST/HRU_I`, `CCH_I`, `HC_I`, `Cool_I`), which follows the stage output only while the stage is not in control.
It begins without a jump, on the middle one of three good readings in a row of `TE2`; after a sensor loss it waits for them. An integral time of 0 or less stops the integral.
*Offline* (`stage_loops.py`, [results/stage-loops.txt](results/stage-loops.txt)): all four controllers, one reading 10 or 40 K wrong, settled and around the take-over, 168 cases, each beside a plain PI law and the version before. 2 cases are more than 2 % further off than the plain law, before it was 86
(worst by supply air: heating coil nearly shut, +40 K, valve 60 % too far open, supply air 7.2 K too warm, 56 min; worst by valve: cooling valve, the last reading before the take-over -40 K, 99.7 % too far open, 18 min, 3.1 K too cold; the cooling coil with warm water, +40 K: 80 %, 13 min, 6.0 K too warm). The 2 that are left: a wrong reading just before the heating coil takes over makes the 30 s of the stage change begin again (at most 3.8 %, 0.8 K, 18 min); the version before does the same.
The case first found, `TE2` = 60 °C for 1 s at 0 °C outside ([results/one-sample.txt](results/one-sample.txt), `one_sample.py`): 0.0 K now, before -3.7 .. +6.2 K and 52 min.
Two wrong readings out of the first three still count as real. How far that moves the supply air was not run for this unit; in the neighbouring example `../apartments` it is as much as one wrong reading did before.
*On the server* (7.1.1, 2027-01-01, both programs side by side for 4.5 h, each with its own plant model and an undisturbed copy, -5 °C outside, [results/twin-server-20270101.txt](results/twin-server-20270101.txt)): after one `TE2` = 60 °C in a settled unit the valve stayed within 0.1 % and the supply air within 0.1 K;
with the version before the valve was up to 15 % off both ways, the supply air -3.6 to +2.5 K, 50 min until it stayed within 0.5 K. Two more cases ran and separate nothing, because the version before passed them too: `TE2` = 5 °C, and `TE2` = 60 °C after a start, which fell into the pre-heat pulse.
For `TE2` = 5 °C an earlier run of the version before ([results/twin-server-20261230.txt](results/twin-server-20261230.txt)) had shown the valve 12 to 22 % too far open; there the event before was only 240 s old, so that may have been its rest.

**Known fault: with little heat asked for, the supply air can swing without end.** Seen on the server (7.1.1, 2026-12-31) with the program, its plant model as a second program, and the conference room floor (`../confroom`) on the unit; -5 °C outside, set value curve lowered
to 17.5 / 12 °C (`ST/SP_Y1`, `ST/SP_Y2`; the example has 21.5 / 16), heating coil controller as delivered: `ST/HC_Gain` 1.5, `ST/HC_Ti` 45 s. The supply air went between 13.2 and 18.0 °C, one swing in 10 to 11 min, the heating valve `TV1` between 0 and 17 %. It did not
die out over the 47 min recorded. The duct pressure rose at first and stood still for the last 18 min while the swing went on, so it is not the cause.
*Cause: open.* **Corrected 2026-12-31:** this note said that the bindings between program and plant model carry new values every 10 s on the server, and gave that as the probable cause. That was wrong. It was read from a setting (`TransferRate` 10), not measured.
Measured since, on the same server with two small programs in the same 1 s task: a binding carries the value in every cycle, with `TransferRate` 1, 3, 10 and 30 alike (682 cycles, no value left out). Between other servers, other task cycles or hardware points it was not measured.
*What the offline interpreter says (with the plant model, not EBO; `swing_check.py`, [results/swing-offline.txt](results/swing-offline.txt), this program and the version before):* with values passed every second, as on the server, the same case settles, so the interpreter does not reproduce the swing. With an artificial interval of 10 s it gives nearly the same swing (13.4 to 18.4 °C, valve 0 to 18 %, 10.4 min in
the third hour). So the loop has little margin against a delay, and something this model lacks is in play on the server; what it is, is not known. *Softer settings, offline only, with that artificial interval:* gain 1.0 with 200 s, and 0.7 with 120 s, end the swing at -5, 0 and 5 °C outside. **They are not a recommendation:** on the server
gain 1.0 with 200 s ran once (2027-01-01): no swing, but after the start the supply air went up to about 26 °C and down to about 13.4 °C and was still creeping back 4 h later. Gain 0.7 with 120 s has not run on a server.
*Tried again on the server, 2027-01-01,* without the conference room floor: both the version before and the present program settled and did not swing in 4.5 h. So the swing was not reproduced, and its cause stays open. **The new stage controllers are no repair of it:** offline, with the artificial 10 s, they swing just like the ones before (13.4 to 18.4 °C in the third hour, same record).

**The program check finds nothing any more** (2027-01-01). Until then `make_program.py` let four findings of `check()` in `scripts/aut.py` through: the four stage controllers took their tracking signal from the final command of the stage and not from the block's own output. They are gone with the repair above, and so is the list of exceptions.

**Known property: some starts may rest on ONE reading.** The stage controllers of the supply temperature do not any more (above). The return water control of the heating coil, and the fan controllers, are the blocks PIDA and PIDP. How they take their start when they are released was not measured on this unit, and the
offline interpreter runs this program only with its nested blocks laid flat and PIDP taken as PIDA, so it does not answer that. What another example shows on the server (`../dh-ex2/wrong-state-server.txt`, the program before its
repair): a PIDA forced to 0 % (mode 3) while its measured value reads 150 °C for one or two cycles does not open afterwards, so it does not take that value into its memory while it is forced.
Not known: what a wrong FIRST reading after the release does on the server, and anything about PIDP. The choice of pre-heat at the start no longer rests on one reading (above).

**What can be forced past the protections (measured 2026-12-27 on the server, WorkStation 7.1 with an administrator).** The eight latches of the critical
alarms and `Critical_Alarm` are computed values, and none of the three ways that were tried moves them:

- WorkStation shows them greyed out, without a `Force` button; the menu of the value has no such command either.
- An MQTT message that writes 0 to `Freeze_Latch` changes nothing (the latch stood at 1; a small program that read it once a second never saw it at 0). The same
  client changed the set value `Freeze_SP` at once.
- WorkStation refuses to bind the output of another program to `Freeze_Latch` or to `Critical_Alarm`.

How the small program's counts were read is not in the record: most likely by single calls through the hypervisor's agent, which can return the answer of an earlier call (found 2026-12-31, `../confroom/README.md`). Take that one point as read without protection; the greyed-out rows and the refused binding were seen on the screen.

Not tried: a binding brought in by an import file, a Script program, the program in a controller.

This is why `Critical_Alarm` is built from the latches alone and not from latches and causes. A latch is set 5 s after its cause (`Crit_Delay`; pump P1 after `P1_Fdb_Delay`; fire input and
stop button at once), its reset is refused while the cause stands, and none of the ways tried forces it away. OR-ing in the causes would take the 5 s away again: one wrong reading
would stop the unit, the fault repaired above (by reading, and the force measured as above).

**The program's inputs and output blocks can be forced, and no protection in the program helps against that.** Each has a `Force` button.
- *Input.* `FA01` forced to off set `Fire_Latch` (measured). The other way round, `FA01` forced to on hides a fire alarm for as long as the force stands (by reading); the same holds
  for `SB01`, `HN_Pres_In`, `HN_Temp_In`, `P1_Fdb` and the temperatures.
- *Output.* `TF01_Cmd_OUT` forced to on stayed on while `Critical_Alarm` stood (measured): a fan bound to that output would run through a fire alarm.
- WorkStation marks a forced value with a hand and an orange `Unforce` button. Give the right to force to few people, look for forced values
  before the unit is handed over, and wire fire stop, frost thermostat and emergency stop in hardware as well.

**Known property, by reading, not measured: a fan that does not run only raises an alarm.** `TF01_Fdb` or `PF01_Fdb` missing while the fan is commanded gives an
alarm after 900 s and nothing else: the command stays, the other fan runs on, and the heating coil, the cooling coil and the heat exchanger go on controlling without air
in that duct. Until this is changed, look at the fan first when the supply temperature runs away.

| File | What |
|---|---|
| `DESCRIPTION.md` | description of operation: plant, I/O list, functions, alarms, setpoints, texts of the info boxes |
| `FUNCTIONAL_DESCRIPTION.html` | the same unit as an engineer's functional description (open in a browser): plant, the MP-C-36A in a distributed BACnet/IP system, I/O list, description of operation, alarms, setpoints. Checked against the program on 2026-11-22 |
| `make_program.py` -> `AHU01.aut`, `io.json` | controller program: 794 blocks in 21 hierarchical blocks, 33 alarm blocks, 8 modules, one PI per heating / cooling stage. `--only NAME` builds one function group alone. Notes and a test plan: `PROGRAM_NOTES.md` |
| `make_sim.py` -> `AHU01-SIM.aut`, `sim_io.json` | plant simulation (175 blocks) from a model fitted to trend data of a real unit (not included): test conditions and fault switches in module `TEST`. `SIM_NOTES.md`, `check_sim.py` |
| `make_hmi.py [--bench]` -> `AHU01-HMI.tgml`, `hmi_binds.json` | operator graphic: two ducts, components in plant order, turning fans, drifting air and running water marks, air colours by season, an info box per component, setpoints, alarm lamps, test bench panel. `HMI_NOTES.md`, preview `AHU01-HMI_preview.png` |
| `make_dashboard.py` -> `AHU01-objects.xml` | 20 trend logs, 3 trend charts, the dashboard `Measurements` (WebStation), the two weekly schedules (`Schedules/Time_Schedule`, `Schedules/Night_Schedule`) |
| `make_binds.py` -> `binds.json` | every binding of the set (165), written into an export by `ebox.py bind` |
| `deploy.sh` | all of the above onto a server, bound and running against the simulation: about 7 minutes |
| `make_controller.py`, `deploy_mpc.sh` -> `AHU01-MPC-points.xml`, `mpc_binds.json`, `MPC_IO.md` | the same program in a SpaceLogic MP-C-36A made offline: I/O points on terminals, bindings, terminal list |

## On a server, with the simulation

`./deploy.sh` (default `/Server 1`, folder `AHU01`). Then open `AHU01/Graphic` and press Reset once. The unit
runs in automatic when `Schedules/Time_Schedule` is on (mon-fri 06:30-18:30, sat-sun 09:00-15:00 by the server clock;
open the schedule in WorkStation to change the hours, or set the mode selector to Manual to run outside them). Test conditions are in the yellow panel of the
graphic and in `AHU01/SIM/TEST`. The dashboard is `AHU01/Dashboard/Measurements` in WebStation.

Seen on the bench (2026-11-22), outdoor -5 °C, heating season: pre-heat loads the heating valve with 75 %, then the
heating coil controller takes over; settled: supply air 19.4 °C at a setpoint of 19.4, heating valve 15 %, heat
recovery 100 %, ducts 79 / 59 Pa at 80 / 60 with the fans at 46 / 34 % (the model's own calculation: 46 / 35 %,
valve 15 %). Cooling season at 30 °C outdoors with extract air cooler than outdoor air: the
rotor leaves the heating side, comes back as cooling recovery up to 100 %, then the cooling valve is released and
controls at a few percent; the supply temperature swings about +/- 0.8 K around the setpoint for a while (the
simulated cooling coil is strong at small openings; `ST/Cool_Gain` is the value to lower).

## How it runs

- **Start**: mode selector Auto and `Schedules/Time_Schedule` on (or Manual): dampers open, extract fan after
  30 s, supply fan after 60 s, both ramp to their duct pressure setpoints (80 / 60 Pa). Outdoors at or below 9 °C
  the start loads the heating valve with 75 % and holds the heat exchanger at 100 % for 20 minutes.
- **Supply temperature**: setpoint from the extract temperature (21.5 °C at 18 °C extract down to 16 °C at 23 °C).
  One PID controller per stage, one in control at a time: heat exchanger, then the cooling coil as a heater if its
  circuit carries warm water (`Operation/Heating_Mode`), then the heating coil. A stage is released when the one
  before has been at 100 % for 30 s and handed back when its own output has been at 0 % for 30 s. In the cooling
  season the cooling side takes over when every heating output is 0 and the supply air is 0.5 K too warm: heat
  exchanger first when the extract air is at least 2 K cooler than the outdoor air (cooling recovery), then the
  cooling valve.
- **Season**: Auto by yesterday's mean outdoor temperature (cooling from 11 °C, heating from 9 °C), or forced
  with the `-` / `+` buttons in the header of the graphic. The graphic changes its air colours with the season.
- **Night**: outside the time schedule, inside `Schedules/Night_Schedule`, the unit starts by itself for night
  cooling (room above 22 °C, cooling season) or night heating (room below 18 °C, heating season).
- **Protection**: freeze (coil return water or supply air at or below 6 °C), fire alarm, emergency stop, pump
  fault, heat supply faults and the two fire risk temperatures stop the unit and latch until Reset. The coil
  return water is kept at 10 °C or more at all times. Pump P1 runs in cold weather and whenever the valve is
  open; it stops only when the outdoor sensor, the intake air (unit running) and the return water all say warm.
  The heat exchanger slows down when its pressure drop shows frost.
- **Alarms**: 33 alarm blocks in three classes (A stops the unit, B fault, C service), shown as lamps on the
  graphic.

Everything is in `DESCRIPTION.md` with formulas and the list of setpoints.

## In a controller (prepared offline, not downloaded)

`./deploy_mpc.sh` (default `/Server 1/BACnet/IP Network`, device `AHU01-MPC`; the BACnet Interface must exist: New >
BACnet Interface on the server). It makes the MP-C-36A, loads the program as a SpaceLogic Function Block Program,
imports the I/O points with their terminals and writes the bindings: program inputs read the points, output points
read the program's output blocks. Result on the bench: 39 points, 73 bindings, read back in
`AHU01-MPC-export.xml`. Graphic, trend logs and dashboard go in as on the server, with the program path of the device.

Terminals: `MPC_IO.md`. 34 points are wired; outdoor temperature, the three room temperatures and the remote
reset come in as BACnet values, because 39 points do not fit on 36 terminals (an IP-IO-DI10 beside the
controller is the other way). An automation server (AS-P) cannot be prepared like this: it needs a connection.

## Over MQTT, with a FUXA view (live values seen in FUXA 2026-11-22; 92 of 92 topics on the broker: not proven, no record)

The count of 92 is not proven: it comes from one call through the hypervisor's agent, read without protection against the answer of an earlier call (found 2026-12-31, `../confroom/README.md`), and no record of it was kept. The live values were seen on the FUXA page.

`./deploy_fuxa.sh` (same arguments as `deploy.sh`), after `deploy.sh`. It has EBO publish 92 signals of the
program to the Mosquitto broker on the same machine and loads a FUXA view of the unit that reads them back
(findings, section MQTT, for broker and FUXA).

- `make_mqtt.py` -> `mqtt_points.json`, `AHU01-mqtt.xml`, `mqtt_points.ps1`: the points (measurements, control outputs, states and
  modes, setpoints in use, critical alarm and the 33 alarms; the graphic's binds less the sensor fault flags and
  the operator setpoints), each checked to be a public signal of `AHU01.aut` and to agree with `hmi_binds.json`.
  Three Data Groups under the MQTT client `/Server 1/IoT/Broker`: `AHU01_Meas` (25), `AHU01_Ctrl` (33),
  `AHU01_Alarms` (34); event driven plus every 10 s.
- Topics: EBO names each topic after the data point's path, so the unit's signals arrive as
  `Server 1/AHU01/AHU/<Module>/<Signal>` (e.g. `Server 1/AHU01/AHU/Inputs/TE2`), payload the plain value: binary
  0 / 1, run mode and selectors as their number, an alarm as its alarm state (0 normal, 1 alarm, 2 acknowledged,
  3 reset, 4 disabled, 5 fault). A free prefix such as `ahu01/` is not available with what has been tried: the
  Data Group has a Topic field, but only "empty = EBO path" has been seen working.
- `make_fuxa.py` -> `AHU01.fuxa.json`: MQTT device on `mqtt://127.0.0.1:1883`, one tag per topic (tag name = bind
  name of the EBO graphic), one view `AHU01` (1540 x 900) in the arrangement of the EBO graphic: header with
  run mode, selectors, season, night modes, critical alarm; extract duct on top (right to left), supply duct
  below (left to right), rotor across both, coils with pump and valves, fans and dampers as lamps, live values;
  alarm lamps on the right. Read-only; numbers and lamps only (what FUXA can be given without clicking).
- `deploy_fuxa.sh`: makes the IoT Interface and the client if missing, deletes the three groups and imports them
  again from `AHU01-mqtt.xml` (written by `make_mqtt.py` with `objects.py` `mqtt_group()`), lists what the broker
  receives for 25 s and counts the topics, then `ebo.sh fuxa AHU01.fuxa.json`. About 2 minutes. Show it with
  `ebo.sh run "Log (Web-Top 'http://127.0.0.1:1881/' 'FUXA' 0 0 1600 1000)"`.

After a new `deploy.sh`: run `deploy_fuxa.sh` again (the groups point into the folder that was deleted and imported).

`mqtt_points.ps1` (data points picked in the dialog, one by one) is kept for reference only: on modules with many
signals it picked wrong rows (32 of 92 right). The import file is the way that works.

## Not verified

Download to a device, live I/O, the alarm objects tripping in the alarm list, and most rows of the test plan
in `PROGRAM_NOTES.md` (start, run, pressure control and the temperature sequence were seen working).
