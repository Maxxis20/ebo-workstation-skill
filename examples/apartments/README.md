# Apartment block on EBO 7.1: room-compensated heating, leak watch, water metering, ventilation

Schneider EcoStruxure Building Operation 7.1, Enterprise Server alone, Function Block programs generated from
Python, plant models in Function Block programs too, TGML pages. The task: the full prompt in [PROMPT.md](PROMPT.md),
with the requirements and the pass limits this README, the tests and the results cite.

**State**: only stage **S1 ran on the server** (EBO 7.1 Enterprise Server: the site, the substation and its model,
the building aggregate and one apartment, A11, with its model, the four pages and the pop-up): all six S1 programs
compile and load. Of the 11 S1 tests, run on the server on 2026-12-31 with the present program, 8 passed, `stale` failed on a fault of the program (repaired since, not repeated on the server, below), and `humid` and `cold` were NOT JUDGED live because the test's reader
lost samples; read afterwards from the kept trace of the same runs, every check of the two passes (EBO column of the test table). Stages **S2..S4**
(30 apartments, fans) ran **only in the offline simulator** `autsim.py` (NOT EBO, see "Offline model check"); of them
only the fan program and its model have been loaded on a server, for the comparison of the loops below. Offline, run on
2026-12-27 and, for `leaks`, on 2026-12-30: 21 of 21 tests pass. `leaks` failed on 2026-12-27 because of the test, now repaired: it took the start value of the
litre counter in the one cycle in which a leak is found.

**Repaired (2026-12-31): the test harness lost about 5 % of its trace messages.** Every version published before had this fault. Six of the eight trace clients each lost 21 messages a minute, 126 together ("Publish MQTT message failed: Buffer full, dropping new
message" in the server's `trace.log`): each carried an event group of 60 points and a snapshot group of 61, once a minute both went out together, and about 100 messages fit. For each lost message the server also wrote an event and an alarm record.

- *Now* (`make_iot.py`): every group goes out as a whole every 10 s, at most 60 points per client, one group per client. In the 9 h of the live tests of 2026-12-31 the server's log names no dropped message.
- *A block deployed before the repair* still has the old harness: delete `Block_IoT` and those numbered after it in WorkStation and import the new `Block-iot.xml`. The harness is for tests only; programs, pages and trend logs do not use it.

**How the live tests read, changed on 2026-12-31, after the traces kept until then had been searched for holes.** *Before:* the newest value of each point at the moment it arrived. *Now:* every sample carries the server's own time stamp and is judged in order with its own time, late or not (`trace_rows.py`).
A delay counts from the round in which the program shows the write, not from when the test meant to write; this touches every test that writes and waits: `stale`, `window`, `cold`, `humid`, `meter`, `curve`, `retn`, `summer`, `dhw`, `leaks`. *Unchanged:* the limit of 25 s. If a group of points is without a complete round for longer
than that in the time a test judges, the result is `NOT JUDGED`, neither passed nor failed: a hole can hide a fault as well as make one. The records that ended so are kept with their holes (`results/live/*-not-judged-*.txt`, `humid.txt`, `cold.txt`).

- *Property of this bench server:* about once an hour it sends nothing for 26 to 45 s, on nearly all points at once, and then every sample of that time; the cause was not found. EBO's own **scheduled backup** locks the server while it copies the configuration, here every **Sunday at 03:00** for 72 to 112 s. Look up the hour on your server and run no test across it.
- *Old answers, found the same day:* the bench reads the server machine through its hypervisor's agent, and that path sometimes hands out the answer of an earlier call without an error (7 of 250 numbered calls). In the first seven tests of the day this cost the reader whole stretches of the trace: four holes of 30 s in `humid`, one in `cold`.
  An old value could not count as new, the time stamps exclude it. From `dhw` on every call carries a number and a foreign answer is refused (76 in four tests); those traces have no hole. On the EBO machine itself, where `scripts/ebo.sh` runs, this path is not used.

**Repaired (2026-12-31): a meter change counted as water drawn.** When a water meter was replaced and its count started at 0 again, the program added the old count one cycle too late: for that cycle the total lost the count of the old meter, and its way back showed as the flow of one minute, the whole history of the meters
(offline 644 l/min with 644 l on two meters). With `Set/Burst_Fast_Delay` at 120 s or less it tripped a false burst alarm; a figure taken in that very second (midnight, 02:00, 05:00, full hour) stayed wrong. Now the total of the cycle of the change is worked out from the last count. The test `meter` could not find the fault,
it never compared the total before the change with the one after; now it does: it fails on the program before the repair (offline, `results/offline/meter-before.txt`) and passes on this one, offline and on the server (141 -> 153 l across the change, 2026-12-31).

**Known property: in that one cycle `Leak_Lost` shows a wrong figure**, the litres since an older starting point (151 l in the test), because the stored
starting point follows one cycle later. From the next cycle on it counts right (25.0 l/min at 25 l/min). It is a display value; no alarm uses it.

**Repaired (2026-12-27) and measured on the server (2026-12-28): one wrong supply temperature shut the heating until someone reset it.**
The high limit compared the raw sensor value, so `TS` above 75 °C for one cycle of 1 s, also a value out of the sensor range such as
150 °C, latched `HL_Trip`. Now it judges only a value inside the sensor range (0 to 120 °C), and only after it has stood for 5 s
(`HL_Over`). A value out of range is the sensor fault: last good value at once, `TV1_FaultPos` after 5 s. Offline (`high_limit.py`,
[results/offline/high-limit.txt](results/offline/high-limit.txt)): 150 °C for 1 or 2 cycles does nothing, for 10 cycles it is a sensor
fault without a latch; 90 °C latches after 10 cycles and not after 2. The live results below (2026-12-31) are from the program with this repair.

*The price of the repair.* At the cycle of 1 s it takes 5 cycles above 75 °C (and at most 120 °C) to trip; before it was one.
A REAL over-temperature of up to 4 s is therefore not caught any more, and a longer one shuts the valve 4 s later than before. A reading
above 120 °C never trips the limit: if the supply really got there without having stood between 75 and 120 °C for 5 s, the program would
call it a sensor fault and hold the valve at `TV1_FaultPos` (30 %), where it used to shut it. The limit in the program does not replace a
separate safety thermostat.

What the 4 s are worth, offline on the plant model with the valve at 100 % by hand, outdoor -5 °C: the supply peaks at 77.0 °C, before it was 76.6 (+0.36 K), and stays above 75 °C for 24 s, before it was 19 s. 

**Repaired (2026-12-30): the 5 s are the sum of the time above the limit, not one unbroken stretch.** Before, every good reading started the 5 s again. Now the seconds add up and only 5 good ones in a row clear the sum: 90 °C for 3 s, 1 s good and 90 °C for 3 s
latches the limit, on the server too, where the version before did not. *The price:* one reading above 75 °C every 5 s trips after about 20 s. With the supply rising 0.01 K per s through 75 °C and a dither of +-0.3 K the trip comes
6 s before to 10 s after the true crossing, before it was up to 31 s after it (offline, [results/offline/high-limit.txt](results/offline/high-limit.txt)).

**On the server** (Enterprise Server 7.1, 5.3 h in real time; `twin/`, [results/twin-server.txt](results/twin-server.txt)): a supply reading of 90 °C for 2, 3 and 4 s trips nothing any more and moves
the valve by at most 0.6 % once the reading is right again; 5 s and more trip the limit. The program before tripped at the first of them, 2 s, and the heating stayed shut.

**Repaired (2026-12-27) and measured on the server (2026-12-28): one wrong reading inside the sensor range moved a valve or the fan for
minutes.** The supply valve, the hot water valve and the extract fan share one PI (`vpi` in `aptlib.py`). It started each cycle from the
final command, so a reading that drove the output to a limit for one cycle overwrote what the loop had found. Now it has an integral of its
own (`TV1_PI_I`, `TV2_PI_I`, `Fan_PI_I`), which follows the final command only for a named cause: manual, high limit, sensor fault, switched
off. A limit alone leaves it alone. Beside a plain PI law on the same plant models (`loop_check.py`,
[results/offline/loop-check.txt](results/offline/loop-check.txt)), one wrong cycle of 1 s, largest difference afterwards to the same run without it:

| Loop, wrong reading | Before | Now | Plain PI law |
|---|---|---|---|
| supply 74 °C | 21.5 % too far open, 262 s | 0.6 % | 0.6 % |
| supply 0 °C | 27.9 % too far shut, 273 s | 1.0 % too far shut, 4 s | the same |
| hot water 0 or 20 °C | 68.6 % too far shut (shut), 93 s, water 11.2 K too cold | 1.7 % too far shut, 12 s, 0.1 K | the same |
| hot water 90 °C | 31.1 % too far open, 44 s, 4.6 K too hot | 3.7 % too far open, 25 s, 0.2 K | the same |
| fan 1000 Pa | 30.7 % too fast, 117 s | 2.3 % too fast, 7 s | the same |

The seconds are the time more than 1 % off. The plain law reads its sensor one cycle late here, as the program does, so what that cycle costs is not in the table. Of 69 cases (wrong readings for 1, 2 and 10 cycles; set value steps, sensor lost, hand operation, stop, restart) 0 are more than
2 % further off than the plain law, on either side; before the repair it was 29. A start is still no step: with a large error the integral begins
below 0. The restart is judged on its last 10 minutes only, which hides the fault that follows here.
**A restart costs more than in the version before (since 2027-01-01).** Largest distance to a plain law that keeps its integral, same table for both ([results/offline/loop-check.txt](results/offline/loop-check.txt), version before: [loop-check-published-20270101.txt](results/offline/loop-check-published-20270101.txt)):

| Restart | This program | Version before |
|---|---|---|
| supply | valve 35.9 % too far shut, 282 s, 9.2 K too cold | 27.1 %, 277 s, 8.3 K |
| hot water | 68.6 % too far shut, 97 s, 12.1 K too cold | 68.6 %, 92 s, 11.5 K |
| fan | 49.3 % too slow, 155 s, 75.6 Pa too low | 49.3 %, 153 s, 72.9 Pa |

Hot water and fan: the loop waits for three good readings, two seconds more, before it begins. Supply: that too, but mainly the curve asks for the right, higher set value at once, and the distance is to a plain law that follows each program's own set value. Beside ONE plain law with the right set value the order turns round
(a start in `../confroom/results/loop-starts.txt`, second table): this program up to 11.4 K too cold and right at the end, the version before up to 14.8 K, its valve still 2.3 to 2.5 % too far shut in the last 10 of 90 min.
A wrong reading that lasts moves a plain PI too: 10 cycles at 90 °C leave the hot water valve up to 31 % too far open for 56 s.

**Repaired (2027-01-01), offline and on the server: after a start the heating curve began at 0 °C outside.** The memory of the outdoor filter (`Outdoor/OT_F`, 2 h) started at 0 °C: at -20 °C the supply set value was 18 K too low at the start, 15.9 K after 15 min, 6.6 K after 2 h, and at +15 °C 16 K too high at the start.
Now the filter begins at the middle one of the last three readings when the 20 s of the start hold are over, is their running mean until 2 h have passed, and a filter of 2 h after that. After a loss of the outdoor sensor longer than that it begins again the same way; for a shorter one it goes on in part.
Offline (`outdoor_start.py`, [results/offline/outdoor-start.txt](results/offline/outdoor-start.txt); "right" is the range between a filter that always saw the true temperature and one that begins at it when the readings come alive): from the 5th reading on within 0.6 K in every case but one, also with one wrong
reading of 40 K among the first ten and with the sensor lost for 12 h (before: 9.5 K, for hours). After a whole minute of zeros at the start it is 1.2 K off after 15 min.
On the server (7.1.1, 2027-01-01, -5 °C outside, after a fresh load, [results/twin-server-20270101.txt](results/twin-server-20270101.txt)): the curve asks for 45.5 °C, and the supply was at 45.5 °C after 10 min; with the version before at 41.3 °C after 10 min and 43.8 °C after 2 h, just what a filter that starts at 0 °C gives. Other outdoor temperatures, a lost outdoor sensor and wrong first readings ran offline only.

**Repaired (2027-01-01), offline: an integral time of 0 gave the FASTEST integral.** A server gives `X/0` = `X` (7.1.1, measured), so with `Ti` at 0 the integral moved by gain x error in every cycle, as with 1 s. Now a time of 0, a negative one and one that is no number
stop the integral, and the P part works on. Here that is `TV1/TV1_Ti`, `DHW/TV2_Ti` and `Set/Ti` of the fan. Offline with 0 the supply valve swung between 0 and 100 %,
hot water valve and fan were up to 3 % off the P part; now all three are the P part to 0.1 % (`../confroom/ti_zero.py`, `../confroom/results/ti-zero.txt`). Not run on a server; the programs compile there.

**Repaired (2027-01-01), offline: a room sensor that came back after a long silence counted as stuck.** The check for a value that does not move (`Sensor/T_Flat`, `RH_Flat`) ran its timer while no report came.
*Measured on the server with the version before (7.1.1, 2026-12-31, test `stale`, short times):* after about 3 h without a report the alarm "Apartment sensor fault" came with the first reports and `T_Valid` stayed 0 for 30 min of simulated time, until the value had moved by more than 0.05 K.
Now the timer stands still while the sensor is silent for more than `Stale_Time` (45 min); it neither counts nor clears. Offline with the times as delivered (`silence.py`, [results/offline/silence.txt](results/offline/silence.txt)), silences of 0.5 h to 60 h, the first value as before, 0.02 K from it or 1 K from it: valid with the
first report in all 30 cases, before 12 of them showed the fault, 9 for 30 min and 3 (silent for 5.5 h) at the first report only, where the value was valid at once. *The price:* a sensor that really is stuck AND drops out is found later: silent for 8 h after every 2 h of reports, after 21 h instead of 6. The live test `stale` was not repeated with the repaired program.

**Repaired (2026-12-30): after a restart or a stop the extract fan came up too slowly.** The integral of `vpi` had 0 as its lower bound and not what is missing to the fan's minimum of 20 %, so after a restart the fan stood at 20 % for 10 s and was up to 19.8 % too slow.
Now the bound follows the P part. Offline, at 70, 120 and 160 Pa, the version of 2026-12-30 beside a plain PI law on the true pressure ([results/offline/fan-start-published-20270101.txt](results/offline/fan-start-published-20270101.txt); the program before it: `fan-start-before.txt`): after a restart up to 3.1 % slower, more than 1 % for up to 10 s;
after a stop of 5 min within 0.5 %; after a lost sensor it jumped from the pressure held from before the fault: -4, +6 and +14 % off, up to 88 s.
Since 2027-01-01 the loop waits for three good readings, which takes 2 s, and one cycle more for the hold block: after a restart the fan is up to 6.1 % behind a plain law that starts at once (160 Pa, more than 1 % for 38 s, 5.8 Pa), and up to 1.5 % ahead of one that starts on the third reading ([results/offline/fan-start.txt](results/offline/fan-start.txt)).
After a stop it is within 0.5 %, after a lost sensor up to 1.4 % off for 4 s. On the server, the version of 2026-12-30 ([results/twin-server-20261230.txt](results/twin-server-20261230.txt), with the sha256 of the programs, of the files with CRLF line ends as they were loaded; the files here have LF), difference of the fan command to the plain law:

| Event | Now | Before |
|---|---|---|
| fan off for 5 s, 70 Pa | 0.0 .. +0.9 % | -11.6 .. 0.0 % |
| fan off for 5 min, 70 Pa | 0.0 .. +0.3 % | -5.1 .. +0.3 % |
| fan off for 5 s, 160 Pa | -1.1 .. +1.7 % | -4.9 .. 0.0 % |

In the other events of that run (wrong readings of the three loops, set value step, lost sensors) both versions are within 1.1 % of each other. *The price:* after a wrong pressure reading of 0 Pa for 10 s the fan is up to 1.1 % too slow, before it was 0.7 %.

*The three loops on the server*, the repair of 2026-12-27 beside the program before it and the plain law on three copies of the plant models (run of 2026-12-28, [results/twin-server.txt](results/twin-server.txt), without a fingerprint of the programs;
the version of 2026-12-30 is in `twin-server-20261230.txt`, the present program in `twin-server-20270101.txt`: after wrong readings of 1 to 10 s hot water valve and fan are within 0.1 % of the version before; the supply is not comparable there, because that one still carried its filter start).
Difference to the plain law, lowest .. highest, from 3 s after the wrong reading:

| Event | Now, output | plant | Before, output | plant |
|---|---|---|---|---|
| settled, 40 min, all three loops | 0.0 % | 0.0 | 0.0 % | 0.0 |
| supply 70 °C for 1 s | 0.0 % | 0.0 K | -2.5 .. +15.0 % | -0.3 .. +4.5 K |
| supply 0 °C for 2 s | -0.1 .. 0.0 % | 0.0 K | -19.2 .. +3.0 % | -5.8 .. +0.4 K |
| hot water 90 °C for 1 s | 0.0 .. +0.1 % | 0.0 K | -0.8 .. +4.1 % | 0.0 .. +4.6 K |
| hot water 0 °C for 2 s | -0.1 .. 0.0 % | 0.0 K | -10.5 .. +1.8 % | -11.0 .. 0.0 K |
| fan pressure 400 Pa for 2 s | 0.0 .. +1.0 % | -1.5 .. 0.0 Pa | 0.0 .. +4.9 % | 0.0 .. +10.9 Pa |
| set value +5 K for 30 min | -0.1 .. +0.2 % | +-0.1 K | -0.2 .. +0.4 % | +-0.1 K |

The trace has one row in 10 s, so a peak between two rows is not in the table, and 82 gaps of 70 to 113 s. With a lost sensor both programs go to their fault position and the
plain law does not; there they differ from it by the same amount. Hand operation, stop and restart ran offline only.

## What is built

| Program | Where (below `/Server 1/Block`) | Blocks | What |
|---|---|---|---|
| `Site.aut` | `Site` | 56 | simulated clock with a time warp (`Clock/Warp`), set by test or following the server clock (`Real_Clock`); hour, weekday, day / month counters, `Sim_S`; outdoor test conditions, sun, outdoor absolute humidity |
| `Sub.aut` | `Substation/Sub` | 350 | radiator circuit TV1 (curve + shift, supply PI, high limit latched, sensor fault, manual, summer shut-off on a full 24 h mean, Monday exercise, primary return watch), DHW (58 degC PI, legionella alarms, weekly thermal disinfection with log), water main (flow, day / month, night minimum, building burst, optional main valve) |
| `SubSim.aut` | `Substation/SubSim` | 191 (30 apts) | substation model: valve dead time 15 s + lag 90 s, building return, DHW exchanger, six riser returns, main and DHW meters |
| `Bldg.aut` | `Bldg` | 696 (30 apts) | aggregates over the apartments and the room compensation of the curve (generated from `apartments.json`) |
| `Apt.aut` | `Apts/<id>/Apt` | 389 | THE apartment unit: sensor health, window, comfort and moisture alarms, water metering, leak watch, monthly figures. Identical in every apartment |
| `Sim.aut` | `Apts/<id>/Sim` | 121 | apartment model: heat and moisture balance, wireless sensor, water use and injectable leaks; its `Apt/*` values per apartment (written by `clone.py`) |
| `Fan.aut`, `FanSim.aut` | `Fan<A|B|C>/Fan`, `/FanSim` | 73, 12 | extract fan per stairwell: duct pressure PI on the VFD, time programme, frost reduction, belt / VFD fault; fan model |
| `Overview.tgml` | `Pages/Overview` | 369 binds | building elevation, building card, ventilation strip |
| `Popup.tgml` | `Apts/<id>/Popup` | 44 binds | the apartment pop-up, one source, copied with the apartment folder, bound relative to it |

Generators: `make_apt.py` (Apt, Sim), `make_substation.py` (Site, Sub, SubSim), `make_building.py` (Bldg),
`make_fan.py`, `make_iot.py` (MQTT harness, trend logs, real sensor path), `make_hmi.py` (pages and previews),
`make_binds.py` (every binding), `clone.py` (apartment copies), `keep_values.py` (operator values over a redeploy),
`deploy.sh` (all of it on the server), `test.py` + `benchlib.py` (tests, offline or live), `aptlib.py` (helpers
over the skill's `aut.py`), `autsim.py` (offline interpreter), `tgml_live_preview.py` (previews, copied from the
confroom example). Data: `apartments.json` (30 apartments, generic ids, risers, placeholder device EUIs).

## Control description

Time: every slow timer, filter and accumulator runs on the warped clock, `dt = cycle (1 s) x Warp` (`Site/Clock/
Warp`, bound into every program); the fast loops (supply PI, DHW PI, fan PI, valve dead time, fan belt fault
3 min) run on real time. `Warp = 1` and `Real_Clock = 1` is normal operation on the server clock: minute,
weekday, date and month are then read from the server's clock blocks EVERY cycle (local time with daylight saving
time, leap years, no drift; `WDay_Ofs` corrects the WDAY block's numbering to 1 = Monday). `Real_Clock = 0`: the
simulated clock, set by `Set_Now` 0 -> 1 and advanced by `dt`. `Day_Num` / `Month_Num` count a change of the DATE
(never a clock set to the same date or a daylight saving jump: before 2026-12-10 every resync made a false new day
and a false new month, which latched the monthly figures; test `clock`).

**Apartment (`Apt`)**
- Sensor age: seconds since the report counter (`Seq`, the LoRaWAN frame counter on a real sensor) last changed.
  `Stale` age > 45 min (`Stale_Time`), `Missing` > 6 h; out of range `!((T>=5)&(T<=40))`, RH 5..100 (a NaN fails
  both comparisons, so it counts as bad); **flat line**: not moved by 0.05 K / 0.2 %RH for 6 h while reports
  arrive (the timer stands still while the value is stale; reference taken only when the value leaves the band, so it is not refreshed while the fault is on; clears
  when the value moves). Battery low < 20 %. `T_Valid = ready & !stale & !bad`. A stale value stays on the input
  (display) but `T_Use = -99` and no statistics or control use it.
- Window: the highest of four 5-min samples (20 min) minus the present value > 1.5 K -> `Window` for 60 min from
  the moment it is seen; `T_Use = -99` meanwhile.
- Comfort (only while the substation's `Heat_On`): too cold < 20.0 for 6 h, too warm > 25.0 for 6 h; humidity
  high = 7-day mean of daily means > 60 % (only on 7 full days) or > 75 % for 24 h; moisture excess = 7-day mean of
  (indoor - outdoor absolute humidity) > 4 g/m3, AH = 6.112 e^(17.67 T/(T+243.5)) RH 2.1674 / (273.15 + T).
- Water: cumulative litres in, `Total = raw + automatic offset + operator offset`; the automatic offset adds the
  last reading when the raw count drops by more than 5 l (meter swap). Hour / day / month litres from totals held
  at each period change (period = a change of the Site's `Hour_Num` / `Day_Num` / `Month_Num`; the last seen counter
  is kept in a backup SHR so a restart is not a new period). Flow l/min = the litres of the last full 60 s bucket
  (warped); not a lag of the pulse rate, which at real time needed 3 min to show 24 of 25 l/min and pushed the
  burst detection past 6 min (found by `test.py --live-like` at warp 4; at warp 60 the lag did nothing). The burst
  delays count 60 s less for the bucket.
- Leak watch: running = flow never without a 15-min gap for 3 h; night = more than 5 l between 02:00 and 05:00 on
  3 nights in a row; burst = > 12 l/min for 30 min or > 24 l/min for 5 min (see deviations); wet sensor at once.
  `Leak_Type` 4 wet / 3 burst / 2 running / 1 night, `Leak_Lost` litres since detection, `Leak_Since`.
- Monthly: time-weighted sums from the month change: mean, min, max T and RH, hours < 20 / 20..25 / > 25 degC,
  hours > 60 %RH, availability % (time valid / time), cold / hot m3; latched as `Month/Last_*` at the change.
- Alarms (ALARM blocks, objects below `Apt/Alarms`): too cold, too warm, humidity, moisture, sensor silent (missing
  only), sensor fault (range / flat), battery low, leak wet, night flow, running, burst. `Any_Alarm` is computed
  from the conditions, not from the alarm blocks (their output is an alarm state).

**Building (`Bldg`)** over the apartments' `T_Use` (-99 = not valid):
- `N_Valid`; median by a tracker (each cycle the estimate moves 0.2 K x (above - below) / valid: no sort network
  in a 60-character expression language; it settles in a few dozen cycles, the inputs move over hours); the mean
  of the valid apartments within 2.5 K of the median is taken every 10 min as `T_Bldg`; coldest / warmest with the
  index of the apartment, `N_Below` 20.0, alarm / leak counts, water today / month, billing difference to the main
  meter. An aggregate with no valid apartment shows -99 ("no value"), never 0.
- Shift: `target = 3 K/K x (21.5 - T_Bldg)` while `N_Valid >= 60 %` (else 0 and alarm `Few_Valid`); first-order
  filter tau 2 h; limits -6..+6 K; rate limit 1 K/h; **guard**: while 3 or more valid apartments are below 20.0 the
  rate-limited shift may not step down (hold or rise).
- Solar: south mean - north mean > 1.0 K between 10:00 and 17:00 with the north mean >= 21.0, held 30 min ->
  `-3 K x clip(dS - 1, 0..1)`, rate limited 1 K/h (released at 1 K/h), also held by the guard. One line only (the
  data file declares no separately balanced lines, `"lines": []`).
- Night setback (off by default): 23..05 -4 K, blocked below -15 degC outdoor and by the guard; morning boost
  `min(8, 0.3 (15 - Tout))` 05..07.
- `Shift = comp + solar + night` -> `Sub/Inputs/Shift`.

**Substation (`Sub`)**
- `OT_F` = outdoor through a lag tau 2 h (running mean for the first 2 h); `OT_24h` = mean of 24 hourly means (shift register, backup); summer when
  the full 24 h mean > 17, back < 15.
- `TS_SP = CURVE(OT_F) + Shift + Shift_Man`, limits 20..70. Curve -26/64, -20/59, -10/50, 0/41, +10/30, +20/20.
- Supply PIDA (Kp 2 %/K, Ti 60 s). The measurement is the last good TS (held while TS is out of 0..120); after 5 s
  bad the valve goes to `TV1_FaultPos` (30 %). The PI's TSg is the last cycle's **final** command `TV1_Cmd`, and its
  mode is 1 only while it controls (heat on, no high limit, no sensor fault, no manual), else 0 = follow TSg: so
  manual, high limit, exercise and fault positions hand back without a jump (test `curve`, step after reset 0.2 %).
- `TV1_Req = manual >= 0 ? manual : (heat ? (TS bad ? fault pos : PI) : (exercise ? stroke : 0))`, then the **high
  limit acts last**, on the value that leaves the program: `TV1_Cmd = HL ? 0 : clamp(TV1_Req)`. HL = TS > 75 latched
  until `HL_Reset`; `HL_Acting` shows when it overrides a request.
- Exercise while summer: Monday 10:00, pump 5 min, valve 100 % the first half, then 0.
- Primary return > 45 for 1 h in the heating season: alarm.
- DHW: PI on TDHW to 58 (65 while disinfecting), sensor fault -> DHW valve shut, same tracking. Legionella: lowest
  riser return < 55 for 1 h; < 50 for 30 min (priority 1). Disinfection (Sunday 03:00 by default, or `Dis_Start`):
  65 degC until every return > 60 for 10 min (pass) or 2 h (fail); log `Dis_Last_Start / End / Low / Result`,
  `Dis_Count`, `Dis_State` (1 heating up, 2 holding, 3 last passed, 4 last failed) and a scald warning on the page.
- Water: flow l/h, day / month litres, lowest 15-min flow between 02:00 and 05:00 (`Night_Min`), alarm when > 30 l/h
  on 3 nights in a row; building burst > 2.0 l/s for 10 min; main valve shuts only if `Main_Valve_En`, latched until
  `Main_Valve_Reset`; never from an apartment alarm.

**Extract fan (`Fan`)**: set value by the time programme (low 23..06 70 Pa, boost 16:30..19:00 160 Pa, normal 120)
or `Mode_Ovr` (only 1..4 accepted, else auto); frost x0.8 below -15 / x0.6 below -25, off 2 K higher; PI on the
last good pressure, fault speed 60 % after 5 s of a bad reading, tracking the final speed; belt fault = running and
< 30 Pa for 3 min (real time), or VFD fault, latched until reset.

## Plant model (equations)

Per apartment (`Sim`), warped time, per m2 floor area A:
`C dT/dt = UA_rad (Ts - T) - (UA_env + UA_win) (T - Tout) + Q_sun + Q_int`, C = 0.2 MJ/K/m2,
UA_env = 0.67 W/K/m2 x 1.3 (top / end), **UA_rad = 0.73 W/K/m2 x balance (0.8..1.2) x 1.3 (top / end)** (radiators
sized to the losses, see deviations), x 0.3 when turned down, UA_win = 100 W/K with a window open,
Q_int = 3 W/m2 + occupant offset (W), Q_sun = (10 south / 2 north) W/m2 x Sun, Sun = Sunny x sin((h - 9) pi / 8)
between 09 and 17.
Moisture: `dAH/dt = g / (2.5 A) - 0.5 1/h x vent x (AH - AH_out)`, g = 50 g/h per occupant + 1500 g/h while
showering, vent = sqrt(duct pressure / 120 Pa) (1 without fans).
Sensor: a report every 10 min (`Seq` + 1), noise +-0.1 K / +-0.5 %RH (a logistic-map sequence seeded per apartment),
battery 0.05 %/day; test inputs `T_Force`, `RH_Force` (with the same noise), `Drop`, `Stuck`, `Batt_Force`, `Wet`,
`Window`, `Turned_Down`, `Leak` (1 drip 3 l/h, 2 toilet 6 l/h, 3 burst 25 l/min), `Use_Lpm`, `Use_Off`, `Meter_Swap`.
Water: per occupant one 12-min shower at 10 l/min (half the household in the morning 06:30.., half in the evening
20:00..), six 6 l flushes, taps, dishwasher, laundry; hot share showers 60 %, taps 50 %; shifted per apartment by
`Use_Shift`.
Substation (`SubSim`, real time): valve 15 s dead time, `Ts -> Tr + v (85 - Tr)` lag 90 s while the pump runs,
`Tr = Tb + 0.5 (Ts - Tb)`, Tb = mean of the apartments; TDHW = 10 + 0.7 x TV2 (lag 40 s); riser return =
TDHW - loss (x2 with `Stuck_<riser>`), lag 5 min; main meter = apartments x (1 + 3 % common use), x 0.9 under
2 l/min (low-flow under-registration), 0.1 l resolution; DHW meter = sum of hot. Test values: `TS_Ofs`,
`TS_Spike` (the supply reading is -40 degC for that many REAL seconds from the moment it is set: the model makes
the spike, so its length does not depend on how fast a bench writes), `TV1_Stuck`, `TRP_Add`, `Loss_<riser>`,
`Stuck_<riser>`. Fans: p = 250 Pa x (speed/100)^2
through a 10 s lag; `Belt_Break`, `VFD_Fault`.

## Binding scheme

```
/Server 1/Block
  Site                         clock, warp, outdoor             <- tests (MQTT)
  Substation/Sub   Inputs/OT, TS, TR, TRP, TDHW, R_<riser>, Main_M, DHW_M <- SubSim, Site; Shift <- Bldg/Comp/Shift
  Substation/SubSim Inputs/TV1, TV2, P1, P2 <- Sub/TV1/TV1_Cmd ...; T_<id>, F_<id>, H_<id> <- Apts/<id>/Sim/...
  Bldg             Apts/<id>_T, _Alm, _Leak, _WD, _WM <- Apts/<id>/Apt/Bldg/T_Use, Any_Alarm, Leak, W_Day, W_Month
  Fan<x>/Fan       Inputs/P <- FanSim/Model/P; OT, Hour, Warp <- Site
  Apts/<id>/Apt    Inputs/T, RH, Seq, Batt, Cold, Hot, Leak_Wet <- ../Sim/Sensor/* | ../Sensor/*/Value (MQTT)
                   Heat_On <- Sub/TV1/Heat_On; AH_Out <- Site/Env; Hour, Hour_Num, Day_Num, Month_Num, Warp <- Site
  Apts/<id>/Sim    Inputs/TS <- SubSim/Model/TS_True; OT, Sun, AH_Out, Hour, Warp <- Site; Duct_P <- Fan<stair>/FanSim
  Apts/<id>/Popup  every bind relative to its own folder (Apt/..., Sim/..., Logs/Chart)
  Apts/<id>/Logs   T, RH (10 min), Cold, Hot (1 h), Chart
  Pages/Overview   per apartment and building / substation / fans, absolute
/Server 1/Block_IoT/Harness    MQTT: commands on apartments/cmd, trace groups Tr_*
```

Every binding goes to a public computed signal or a parameter of another program, never to an output block and
never to another program's input block (`autsim.py` refuses both kinds). `make_binds.py` writes them all (2812 for
S4, 267 for S1, pages included); `deploy.sh` writes them into one Special export with `ebox.py bind` and imports it.

Real sensors (`"bindings": {"sensor": "mqtt"}` on an apartment): `clone.py` adds the folder `Apts/<id>/Sensor` with
values `T, RH, battery, fcnt, cold, hot, leak` whose Foreign address is the apartment's device EUI; `Sensors-iot.xml`
(written by `make_iot.py` only when an apartment is set to `mqtt`; none is in `apartments.json`, so the file is not
in this folder) has ONE MQTT client per quantity for the whole block (topic `application/+/device/+/event/up`, point
id pointer `/deviceInfo/devEui`), four clients per IoT Interface. The age comes from `fcnt`, which changes with every uplink.

## Add an apartment

1. Add one entry to `apartments.json` (id, stair, floor, side, area, riser, top / end, occupants, balance,
   occupant offset, use shift, battery, `dev_eui`, bindings).
2. `./deploy.sh` (or `--stage S2`). The site is there, so deploy saves every operator value first (Special export,
   `keep_values.py save`), leaves the existing apartment folders alone (their trend logs keep their history),
   clones the new apartment from an existing one, binds and imports it, regenerates `Bldg` and `SubSim` (their
   inputs follow the list), reloads them, binds them again (a reload drops a program's own input bindings), and at
   the end writes the operator values back and reads them back (`keep_values.py restore`).
3. The overview tile appears where stair / floor / side put it (the elevation is fixed at 3 x 5 x 2; another
   layout means a change in `make_hmi.py`).

## Load order on the server (Fb-Check each first)

Regenerate for the stage first (`python3 make_substation.py --stage S1; python3 make_building.py --stage S1`:
`Bldg.aut` and `SubSim.aut` in this folder are the 30-apartment ones), or let `deploy.sh --check-only --stage S1`
do generation, upload and checks. Order: `Site.aut`, `Sub.aut`, `SubSim.aut`, `Bldg.aut`, `Apt.aut`, `Sim.aut`,
then (S4) `Fan.aut`, `FanSim.aut`. `Bldg.aut` (696 blocks, 83 kB) and `Apt.aut` (387 blocks) are the big ones.
First things to look at in the compiler's answer: `INT(...)` on an expression (only `INT(X)` on a signal was
compiled before, ahu01), `%` on reals (Site weekday), the size of `Bldg` (696 blocks, 154 RI / BI; the largest
program compiled so far had 490). Negative literals: after `?`, `:`, `<`, `(` they are in programs that compiled
(confroom, spot-price, dh-ex2, ahu01); after `>`, `>=`, `=` `aptlib.unary_safe` writes `(-50)`. Every feedback loop
goes through a DELR / DELB / DELI (offline pre-check 2026-12-10).

## Tests

`python3 test.py [--live] [--short | --full] [--live-like] [s1|s2|s4|all|<name> ...]`. Each test sets its own
start (`base()`: EVERY operator value and test input of Site/Env, Sub, SubSim, Bldg, Apt and Sim/Test to its
generator default, plus the clock and the warp), injects through the model's test values,
judges on simulated time (`Site/Clock/Sim_S`) with a lower AND an upper bound on every delay, restores all of them
and reads the restore back. Offline a fresh bench is built per test; one bench cycle is one real second on EBO, the
result files say how many each test needs.

Judging delays on a bench that is only looked at every ~15 s (live): every write waits until it reads back
(`set_confirm`, a stimulus is timed from the moment it is there); every judged delay is approached at the normal
warp and then watched at a LOWER warp, so that one observation is a fraction of its window (`T.near`, `T.fine`);
the multi-day parts (7-day humidity, 24 h means, the drip's three nights) run at warp 120..300. `--live-like` runs
the same offline but observed only every `APT_LIVE_RES` (15) cycles, to prove that this timing holds before a live
run. `--short` (default with `--live`, `--full` keeps the task's values) shortens the long hold delays through
their operator values (`SHORT_DELAYS` in `test.py`: Missing 2 h, too cold / warm 1 h, RH peak 2 h, flat line 1 h,
primary return 30 min); the windows follow the delay in force, the task's values are proven by the offline `--full`
run and are what restore() writes back and reads back.
Results: `results/offline/` (full delays), `results/offline-short/`, `results/offline-livelike-short/` (what the live
run will do), `results/live/`; one file per test, ending in `<test>: PASSED`; `results/offline/monthly_report.csv`.
`--live-sim` runs the live code against a made-up server on this computer (`benchlib.LiveSim`): it proves the test logic, not the server.
(A run also appends its verdicts to a running log in its folder, every try with its time; not included here.)

S1 offline: 11 of 11 pass in all three modes (full, short, short live-like).
**Repaired (2027-01-01):** in the version before, the records in `results/offline-short/` and `results/offline-livelike-short/` and the files `Block-iot.xml` and `iot.json` were older than the program. All are made again; no verdict changed.
Live S1 needs about 8 h of server time at the live-like pace (leaks 2 h 30, curve 1 h 35, humid 50 min,
dhw 45 min, summer 30 min, cold 30 min, stale 25 min, window 20 min, meter 15 min, retn 10 min, clock 5 min), plus
the MQTT round trips.

EBO column: runs of 2026-12-31 on the server, programs as they are here (files on the server machine compared by hash; the substation's model in its form for one apartment), short delays, trace with time stamps.
The server's own clock was not set to the real date: where a record carries its time, the same runs say 2026-02-01.

| # | Test | Pass condition (short) | Offline (autsim) | EBO (live, S1) |
|---|---|---|---|---|
| A6 | `clock` | DST on / off (last Sundays of March, October), Monday 1 March, 31 Dec -> Fri 1 Jan, leap day: hour, weekday, date right, new days / months only on a date change; sim clock set to the same date: no new day. Live: the Site clock = the server machine's local time, WDay_Ofs found | passed | passed (hour, date, weekday = the server's local time) |
| 1 | `stale` | stale seen at age 45..46 min, missing at 6 h (2 h short); consistent at every sample; while stale: value held, T_Use -99, N_Valid 0, no alarm; missing -> alarm; back within 11 min (with the version before the last check passed or failed by the chance of the first value after the silence, repaired above) | passed | **failed**: back after 30.0 min (allowed 21), the fault repaired above, not repeated since; every other check passed (stale seen at 45.1 min, missing at 2.00 h) |
| 2 | `window` | 2 K drop -> flag within 20 min, off 59..61 min later (1 min resolution), T_Use -99 | passed | passed (flag after 4.2 min, off after 60.0 min) |
| 3 | `cold` | 19.5 degC: alarm between delay - 10 min and delay + 2 min (6 h; 1 h short); too warm 25.5 the same; none with the heating off | passed | **not judged** live (a hole of 30 s, made by the reader); read afterwards from the kept trace of the same run, by the test's own code with unchanged limits: every check passes (60.0 / 60.0 min of 60; `cold-read-again.txt`) |
| 4 | `humid` | 2 h at 85 %: none; 65 % -> 7-day alarm at the 7th midnight (-30 min .. +1 h), none before; moisture excess with it (8.6 g/m3); 80 % -> peak alarm after the delay (-10 .. +12 min) | passed | **not judged** live (four holes of 30 s, made by the reader); read afterwards from the kept trace of the same run, by the test's own code with unchanged limits: every check passes (100 min at 85 %: none; 7-day alarm at 164.33 h; moisture 8.6 g/m3; peak after 2.00 h; `humid-read-again.txt`) |
| 5 | `leaks` | 48 h normal: none (Leak_Since unchanged); toilet 6 l/h 2 h 45..3 h 15; burst 4..7 min (5.0 min at warp 60, 6.1 min at warp 4), 250 l lost in 10 min; bath 15 l/min 10 min: none; wet at once; drip: night rule on the 3rd night, never "running" | passed | passed (toilet 3.00 h; burst 5.8 min, 25.0 l/min counted; bath none; wet at once; drip 3rd night) |
| - | `meter` | meter swap: total never falls and counts on; battery 15 % -> low at next report; stuck value -> flat fault delay -20 .. +20 min, clears | passed | passed (total 141 -> 153 l across the change; flat fault at 60.0 min of 60) |
| 6 | `curve` | -20 / 0 / +10 -> SP and supply 59 / 41 / 30 +-1 for 10 min; +5 K step settles in 84 s real (limit 600); 3 s spike of -40 degC: valve moves 0.01 % (<= 2), no fault; manual 60 % -> auto: no rise, closes; HL trips, beats manual 60 %, latched, bumpless reset | passed | passed (59.0 / 41.0 / 30.0; step settles in 80 s; spike 0.35 %; bumpless; HL latched) |
| A2 | `retn` | primary return 50 degC: alarm after the delay +-2 min (1 h; 30 min short); heating off: none | passed | passed (30.0 min of 30) |
| 7 | `summer` | mean 16: stays on; 20 -> summer, pump off, valve 0; Monday 10:00 exercise 5 min, valve 100 then 0; none Tuesday; 16 holds; 10 -> back | passed | passed (exercise 10:00 for 5 min, pump on, valve 100 then 0; none Tuesday; hysteresis); the run before it **failed** by an 80 s hole in the trace at the closing half of the exercise, by the times the server's scheduled backup (`summer-miss-1.txt`) |
| 8 | `dhw` | riser 52 degC: alarm 60..90 min; 48: high 30..45 min; disinfection passes, log row; stuck riser fails at 2 h (-2 .. +3 min) | passed | passed (60.0 / 36.7 min; disinfection 17.8 min with log row; stuck riser fails at 2.00 h) |
| 9 | `bldg_mean` | one window, one stale: 28 of 30, T_Bldg within 0.2 K of the others' mean | passed | offline only (needs S2..S4) |
| A1 | `agg_fault` | -40 degC sensor: 29 of 30, coldest / warmest / mean of the others; all silent: -99, no compensation, alarm | passed | offline only (needs S2..S4) |
| 10 | `shift_rate` | all 23.5: fastest fall <= 1 K/h over any 30 min, stops at -6.000 | passed | offline only (needs S2..S4) |
| 11 | `guard` | 3 at 19.5, others 22: guard on, target < 0, shift never below its start; 2 cold: falls | passed | offline only (needs S2..S4) |
| 12 | `solar` | 7 sunny days: south - north up to 1.2 K, solar term -0.6 K, north >= 21 while it acts | passed | offline only (needs S2..S4) |
| 13 | `bldg_leaks` | 7 days x 30: no leak alarm; toilet, burst, wet in random apartments within limits; drip: 3rd night, building night minimum 0 -> 2.6 l/h | passed | offline only (needs S2..S4) |
| 14 | `billing` | January: main vs apartments 2.9 % (0..5 %) | passed | offline only (needs S2..S4) |
| 15 | `vent` | -20 96 Pa, -27 72, -24 72, -22 96, -14 96, -12 120; boost at 16:30 160 Pa; night 70; belt fault 170..200 s real | passed (194 s) | offline only (needs S2..S4) |
| 16 | `disinf` | starts Sunday 03:00 (not before), log row start = that time, pass; Saturday: none | passed | offline only (needs S2..S4) |
| 17 | `monthly` | February: 671.9 h, bands = hours x availability in all 30 rows, 2-day drop-out -> 92.9 % | passed | offline only (needs S2..S4) |

Not tested live: the stages S2..S4 (30 apartments, fans), the MQTT sensor path. Not tested at all: night setback and morning boost, building burst and main valve, DST on the server itself (offline
on autsim's clock blocks only; live compares the clock once),
operator force of a final output, restart / backup behaviour, the redeploy that keeps values (`keep_values.py` was
only run on a hand-made export).

## Offline model check (autsim.py)

`autsim.py` parses the generated `.aut` text (block lines, wires with their pin numbers, constants) and runs the
programs once per 1 s cycle, bound by the same list `make_binds.py` writes for the server, a binding giving the
source's value of the cycle before. Semantics assumed (each to confirm on EBO): blocks in data-flow order, a delay
(DELR / DELB / DELI) gives last cycle's input, C precedence in expressions, X/0 = X (measured on a server, 7.1.1), PIDA velocity
form `u = TSg + G (de + e dt / Ti)` clamped, mode 0 follows TSg, 2 / 3 forced to UMax / UMin; ALARM blocks pass
their input. It cannot show compiler rules, the real PIDA, the editor's execution order, binding latency or
32-bit rounding. It found two real faults while this example was built: the 1 s dead-time chain plus a PI that read
a two-cycle-old tracking value oscillated (an ordering fault in the first `autsim.py`: delays ran after their
readers; fixed), and the task's numbers (riser losses, top / end radiators) gave a plant in permanent alarm.

**The hold block (`SHR`) in the offline scripts.** A server shows a new sample one cycle later. This folder's `autsim.py` always did that; `../heatpump/autsim.py`, which the loop scripts here and in `confroom`, `ahu01` and `dh-ex2` use, and `../firematrix/autsim.py` do it since 2027-01-01. `EBO_SHR_DELAY=0` in front of a command gives the old way
in every script that runs on one of these two, which is every script in the table below and `test.py` of `firematrix`; the output then says so in its first line. It does nothing for this folder's `test.py`, which runs on the `autsim.py` here. The records were made again with the delay, each with one command. `OLD` is the `examples` folder of the version of 2026-12-30, for instance from this repository's history: `mkdir old && git archive b3db446 examples | tar x -C old` (only `make_twin.py` also needs the block catalogue, see `reference/README.md`):

| Record | Folder, command |
|---|---|
| `results/offline/fan-start.txt`, `fan-start-published-20270101.txt` | here: `python3 fan_start.py`, `python3 fan_start.py OLD/apartments` |
| `results/offline/loop-check.txt`, `loop-check-published-20270101.txt`, `wrong-supply.txt` | here: `python3 loop_check.py`, `python3 loop_check.py OLD/apartments`, `python3 wrong_supply.py` |
| `results/offline/outdoor-start.txt`, `silence.txt` | here: `python3 outdoor_start.py OLD`, `python3 silence.py OLD/apartments/Apt.aut` |
| `results/sensor-back-offline.txt` | `twin`: `python3 make_twin.py OLD/apartments /tmp/twin`, `python3 sensor_back_offline.py /tmp/twin` |
| `loop-starts.txt`, `ti-zero.txt` | `../confroom`: `python3 loop_starts.py OLD`, `python3 ti_zero.py OLD` |
| `wrong-start.txt`, `wrong-start-published-20270101.txt` | `../confroom`: `python3 wrong_start.py`, `python3 wrong_start.py OLD` |
| `stage-loops.txt`, `one-sample.txt`, `swing-offline.txt` | `../ahu01`: `python3 stage_loops.py OLD/ahu01/AHU01.aut`, `python3 one_sample.py OLD/ahu01/AHU01.aut`, `python3 swing_check.py OLD/ahu01/AHU01.aut` |
| `stair-events.txt`, `D1-no-wait.txt` | `../firematrix`: `python3 stair_events.py OLD/firematrix/Stair.aut`, `python3 test.py D1 --no-wait` |

`fan-start-before.txt`, `high-limit.txt`, `protect-offline.txt` of `ahu01` and the second table of `wrong-state.txt` of `dh-ex2` compare with the version before 2026-12-30, which is not shipped; `wrong_state.py` without an argument gives the first table.

## HMI

Previews (rendered by `tgml_live_preview.py` with values of the offline model after two simulated days with a
window in A21, a stale sensor in B32, a burst in C41, a low battery in A52 and a -40 degC fault in B11, 2026-12-09
after the last change of `make_hmi.py`): `Overview_preview.png` (style 1, filled tiles, the default),
`Overview_preview_style2.png` (style 2, white tiles with a coloured band) for the style choice,
`Popup_preview_A21.png` and `Popup_preview_C41.png` (two apartments, their own values). Not screenshots of EBO.

Heating, water and DHW pages: `Heating.tgml` (the curve as a line
with the shifted curve and the present point, the shift and its parts, guard, the substation schematic with the
plate exchanger, TV1 as a bow-tie, P1, flow marks only while the pump / valve runs, high limit, summer, exercise,
alarms), `Water.tgml` (main meter, billing difference, night minimum, building burst and main valve, the leak list
of the apartments of the stage), `DHW.tgml` (six risers with their returns coloured against 55 / 50 degC, P2,
legionella alarms, disinfection state and scald warning, the last log row). A button row on all four pages moves
between them. Previews `Heating_preview.png`, `Water_preview.png`, `DHW_preview.png`: after the two days a
disinfection run to its end, then the faults above, the building burst limit lowered to 0.4 l/s with the main valve
enabled (preview only, so the morning peak trips it), and a second disinfection started 15 min before.
Trends: TGML has no trend element; the pages have buttons that open trend charts in `<site>/Logs` (`SiteLogs.xml`
from `make_iot.py`: main flow 5 min, night minimum by change of value, outdoor / supply / set value, DHW supply /
lowest return, and the charts `WaterChart`, `NightChart`, `HeatChart`, `DhwChart`).

### Live pages (EBO 7.1, stage S1)

Taken 2026-12-13 on the server in normal operation (Warp 1, server clock) right after the live S1 tests, so the
pages show what those tests left: A11's night-flow leak from the drip test (it clears after the next clean night,
05:00), the last disinfection run FAILED (the stuck-riser test) and its log row. Only A11 is built at S1; the other
tiles say "not built", and the fans (S4) show no values.

![Overview](img/overview.png)

![Apartment pop-up, A11](img/popup-A11.png)

![Heating](img/heating.png)

![Water](img/water.png)

![Domestic hot water](img/dhw.png)

## Deviations (what EBO, or this build, does differently from the task)

- **No time warp in EBO**: the programs carry their own clock (`Site`) with `Warp`; slow parts run on `cycle x
  Warp`, fast loops on real time. Delays in tests are measured on the simulated clock.
- **Monthly CSV file**: a Function Block program cannot write files. The figures are latched in `Month/Last_*`
  (and can be trend-logged); `test.py monthly` writes `monthly_report.csv` from them (offline now; `--live` reads the
  same signals from the trace). A file at month end on the server itself would need a Script program or the
  Reports server, neither tried.
- **Shared pop-up**: one generated `Popup.tgml`, loaded once into the template and copied with every apartment
  folder; the copies share the graphic type and bind relative to their own folder, so a write lands in its own
  apartment. Not one object with a runtime target.
- **Trend in the pop-up**: no trend element is known in TGML; a button opens the apartment's trend chart
  (`Logs/Chart`). The "day bar chart" is today and yesterday as bars; longer history in the hourly water logs.
- **Acknowledge from the pop-up**: not built (no proven TGML call); the lamps show the alarm state (alarm,
  acknowledged, gone not acknowledged) and acknowledging is done in the alarm view.
- **Role for apartment views**: not configured (EBO folder permissions for a user group, no script for it yet).
- **Median**: a tracker, not a sort (see Building).
- **Numbers changed** (each stated in `apartments.json` or here): riser losses 2.0..2.6 K, not 2..4 (a 4 K riser at
  58 degC supply returns 54, in permanent legionella alarm); radiators sized x1.3 for top / end apartments like
  their losses (with the task's literal UA_rad the block spread 18.7..25.7 degC and the guard was always on);
  burst limit 24 l/min (the task's "> 25" would never see its own 25 l/min test leak); the building main meter is
  a 0.1 l bus value (1 l pulses cannot show a 3 l/h drip in 15-min buckets).
- **Repaired (2027-01-01), offline: each PI loop started from ONE reading.** After manual it was the last reading in hand; after a sensor fault, on a server, the last one BEFORE the fault, because the hold block (`SHR`) shows a new sample one cycle later. One reading wrong there (the version before, offline, [../confroom/results/wrong-start-published-20270101.txt](../confroom/results/wrong-start-published-20270101.txt)):
  supply valve 20 % off for 10 K, up to 260 s, supply up to 5.1 K off; after a loss of 10 min hot water 37 s, 2.2 K; fan, for 50 Pa, 84 s, 17 Pa.
  Now a sensor fault ends with the third good reading in a row, the loop waits for that with its output where it stands, and starts from the middle one of these three: one wrong reading moves nothing (0.0 % after a sensor loss; `loop_starts.py` and `wrong_start.py` in the example `confroom`).
  *The price:* it begins later and without a step. Offline, beside a plain law that starts at once, the hot water, which cools fast while its valve is shut, is up to 2.0 K colder on the way back after a loss of 60 s or 30 min (`loop-starts.txt`, second table); supply 0.1 K, fan 1.3 Pa.
  **On the server the price is higher** (7.1.1, 2027-01-01, sensors lost for 10 min, both programs side by side, [results/twin-server-20270101.txt](results/twin-server-20270101.txt)): the hot water is within 2 K of its old value 104 s after the sensor is back, with the version before after 64 s, and up to 18 K colder than there on the way;
  the supply 114 s against 64 s, up to 2.4 K colder; the fan within 5 Pa after 84 s against 54 s, up to 10.9 Pa lower (14 s after the sensor is back). The version before opened its valves at once by a step of gain x error (hot water from 0 to 100 %): by the size of the steps it started from the temperature held from before the fault. That step goes the right way and is quick, but it rests
  on the held temperature: if that one was wrong, the start is wrong by gain x its error. The new program starts on the temperature there is, without a step. Offline the same, output within 1.0 % of the server ([results/sensor-back-offline.txt](results/sensor-back-offline.txt), version before; `twin/make_twin.py`, then `twin/sensor_back_offline.py`); without the delay of the hold block the interpreter did not show it.
  Two wrong readings out of the first three still count as real, and that moves as much as ONE did in the version before, hot water more (offline, 10 K or 50 Pa wrong, [../confroom/results/wrong-start.txt](../confroom/results/wrong-start.txt)): supply valve 20.0 % off, up to 256 s, 5.1 K; hot water valve 30.0 %, 42 s, 5.0 K; fan 10.0 %, up to 82 s, 16.8 Pa.
  Where the two come right after a sensor loss this is worse than the version before, which started from the reading before the loss and was off by 0.7 %, 3.6 % and 0.6 % there; it had the same 20.0 % on the supply valve when the wrong ones were the last in hand.
  **Still a known property:** a wild last reading before the sensor leaves its range is held for 5 s, until the fault position takes over (`wrong_start.py`, as in the version before): 10 K wrong, supply valve 21 %, hot water
  valve 34 % off, 50 Pa wrong, fan 12 % off, for 4 s; when the sensor is back after 3 s, more than 1 % off for up to 18 s, 36 s and 5 s.
  The wrong FIRST reading itself has not run on a server. The tables above are those of the versions before; the run of the present program is `results/twin-server-20270101.txt`.
- **Window test** uses the sensor force (a 2 K step); the heavy room model cools only ~0.9 K/h with a window open.
- **Monthly report page, per-riser valves, exhaust air heat pump**: not built.
- **Trends on the water page** (24 h flow, 30 nights of night minimum): no trend element in TGML; buttons open
  trend charts (`Logs/WaterChart`, `Logs/NightChart`), as the pop-up does. Operator writes that need a pulse
  (`Main_Valve_Reset`, `Dis_Start`) have no button: a button can write 1 but cannot drop it back to 0.
- **Pages on a site that is already there**: `deploy.sh` loads the pages and `SiteLogs.xml` only when it builds
  a new site; on a later deploy they are not reloaded.
- **32-bit reals**: assumed; meter totals in whole litres (0.1 l main) grow to 10^7 l over years, where a 32-bit
  real has a 1 l step. To check on the server.
- An operator could force a final signal (`TV1_Cmd`) in WorkStation past the high limit, if a public expression can
  be forced at all (inferred, not proven). Valves are meant to be driven only
  through `TV1_Man`; proving what a force does needs the server.

## S1 deploy checklist (live)

Work folder on the EBO machine: `C:\agentwork\ebo\apt`; env `EBO_SERVER_PATH` for another server; one caller of
the driver at a time. All commands from this folder (`examples/apartments`). `APT_LIVE_RES` (default 15) = real seconds between two
observations of the live bench; raise it if step 4 shows a slower trace.

0. Offline green first: `python3 test.py s1` and `python3 test.py s1 --short --live-like` -> 11 of 11 PASSED each
   (the last line of each `results/offline*/<test>.txt`). WorkStation logged on (`deploy.sh` calls `ebo.sh logon`).
1. `./deploy.sh --stage S1 --check-only` - generates for S1 (Bldg and SubSim for A11 only, harness with a 10 s
   apartment trace), uploads, Fb-Check of Site, Sub, SubSim, Bldg, Apt, Sim in that order. Look at each program's
   compiler line. First suspects: `INT(expr)` (Site `Hour_Num`, Sub night bucket, Sim showers), `%` on a real
   (Site `WDay`), `s?-40:` (SubSim spike), `!=` on reals (Site `Day_Num`, `Month_Num`), the size of Apt (392
   blocks). A failure: fix the generator, regenerate, run 0 and 1 again. Stops at the first failure.
2. `./deploy.sh --stage S1` - folder `Block`, the programs, apartment A11 (Apt, Sim, Popup, logs) cloned and bound,
   the harness. Look: the last line `deploy: done. ... stage S1, apartments: A11`; no `deploy: stopped at this step`.
3. Bindings and trace: `python3 -c "from benchlib import Live; b=Live(); print({k: b.get(k) for k in
   ['Site/Clock/Sim_S', 'Apts/A11/Apt/Inputs/T', 'Apts/A11/Apt/Sensor/Age', 'Substation/Sub/TV1/TS_Good',
   'Substation/SubSim/Model/TS', 'Bldg/Agg/N_Valid']})"` twice, a minute apart. Look: Sim_S grows by about 60
   (Warp 1), T about 21 (not 0: the Apt input is bound), Age below 600 s, TS_Good = SubSim TS, N_Valid 1.
   A value missing from the trace: `make_iot.py` TRACE lists / the harness import.
4. Harness writes: `python3 -c "from benchlib import Live; b=Live(); print(b.set_confirm({'Site/Clock/Warp': 60}))"`
   -> `{}`; time how long it took and how often Sim_S changes in `trace.txt` in the work folder (that is `APT_LIVE_RES`).
5. `python3 test.py --live clock` (5 min). Look: hour and date PASS. Weekday FAIL: the log says which `WDay_Ofs`
   to write (`b.set_confirm({'Site/Clock/WDay_Ofs': n})`), then `clock` again. WDay_Ofs is not reset by the tests.
6. The tests, in blocks that fit the session (each block can run alone; every test sets its own start):
   `python3 test.py --live stale window cold meter retn` (1 h 40), `python3 test.py --live humid dhw summer`
   (2 h 10), `python3 test.py --live curve` (1 h 35), `python3 test.py --live leaks` (2 h 30); or all at once
   `python3 test.py --live s1` (about 8 h). Look after each: `results/live/<test>.txt` - every line PASS, the last
   check `restore read back (116 ...)`; a FAIL names the value and its window. Compare with
   `results/offline-livelike-short/<test>.txt` (same steps, same windows).
7. After the last block the printed summary ends with `normal operation (Warp 1, Real_Clock 1): read back` (a run that
   stopped early: `b.set_confirm({'Site/Clock/Warp': 1, 'Site/Clock/Real_Clock': 1})` by hand).
