# Fire mode cause-and-effect matrix with smoke damper supervision (EBO)

The task and a prompt to reproduce this with the skill: [PROMPT.md](PROMPT.md).

**This is a demonstration of the building automation side of fire mode, not a certified life-safety system.** The
fire alarm panel, detection and the firefighter's controls stay independent of the BMS; a real project follows the
local fire code and the fire consultant's matrix. Every action, delay and fail-safe choice here is a demonstration
choice. Do not use it as is in a building: real fire functions belong to the fire alarm system, certified equipment
and the local codes.

Status: **deployed on an EBO 7.1 Enterprise Server and tested live** (section "Live on the server"): 68 programs,
2274 references, 161 alarm objects, 20 graphics and 831 operator values, read back exactly after every deploy; the
program files on the server machine checked by SHA-256 against the generated ones before the live tests.
Built first offline on `autsim.py` (an interpreter of the generated `.aut` files, NOT EBO), 21 of 21 tests. The
server showed two arithmetic differences the interpreter did not have (section "What the server changed"); both
are fixed in the generators. The stretch's make-up air is not built.

## What is built

The building: 4 floors x 2 fire zones (`Z1A` .. `Z4B`), AHU01 on the A zones, AHU02 on the B zones, per zone a
supply damper `S<f><side>` and an extract damper `X<f><side>` (16 dampers), extract fans `EFA` / `EFB`, stair
pressurisation fans `PFA` / `PFB`, door magnets `D1` .. `D4`, lifts `L1`, `L2`, access release `ACR`: 29 effects.

| File | What |
|---|---|
| `matrix.csv` | the cause-and-effect matrix: 8 rows (zones) x 29 columns (effects), cells `C O S R X L -`, `R+5` = 5 s after the cause |
| `effects.json` | per effect: type, letters -> command, de-energised safe action, normal command, merge rule, feedback times, prerequisites, `drill_live`, restart step; site values (limits, test, drill, plant numbers), restart steps |
| `zones.json` | per zone: floor, side, AHU, supply and extract damper, extract fan, stair; the order is the engine's zone slot order |
| `dampers.json` | per damper: index (test order), zone, supply / extract, riser, AHU, commissioning travel times, model travel times, own I/O bindings (`sim` or a point path) |
| `firelib.py` | helpers over the skill's `aut.py`: checked expressions (60 characters, 8 inputs, letter order, no unary minus), timers on the program's own cycle that count on to a cap, latches, OR / sum / max trees, a multiplexer |
| `make_damper.py` -> `Damper.aut` (85 blocks), `DamperSim.aut` (16), `DStim.aut` (7) | the DAMPER type, its plant model, the stage-1 stand-in for the engine |
| `make_engine.py` -> `Cause.aut` (267), `Effect.aut` (163), `DTest.aut` (89) | the generic engine (rows, columns), its HMI views (`Cells/D<k>`, `Zones/V<k>`) and the damper test sequencer |
| `make_plant.py` -> `Plant.aut` (158) | AHUs, fans, doors, lifts, access, duct pressure, the fire panel's test inputs |
| `stairs.json`, `make_stair.py` -> `Stair.aut` (31), `StairSim.aut` (11) | stretch: stair pressurisation PI per stair and its model |
| `make_binds.py` -> `instances.json`, `binds.json` | 68 program instances with their operator values (the matrix lands here), 633 bindings |
| `make_hmi.py` -> `Matrix.tgml`, `Overview.tgml`, `Popup.tgml`, `Tests.tgml`, `Firefighter.tgml`, `hmi_binds.json`, `*_preview*.png` | the operator pages (section "HMI"); 1046 graphic bindings |
| `clone.py` | copies the template effect / damper / stair folders of a Special export with the values of `instances.json`; `--check` compares a read-back |
| `deploy.sh`, `set_trace.sh` | the deploy (12 resumable steps), the MQTT trace chosen per test |
| `trace_sets.json` | per test the points it reads and writes (`test.py all --record-trace`), for the trace groups |
| `tgml_live_preview.py` | page previews with values (copied from `../confroom`, dashed strokes added) |
| `make_iot.py` -> `Fire-iot.xml`, `Fire-logs.xml`, `iot.json` | MQTT test harness (commands in, a small trace per test: `TRACE=`) and the event log (205 change-of-value trend logs); imported by `deploy.sh` steps 10 and 11 |
| `autsim.py` | offline interpreter, copied from `../apartments` and extended: several cycle times on one 0.1 s tick, simulated clock |
| `stair_one_cycle.py` | offline check: the stair fan second by second after one wrong cycle (known fault below) |
| `benchlib.py`, `test.py` | the benches (offline on `autsim.py`, live over the MQTT harness) and the scripted tests D1..D7, T1..T11, T7S, ST1, ST2; results in `results/offline/` and `results/live/` |

Largest program: `Cause` with 267 blocks (programs of up to about 490 blocks run on a production EBO site: skill
findings, "What production programs showed").

## How it is built on EBO

Tree below `/Server 1/Fire`:

```
Cause                         program, 1 s: rows (zones), latch, reset, line faults, first zone, firefighter, drill, restart
Plant                         program, 1 s: the plant model and the fire panel test inputs
DTest                         program, designed for 100 ms (on this server: the default task): periodic / operator damper test sequencer
Effects/<effect>/Effect       29 copies of ONE program: the columns of the matrix
Dampers/<damper>/Damper, Sim  16 copies of the DAMPER type and of its model, designed for 100 ms (on this server: the default task)
Dampers/<damper>/Popup        16 copies of ONE damper pop-up graphic, each bound to its own folder
Stairs/<stair>/Stair, Sim     stretch: 2 copies of the stair pressurisation program and of its model
Matrix, Overview, Tests,      the operator pages (graphics)
  Firefighter
Log/...                       change-of-value trend logs: the sequence of events
```

- **One type, copies from data.** `Effect.aut` and `Damper.aut` are each one program; the copies differ only in
  operator values (`instances.json`), the same way `../confroom` copies its room folder. Adding a damper = one entry
  in `dampers.json` and in `effects.json` (and its column in `matrix.csv`), then a regenerate and a deploy.
- **The matrix is data in the copies.** A Function Block program cannot read a file at run time, so the nearest
  thing: each Effect copy holds its column in operator values `Matrix/Cell_<k>` (code + 10 x delay; code 1 = to the
  de-energised safe side, 2 = energise, 0 = `-`) and `Matrix/FF_<k>` (firefighter cells). Editing a cell in
  `matrix.csv` and regenerating changes `instances.json` only; no `.aut` changes (test T9 checks the sha256 of every
  `.aut`). On a running server a cell can even be changed in WorkStation as a value.
- **Zone state in one number.** `Cause/Zones/S<k>` = kind x 100000 + seconds since the cause (kind 1 alarm or
  drill, 2 line fault, 0 not active): one binding per zone per Effect copy.
- **Alarms** are ALARM blocks in the programs (the server makes the alarm objects): per zone fire and line fault,
  panel common fault, bus heartbeat, restart failed (Cause); effect failed, extract path not proven (each Effect);
  travel fault, mismatch, limit switch fault, power loss, test failed (maintenance, priority 3) (each Damper).
  overpressure, pressure low (each Stair). 161 alarm objects in all (157 without the stretch).

## Engine rules (as built)

- **Rows** (`Cause`): line input 0 normal, 1 alarm, 2 open circuit, 3 short circuit. Alarm -> row kind 1; open or
  short circuit (or bus heartbeat lost 10 s, `Set/Bus` = 1) -> kind 2, line fault alarm. A row latches until the
  panel reset is accepted; a reset is accepted only when every latched zone's input is normal, else it is refused
  (`Panel/Reset_Refused` for 10 s) and nothing clears. Common fault: alarm only. Silenced: passed on, logged only.
- **Cells** (`Effect`): a row's cell acts once its delay has passed since the cause (`C<k>` 1 / 2 due, 4 / 5
  waiting). A line fault row runs only the cells equal to the effect's safe (de-energised) action.
- **Merge** per effect: `safe` = the safe action wins over the energising one among due cells (AHUs, supply
  dampers, stair fans, doors, lifts, access); `first` = the row of the zone whose cause is oldest wins (extract
  dampers, extract fans); ties go to the lower zone slot.
- **Sources**: firefighter > matrix > live drill > normal. In a DAMPER the arbiter adds the damper test below the
  drill: override 4 > matrix 3 > live drill 2 > test 1 > normal BMS 0 (`Arb/Source`).
- **Prerequisites**: a supply damper closes once its AHU's run feedback is off, at the latest 20 s after it was
  asked to close (rundown). An extract fan starts only when every extract damper its row (or override) commands
  open on its riser is proven open (`Out/Path` 2); after 60 s without that, alarm "extract path not proven" (the
  fan starts when the path is proven later; the alarm stays for the record).
- **Feedback**: commanded and not confirmed within the effect's time (damper: its limit, min(1.5 x commissioning,
  60 s); fan / AHU start 15 s, stop 20 s; door 10 s; lift 120 s; access 5 s) -> `Out/Failed`, alarm, cell state 4;
  the rest of the row carries on.
- **Restart**: when the last row clears (or a live drill ends), every effect holds its command (`Out/Held`) until
  the operator writes `Restart/Restart`; then step 2 fans stop, 3 all dampers open and proven, 4 AHU01, 5 AHU02 (at
  least 60 s after step 4), 6 lifts, access, door magnets normal; each step waits until its effects confirm normal;
  a step not confirmed in 120 s -> alarm "restart failed", the sequence stops there.
- **Firefighter** (`FF/Enable`, per zone `FF/AHU_Off_<k>`, `FF/Extract_On_<k>`): AHU off stops the zone's AHU and
  closes its supply damper; extract on opens its extract damper, closes the others on the riser, runs the fan (same
  path prerequisite). Two conflicting buttons: the safe action wins. Enable off = back to the matrix.
- **Drill** (`Drill/Zone`, `Drill/Mode` 1 simulated / 2 live, `Drill/Start`, `Drill/Stop`, 15 min max): the zone's
  row runs in the engine; simulated: every Effect shows the row (`Out/Shown`, `Out/Drill_Shown`), no output moves;
  live: only effects with `drill_live` act, then the normal restart. Any real row cancels a drill at once.
- **Damper test** (`DTest`): weekly (`Set/Period` 1) or monthly (2, first week) at `Set/Hour` on `Set/WDay`, or
  `Start_All` / `Start_Zone` (+ `Zone`) / `Start_One` (+ `One`); skipped and counted (`Seq/Skipped_N`) while any
  row, line fault, panel fault, drill, firefighter enable or restart is active. One damper at a time: close, time
  it, hold 10 s, open, time it, 30 s pause; AHUs at 40 %; above 450 Pa duct pressure the step aborts (reopened,
  ABORTED); PASS when both times <= 1.3 x commissioning and <= 60 s, else FAIL and the maintenance alarm. A real
  alarm aborts the damper under test at once and stops the sequence 2 s later.

- **Operator commands** (`Restart/Restart`, `Set/Fault_Reset`, DTest `Set/Start_All` / `Start_Zone` /
  `Start_One` / `Stop`, drill `Start` / `Stop`) act on any CHANGE of the value: one write per command (0 -> 1 or
  1 -> 0). A program cannot reset its own parameter, and a 1-then-0 pulse from a graphic is not a proven form, so
  the page's button flips the value once per click (`test.py` `command()`). The fire panel's `Reset` stays a
  contact (1, then 0): the panel gives a pulse.

## Stretch: stair pressurisation (as built)

Per stair (`stairs.json`; copies `Stairs/<id>/Stair`, `/Sim`): while its stair fan is commanded (`Effects/PFx/Effect
Out/Cmd`), a PI (PIDA, gain 0.5 %/Pa, Ti 5 s) on the fan speed holds 45 Pa across the closed doors. A door contact
adds +40 % at once, ahead of the PI, and freezes the PI while the door is open (it goes on from its value when the
door closes: no wind-up to 100 %, which would give 80 Pa). Above 60 Pa (door force) the speed is cut by 2 % per Pa
over. Alarms: overpressure (> 60 Pa for 5 s), pressure low (< 30 Pa for 60 s, doors closed). Model: p = 80 Pa x
(speed / 100)^2, / 8 with a door open, first order 3 s, while the fan's run feedback is on (about 75 % for 45 Pa).
Known limit (by reading, not measured): the PI starts each cycle from its own clamped output, so a limit of 0 or 100 % that acts for one cycle overwrites its integral. At
75 % speed that takes one wrong pressure reading roughly 125 Pa too high or 42 Pa too low (1 s cycle); smaller errors do not reach a limit.

**Known fault, found 2026-12-30, offline, not repaired: ONE not-a-number pressure reading takes the stair fan's control away for good.** The PI starts each cycle from its own output of the cycle before and the reading has no
range check, so one such reading leaves not-a-number in its memory, and the speed command stays not-a-number although the readings are right again. Seen offline in the interpreter. The mechanism was measured on a server (7.1.1, 2026-12-30) with `LN(-1)`, which gives not-a-number there and spoils a memory it enters once for good. Whether a sensor or a binding ever delivers such a value is not measured, nor what the fan makes of the command. Two shorter wrong values, beside an undisturbed twin at 75 % and 45 Pa: one cycle (1 s) without the fan command sets the PI back to its start value, up to 16.0 % too slow afterwards, more than 1 % for 32 s, up to
15.7 Pa too low; one reading of 300 Pa makes the fan up to 25.0 % too fast afterwards (100 %), more than 1 % for 29 s, after 1 s at 0 % (`stair_one_cycle.py`, [results/offline/stair-one-cycle.txt](results/offline/stair-one-cycle.txt)).
Corrected 2027-01-01: this note said 12.6 and 12.3 %, which was too mild, because the first two seconds after the wrong cycle were left out. *What to do today:* taking the fan command away for one cycle clears it (offline: 74.5 % again after 40 s), but
nobody will do that in a fire: before the program is used in a building give `DP` a range check, `!((A>=lo)&(A<=hi))`, that holds the last good reading.

Make-up air (a damper per side that opens before extract and closes after it) is NOT built: it needs two more
columns in the matrix and a prerequisite on the extract fans.

Known property: when the last door closes or the fan starts, the PI goes on from the ONE pressure reading before that moment. Offline in the interpreter with the stair
model, beside an undisturbed twin, that reading 30 Pa wrong as a door closes: fan 15 % off, more than 1 % for 27 to 29 s, pressure up to 9 Pa off. Not measured on a server
(`wrong_start.py` in the example `confroom`, table in its `results/wrong-start.txt`).
While a door is open the PI holds its last output, and that rests on the ONE pressure reading before the door opened: 30 Pa wrong there and the PI part is 15 to 18 % off for as long as the
door is open. The door step hides most of it (the speed is at its limit of 100 %, 3 % lower after a reading 30 Pa too high); in the 30 s after the door closes it shows.
The repair is chosen, not built and not tested on a server: the start takes the median of the last three good readings, and after a sensor fault it
waits until three good ones have come in a row; a value or an output held through a fault is the median of the last three, not the last one.
Three wrong readings in a row will still count as real.

## DAMPER type

Inputs `Ovr`, `Mx`, `Dr` (codes 0 none, 1 close, 2 open from its Effect), `Test_Idx`, `Test_Zone`, `Test_Run`,
`Test_Abort` (from DTest), `Open_LS`, `Closed_LS`, `Power_OK` (field or model). Fail-safe closed: the output
`Arb/Cmd_Out` is the energise-to-open command; with power lost the spring closes it and `State/Closed_By` says 2
(power loss) apart from 1 (command). Travel supervision from the command change (`Travel/Cmd_T`, 0.1 s at a 100 ms
cycle) against `Travel/Limit`; travel fault latched until the command changes or `Set/Fault_Reset` (the pop-up's
acknowledge; it starts the timing anew). Mismatch after 5 s, limit switch fault after 2 s. `State/State` 0 CLOSED,
1 OPENING, 2 OPEN, 3 CLOSING, 4 TRAVEL_FAULT, 5 MISMATCH, 6 LS_FAULT, 7 POWER_LOSS (priority LS_FAULT > POWER_LOSS
> MISMATCH > TRAVEL_FAULT > position). Last open / close times, test times, verdict kept (`Travel/Last_*`,
`Test/*`).

## Plant model (equations)

Per damper (`DamperSim`): p 0..100 %; open command with power: dp/dt = +100 / (t_open x slow), else -100 /
(t_close x slow); stuck = position held; open limit p >= 98 %, closed p <= 2 %; faults `Stuck`, `Slow`, `LS_Lost` (1 open,
2 closed limit forced false), `LS_Both`, `Power_Lost`. Defaults 45 s / 15 s. `Plant`: AHUs and fans run feedback
5 s after start, off 10 s after stop (faults `<id>_No_Stop`, `<id>_No_Start`); AHU speed 70 % (40 % while the
damper test runs); p = 300 Pa x (speed / 100)^2 x sqrt(4 / max(n_open, 0.25)), n_open = sum of the AHU's supply
damper openings / 100 (147 Pa in normal mode); door closed 5 s after release (`<id>_Wedged`), put back by hand
(`Faults/Put_Back`); lift recalled 30 s after the signal; access released 1 s after. Panel: `Panel/Line_<k>`,
`Common_Fault`, `Silenced`, `Reset`, `Bus_OK` (heartbeat counter `HB`).

## Binding scheme

`binds.json`, [object below the server, point, target], for `ebox.py bind` (633): each Effect copy reads
`Cause/Zones/S1..S8`, `FF/FF`, `Drill/Drill_St`, `Restart/Step`, its feedback (its Damper's `State/Fb` or the
plant's `<id>/Fb`), a supply damper's Effect its AHU's feedback (`Pre_Fb`), an extract fan's Effect the `Out/Path`
of the four extract dampers on its riser; each Damper its Effect's `Out/Ovr_Out`, `Mx_Out`, `Dr_Out`, DTest's
`Seq/*` and its model (or the I/O paths of `dampers.json` `io`); the model reads `Arb/Cmd_Out`; the plant reads
every Effect's `Out/Cmd`; DTest every Damper's `Test/Test_Done`, both duct pressures, `Any_Row`, `Inhibit`; Cause
the panel inputs and every Effect's `Out/Rst_Pend`; each Stair its fan's Effect `Out/Cmd` and its model, the model
the Stair's `Ctrl/Speed` and the plant's fan feedback. Every source is a computed public signal or a public value,
never another program's input block. `hmi_binds.json` (1046, same form) binds the pages; the pop-up's bind names
are the same in all 16 copies, each bound into its own damper folder.

**Add a damper**: an entry in `dampers.json` (next index, zone, kind, riser, AHU, commissioning times, I/O), an
entry in `effects.json` (type `supply_damper` / `extract_damper`, `damper`, prerequisites) and its column in
`matrix.csv`; for an extract damper add it to its fan's `prereq.path` (at most 4 path slots without a change of
the Effect type: `make_engine.py NPATH`). Then `python3 make_engine.py; python3 make_plant.py; python3 make_binds.py`
and deploy. **Edit the matrix**: change the cell, `python3 make_binds.py`, write the copies' values (a deploy from
step 8, or the one value in WorkStation); the `.aut` files and the pages do not change: the matrix page reads each
cell's letter and delay live from the copy's `Matrix/Cell_<k>` (through `Cells/D<k>`).

## Deploy

All from `examples/firematrix`, one caller on the server machine. `./deploy.sh` does steps 1 to 12 (see its
header); every step removes what it makes first, so a failed or timed-out step is simply run again:
`./deploy.sh --from N`. The script runs from a copy of itself (an edit while it runs changes nothing). Before each
WorkStation step it calls `ebo.sh logon` and stops stray editors (`tam32`). A full deploy takes about 2 hours, most
of it the one import of step 9.

1. Generate, offline tests green (`test.py all`, 21 of 21), files to the server machine.
2. `Fb-Check` each file: `DamperSim`, `Damper`, `DStim`, `Effect`, `DTest`, `Plant`, `Cause`, `StairSim`, `Stair`
   (all nine compile; the compiler accepts `INT` of an expression, `%`, `**`, `SQRT`, the clock blocks, `PVI` and
   8-input expressions, but see "What the server changed" for what `%` and integers do at run time).
3. to 7. Folder `Fire`; `Cause`, `Plant`, `DTest`; the templates `Effects/AH1/Effect`, `Dampers/S1A/Damper`, `/Sim`,
   `/Popup` (the pop-up through the Graphics Editor), `Stairs/A/Stair`, `/Sim`; the four pages as empty graphics.
   All programs run on the server's default program task (`Task 3`); not set to 100 ms, so the damper times are
   whole seconds live. **Stage 1** (optional): `./deploy.sh --stage1` (steps 1 to 6, then `Fire/Stim` loaded and
   the template damper bound to it), `./set_trace.sh d`, `python3 test.py --live d`; then `./deploy.sh --from 7`.
8. Special export of `Fire` -> `clone.py` (29 effect, 16 damper, 2 stair folders, values of `instances.json`, the
   page drawings and their binding points written into the file: no Graphics Editor per page) -> `ebox.py bind`
   with `binds.json` + `hmi_binds.json` (1679) -> to the server machine.
9. `Fire` deleted, the bound file imported (everything is in the file; nothing to keep yet).
10. `Fire-logs.xml` below `Fire` (event log). 11. `Fire-iot.xml` below the server (harness, trace of `TRACE`).
12. Read back: Special export, `clone.py --check`: 68 programs, 2274 references, 161 alarm objects, 20 graphics,
    831 operator values as `instances.json` (0 differ).
Then per test: `./set_trace.sh T1` (renews the harness with that test's small trace), `python3 test.py --live T1`.
Every live test first brings the running programs back to normal (`test.py T.normal()`: fault and test inputs to
their deployed values, drill or damper test stopped, panel reset, Restart, wait for all dampers OPEN). Most take
10 to 20 min; T1 (8 zones, a reset before each) about 2 hours.

## What the server changed

Two things the offline interpreter did not show, found with small probe programs on the server and fixed in the
generators (`firelib.py`); the compiler (`Fb-Check`) accepts both forms, so only a live run shows them:

- **`%` works in 16-bit signed integers, and an XPI output stops at 32767.** `A%100000` with A = 100973 gave -30099.
  The engine packs a zone's state as kind x 100000 + seconds since the cause, so the delay test of every cell was
  false for ever: no matrix cell acted. Every remainder is now written `x-INT(x/n)*n` (`no_mod()`); XPIs carry
  small codes only.
- **An integer wired into a real block arrives as raw bits.** An XPI feeding a one-cycle delay (DELR) read
  1.4e-45 there, so every zone latch fell back as soon as its line went normal. An XPI that feeds a delay or a
  sample is now an XPR (`retype()`, real loops are proven on the server); the skill's `aut.py check()`
  refuses an integer on a real input of a plain block.

## Tests

`python3 test.py [d | t | s | all | D1 .. T11 T7S ST1 ST2] [--live] [--record-trace]`. Results in `results/offline/` (`<test>.txt` log,
`T<n>.csv` tables, `T<n>_events.csv` sequence of events at 0.1 s, `damper_test_report.csv`); the
whole set runs in about 15 s offline. Live: section "Live on the server" below.

**Live time windows.** Live, a value is read from an MQTT trace on the server. A change arrived 5 to 85 s after it
happened in these runs (publish round, snapshot round of 60 s, poll), so every live wait runs 60 s longer
(`benchlib.Live.LAG`) and every live delay is judged with `-10 / +75 s` around its offline window
(`test.py LIVE_EARLY, LIVE_LATE`; first `+30 s`, widened to `+75 s` after a T4 line-fault alarm read 54.7 s with the
program's own delay at 2 s). `T.delay` counts from the poll that first shows the stimulus in the trace when the
trace carries it in time (T3, T4, ST1), else from the write ("no echo" in the result file; none in the last run).
Live checks prove what acts and in what order; the exact delays (2 s, 22.5 s, 60 s ...) are proven offline only.
The live limits that are wider than a row reads are listed in footnote ².

| Test | Stimulus -> pass condition | Offline | Live |
|---|---|---|---|
| D1 | open from closed -> OPEN in 45 +- 2 s, time recorded | PASS (44.2 s) | PASS (stage 1) ¹ ² |
| D2 | power loss while open -> closed in 15 +- 2 s, POWER_LOSS, closed by power loss | PASS (14.7 s) | PASS (stage 1) ¹ ² |
| D3 | stuck while closing -> TRAVEL_FAULT at 22.5 +- 1 s | PASS (22.5 s) | PASS (stage 1) ¹ ² |
| D4 | slow x 1.8, opening -> TRAVEL_FAULT at 60 +- 1 s | PASS (60.0 s) | PASS (stage 1) ¹ ² |
| D5 | open limit lost while open -> MISMATCH after 5 s (5 .. 6 s) | PASS (5.2 s) | PASS (stage 1) ¹ ² |
| D6 | both limits made -> LS_FAULT after 2 s (2 .. 3 s) | PASS (2.1 s) | PASS (stage 1) ¹ ² |
| D7 | override closed while the matrix says open -> closes, source override; released -> matrix within 2 s | PASS (0.2 s) | PASS (stage 1) ¹ ² |
| T1 | each zone alone (8 runs): after 120 s all 29 effects as the row of `matrix.csv`, confirmed; order (supply damper after AHU off or 20 s; extract fan after its open damper is proven); latch holds | PASS | PASS (8 zones) |
| T2 | Z1A, 10 s later Z3A -> first Z1A, X1A open, X3A closed, EFA; then Z2B -> X2B open, EFB | PASS | PASS |
| T3 | panel common fault -> alarm within 2 s, no output moves | PASS (1.1 s) | PASS (0.0 s ² ⁹) |
| T4 | open circuit Z2B -> only the safe cells act; no EFB, PFA, PFB, lifts, access; alarm within 2 s | PASS (1.1 s) | PASS (0.0 s ² ⁹) |
| T5 | S3A stuck open, Z3A -> S3A failed 22.5 +- 1 s after its close command; rest confirmed | PASS (23.0 s) | PASS (25.6 s ² ³) |
| T6 | reset refused while Z1A in alarm; with it normal nothing moves until Restart; steps in order, AHU02 >= 60 s after AHU01 | PASS (61 s) | PASS (step 4 held 63 s ² ⁴) |
| T7 | full damper test, S2B slow x 1.8 -> 16 lines, 15 PASS, S2B FAIL + maintenance alarm; one damper away at most; <= 450 Pa | PASS (max 55 Pa) | PASS (max 147 Pa polled ⁷) |
| T7S | weekly schedule starts the test; with a line fault it is skipped and counted | PASS | not live-able ⁵ |
| T8 | simulated drill Z4B -> every effect shows the row, marked drill; physical outputs identical | PASS | PASS |
| T9 | Z3A / AH2 `-` -> `S`, regenerate -> `.aut` sha256 unchanged, Z3A stops AHU02; restored | PASS | PASS (files; row run offline ⁶) |
| T10 | during Z1A firefighter extract on Z2A -> X2A opens, X1A closes, EFA runs on; auto -> matrix returns | PASS | PASS |
| T11 | Z1B during a damper test -> the damper's test aborted within 2 s of the cause, the row runs | PASS (0.2 s) | PASS (no time ²) |
| ST1 | stretch: Z1A, both stair fans run -> each stair 45 +- 3 Pa within 60 s of its fan's feedback, never > 60 Pa | PASS (20.5 s, max 45 Pa) | PASS (21.8 s; 0.0 s ² ⁸, max 45 Pa) |
| ST2 | stretch: stair A door opens -> speed +40 % within 2 s, PI held; door closes -> 45 +- 3 Pa within 60 s, <= 60 Pa | PASS (1.1 s; 23.6 s, max 48.9 Pa) | PASS (5.9 s; 12.7 s, max 45 Pa ² ³) |

¹ D1..D7 ran live at stage 1 (`deploy.sh --stage1`, one damper driven by `Fire/Stim`) on 2026-12-16, on the Damper
program before a later change of two signal types of its test path (`Test/Phase` and one internal code XPI -> XPR);
the D tests do not use that path. Not repeated on the final build (it needs the stage-1 deploy).
² Judged live with wider limits than the row reads (the row's limits are proven offline only): T3 and T4 "within
2 s" accept up to 77 s; T5 22.5 +- 1 s accepts 11.5 .. 98.5 s; ST1 "within 60 s" accepts up to 135 s; ST2 "+40 %
within 2 s" accepts up to 77 s and "45 +- 3 Pa within 60 s" up to 135 s; D1..D7 ran with the earlier window
-10 / +30 s (D1 accepted 33 .. 77 s); D2 checks that the damper closed by the spring (trace time 20 s), not
15 +- 2 s; T11 checks the verdict ABORTED and that no further damper started, not the 2 s; T6 accepts the refused
reset by its effect (row stays, first-zone time unchanged) without the `Reset_Refused` pulse (this run saw it
anyway), and AHU02's step >= 40 s after AHU01's (footnote ⁴). ³ From the write: the trace lag is included.
⁴ Live the restart is judged by the steps seen rising (a step of a few seconds, here 1,
can fall between the trace's rounds), by how long step 4 is held before AHU02's step, and by the physical order
(fans stopped, every damper OPEN, AHU01 running, lifts and access normal). The live limit for AHU02 after AHU01
is >= 40 s (`test.py`: 60 - 20, the steps are read from polls); the 60 s is proven offline only. ⁵ The server's clock cannot be set: the
schedule is proven offline only. ⁶ The edit and the checksums are file work; the edited row runs on the offline
bench (a live check would need a redeploy of the values). ⁷ The duct pressure is read at the polls (147 Pa is the
value with every supply damper open at 70 %, the 40 % test level gives less), not a continuous maximum; the 16 report
lines and verdicts come from the sequencer's report. In this run the polls saw the test phase of all 16 dampers (in the run of 2026-12-18 four fell between
the polls and were counted by the sequencer index in the trace). ⁸ From each fan's run feedback seen in the trace;
stair B was already in the band at the poll that first showed its fan running (0.0 s). The highest pressure is the
highest of every value the trace carried for the point, not a polled sample. ⁹ From the stimulus seen in the trace: cause and alarm stood in
the same poll (one poll is about 5 s), so 0.0 s means "within one poll", not "at once".

Not tested (built): bus heartbeat loss, live drill, zone and single-damper operator tests, monthly period,
pressure abort, effect failure of fans / doors / lifts (`No_Start`, `No_Stop`, `Wedged`), restart step failure,
path-not-proven alarm, the silenced input, the stair alarms; T7S live (see ⁵); the 100 ms task for Damper, Sim and
DTest (all programs run on the default `Task 3`, so live travel times are whole seconds); a server restart with
the programs running (and the power alarm at start, see HMI).

## Live on the server

**Read again in the night of 2026-12-31 to 2027-01-01 with a reader that refuses such answers: T1 to T8, T10, T11, ST1 and ST2 all pass** (on the server, same programs, same limits; the programs, references and 831 operator
values were read back just before, 0 differ). Every call into the server machine carried a number that its answer had to begin with. In 2359 calls 134 answers of other calls were refused; the count stands in the result file of each test.
The table above and `results/live/` hold this run. T9 has its live part in files and its row on the offline bench (footnote ⁶), no call of it counts here. Its first run passed every check and then ended in an error of a harness line that was new
for this rerun (it asked the offline bench for its number of calls): FAILED, kept in [results/live/T9-first-run.txt](results/live/T9-first-run.txt). The line was corrected and the second run passes (`T9.txt`).
**D1 to D7 were not repeated** (they need the stage-1 build): for them the paragraph below still holds.
*What this rerun does not show:* the trace is sent on change and carries no time of its own, so a gap in it would not be noticed; only answers of other calls are excluded.
The paragraph below is about the runs of 2026-12-16 to 2026-12-18 and is kept as history.

**Known weakness of the earlier results (found 2026-12-31): they were read over a path that can give an old answer.** The bench read the server machine through its hypervisor's agent, and that path sometimes hands out the answer of an EARLIER call, without an error. Measured on 2026-12-31 on the same machine, with a number in every call: 7 foreign answers in 250 calls. How often it happened on the days of these tests is not known.
*What it could have done (by reading):* the bench took the newest value of each point from an answer and had no time beside it, so an older full reading would have counted as the present one. A check that waits for a state could then pass on an old reading in which that state stood; a check that a state holds in every sample could fail for nothing. The event files and the damper test report in `results/live/` come from the same readings. The programs are not concerned, only the proof. No test was found wrong; none had been rerun yet with a reader that refuses such answers when this was written. **Take "pass" of D1 to D7, and of every run up to 2026-12-18, as "passed, read without this protection".** The offline results are not concerned.
On the EBO machine itself, where the published `scripts/ebo.sh` runs, PowerShell is started directly and this path is not used.

All live runs except D1..D7 (footnote ¹), the rerun of 2026-12-31 included, ran on the build deployed on 2026-12-17/18 (`deploy.sh` steps 1..12, read
back 831 values / 0 differ) after its 16 files on the server machine were checked equal to the local ones by
SHA-256. Earlier live runs of T1, T6 and T7 had run on older Cause / DTest / Damper programs (a file copy to the
server machine had failed without an error, so a redeploy loaded old files) and are replaced. Runs on this build up to 2026-12-18:
T2, T4, T5, T8, T9, T11, ST2 (first run), T1, T3, T6, T10 (second), T7 (third), ST1 (fourth).

The trace of these tests lost no message by the server's own log: it names no dropped message of this example's clients while the tests ran (December 2026, and read again after the rerun of 2026-12-31), and at most 51 points per client stay below the about 100 that
one client can hold.

What the live runs changed: only the harness, never the programs. The MQTT trace (`make_iot.py`, `benchlib.Live`)
drops a state that lasts less than a publish round and lags its cause by 5 to 85 s, so a live check reads
states that last (row, damper state, feedback), counts a delay from the stimulus seen in the trace where it
can (else from the write), and keeps one signal of
all copies on one MQTT client (clients publish out of phase: two dampers read "away" at once in T7 although the
sequencer runs one). A check that failed only by the trace was changed to that evidence and rerun; the test
output says which evidence it used.

`--record-trace` writes `trace_sets.json`: per test the points it reads and writes (instance values set up by the
deploy are not counted). `make_iot.py` builds the harness trace from it (`TRACE=T1`, `d`, `t`, `s`; default `t`).

## HMI

On the server, live (WorkStation, Z1A then Z2B in alarm; cut to the page):

| | |
|---|---|
| ![Matrix](img/matrix.png) | ![Overview](img/overview.png) |
| `img/matrix.png`: rows Z1A (1st) and Z2B, their cells confirmed | `img/overview.png`: both zones, X1A and X2B open, EFA / EFB and both stair fans running, AHUs stopped |
| ![Tests](img/tests.png) | ![Firefighter](img/firefighter.png) |
| `img/tests.png`: the report of the last full test (T7: S2B FAIL) | `img/firefighter.png`: overrides, drill, the fire panel simulator |
| ![S1A](img/popup-S1A.png) | ![X1A](img/popup-X1A.png) |
| `img/popup-S1A.png`: supply damper closed by the matrix | `img/popup-X1A.png`: extract damper opened by the matrix |

The red ring on "power lost" in both pop-ups is the alarm's state 3 (gone, not acknowledged in the alarm list).
Most likely from the deploy's start, when linked inputs read 0 for some seconds; not checked further (the Damper
program has no start-up hold for its power alarm, see "Not tested").

Known on the pages, to change with the next deploy (not redeployed for it):
- Tests page: "day 7 = Sunday (EBO's WDAY numbering: to confirm)". The schedule is proven offline only (T7S); on
  the server the weekday numbering of `WDAY` was not checked.
- Damper pop-up: "since the command changed" counts on after the travel is confirmed (3270 s and 5558 s in the
  pictures against limits of 22.5 s and 60 s, no fault). It is the time since the last command change, not a
  travel in progress; the bar should stop at the end limit.

The four pages first showed no live value at all on the server ("--", every lamp grey) while the editor-loaded
pop-up was live: a filled page imported under the type name of its empty `Ws-New` graphic stays dead. The skill's
`ebox.fill_graphics()` now gives each filled page a new type name; on this server the four pages were re-imported
once that way (programs untouched).

Offline previews:

`python3 make_hmi.py` writes five graphics and `hmi_binds.json`, and renders previews with values of the OFFLINE
model in scripted situations (`tgml_live_preview.py` runs the pages' own scripts in node; not screenshots of EBO,
fonts approximate, animations shown at their start). Every bound signal is checked against the programs' public
signals; text 11 px and up; red and yellow only for alarms and faults, the firefighter in purple, drills in blue.

- **Matrix** (`Matrix_preview.png`: Z1A, then Z2B 4 s later, S3A stuck; `Matrix_preview_drill.png`: simulated drill
  Z4B). Causes down, 29 effects across in groups. Each cell is ONE bound number from its Effect copy, `Cells/D<k>` =
  disp + 10 x drill + 100 x code + 1000 x delay + 100000 x seconds left; disp 0 not active (grey), 1 waiting
  (outlined, slow 2 s blink, "R 3s" counting down), 2 commanded (outlined), 3 confirmed (solid neutral), 4 failed
  (red), 5 due but overruled (another row or the firefighter wins); a drill draws a dashed outline. The letter and
  delay come from the live matrix value, so a cell edited on the server shows at once. Row headers by
  `Cause/Zones/V<k>` (normal, FIRE ALARM, LINE FAULT, awaiting restart, DRILL), the row's time, "1st". Column
  headers: the effect's state strip, its command letter, its source (FF, drill). Fire mode strip: first zone with
  its time of day, restart step, Restart button, reset refused, restart failed.
- **Overview** (`Overview_preview.png`): the building section: 4 floors x 2 zones coloured by `Zones/V<k>`; roof
  units AHU01 / AHU02, EFA / EFB, PFA / PFB as circles with a triangle (grey stopped, green running); per side a
  supply and an extract riser with each damper as a bow-tie at its floor (white open, blue moving, dark closed, red
  fault) and its name as a button that opens its pop-up; air marks in the supply riser while the AHU runs, in the
  extract riser as return (AHU) and smoke extract (fan); stairs with their fans, pressure and speed (stretch); the
  lobby door per floor (held open / closed); lift shafts with the car (down and dark = recalled). Card: fire mode,
  first zone and time, the 8 zones, the 29 effects (red = failed), panel common fault / silenced / bus lost / line
  fault, damper test and the damper under test, drill, firefighter, restart, duct pressures.
- **Damper pop-up** (`Popup_preview_S3A.png` travel fault, `Popup_preview_X1A.png` open by the matrix): ONE graphic,
  a copy in each damper folder, bound to that folder only (the confroom choice: no "selected damper" value, two
  operators cannot steer each other). Title and identity from `Set/Index` (id, kind, zone, riser, test order); state,
  command source, closed by command / power loss, limit switch and power lamps, model position, time since the
  command against 60 s with the limit, last open / close time against commissioning, last test (verdict, times,
  phase), the five alarms, Acknowledge (`Set/Fault_Reset`), "Test this damper" with a confirm box.
- **Tests** (`Tests_preview.png`: full test with S2B slow, stopped at the 12th damper): the report (16 rows: phase,
  close / open s, commissioning, limits, verdict, state), schedule (off / weekly / monthly, day, hour), skipped
  count, pressure limit and now, Full test now, Stop, Test this zone, Test one.
- **Firefighter** (`Firefighter_preview.png`: Z1A with "extract on" Z2A, T10): banner while an override is active,
  Auto / Firefighter, per zone "AHU off" / "extract on"; fire drill (zone, simulated / live, start, stop, time); the
  fire panel simulator (bench: per zone N / A / OC / SC, common fault, silenced, reset contact, stair doors).

TGML forms: only those seen working in WorkStation (findings "Graphics", the spot-price and step examples): text,
value, text_by, rect_by / fill_by, lamp, alarm_state, set_button, step_button, toggle, the button form, pump circle,
flow marks, the Visibility blink, a script setting Fill / Stroke / Content / Top of its own element, StrokeDashArray.
**Not yet seen in WorkStation**: `link()` (page navigation and the pop-ups; from production graphics; fallback:
`command=None`, or open the objects from the tree) and the confirm box of "Test this damper" (getChild, setValue of
two binds from one click; fallback: Tests page, damper number + Test one).

## Offline model check (autsim.py)

`autsim.py` executes the block lines, wires (with their pin numbers), constants and parameters of the generated
files, bound by `binds.json` and set up by `instances.json`, so a wrong pin or binding shows offline. It cannot
show: the compiler's rules, the server's execution order and binding latency, 32-bit rounding, the task cycle.
Assumed semantics (each a point to confirm on the server): C operator precedence, true = 1, `%` = fmod, `INT`
truncates, a DELR / DELB gives last cycle's value, a binding delivers the source's value of the tick before.

## What only the server can decide

- Compiler: `INT(expression)`, `%` on reals, `**`, `SQRT`, `PVI`, `MINUTE` / `DATE` / `WDAY`, 8-input expressions
  (deploy step 2). Block counts are below the largest compiled (Cause 267, Effect 163, Plant 158; about 490 on a production site).
- A 100 ms task for Damper, Sim, DTest on an Enterprise Server (0.1 s resolution of the travel times).
- Number range: the zone state (up to 299999) and the first-merge key (up to about 1e7) are whole numbers exact in
  32 bits; above 99999 s (27.7 h) a row's time stops counting (the first-merge order then falls back to slot order).
- 633 program and 1046 graphic bindings and 161 alarm objects in one import: deploy time, and whether a binding of a public parameter (`PVI`
  of `Plant/Panel`) as a source works (computed signals were proven, parameters were only written by MQTT so far).
- Start-up: every input reads 0 until its binding delivers (a damper shows POWER_LOSS for a moment after a load).
- Week day numbering of `WDAY` (Sunday = 7 assumed; `DTest/Set/WDay`).
- The HMI forms not yet seen in WorkStation (section "HMI"): `link()` and the confirm box of "test this damper".
- The cell display number `Cells/D<k>` reaches about 1e7 (100000 x seconds left): exact in a 32-bit real.

## Deviations (what EBO, or this build, does differently from the brief)

- The engine does not read `matrix.csv` at run time (a Function Block program reads no files): the generator
  writes the matrix into operator values of one Effect program type per column; the logic is the same file for
  every column and every edit (T9).
- At most 9 zones per engine (the first-merge key packs the zone slot in one digit); more zones: a second engine.
- Door feedback time 10 s instead of 5 s: the model closes the door 5 s after release, and a 5 s limit with 1 s
  cycles and binding latency fails a healthy door.
- Lifts and access have no safe action (`-`): they need energy, so a line fault does not run them (as the brief
  says), and their cells count as "energise" in the merge.
- Stair fans merge `safe` (they have no S cell, so any row runs them, the earliest delay first).
- Two firefighter buttons in conflict: the safe action wins.
- An extract fan whose path is proven after the 60 s alarm still starts (the alarm stays).
- A travel fault is latched until the command changes or the operator's fault reset, which restarts the timing.
- A panel reset is all-or-nothing: refused while any latched zone's input is not normal.
- The zone test runs the sequencer over all dampers and skips the others (2 s each); the sequencer stops 2 s after
  a real alarm so that the damper under test records ABORTED.
- 0.1 s time stamps only where a program runs at 100 ms (dampers, DTest) and in the offline event log; engine
  events have 1 s; the live trace has whole seconds.
- The event log on the server is one change-of-value trend log per signal (205 logs of 1000 records), exported as
  CSV from WorkStation, not one combined ring; the combined CSV is the offline bench's (`T<n>_events.csv`).
- Operator commands act on a change of the value (one write per click), not on a 1-then-0 pulse (section "Engine
  rules").
- No event list page with filters: TGML has no list element known to work. The sequence of events is the trend
  logs of `Fire/Log` (205 change-of-value logs), filtered and exported as CSV in WorkStation's own trend log and
  alarm views; the pages show the current state.
- The damper report shows no date of the last test (no date signal in a program); the time of each verdict is in the
  event log (`Dampers_<id>_Damper_Test_Verdict`).
- Air marks run in the risers (supply while the AHU runs; return and smoke extract), not per floor branch (that
  would need the AHU state and each damper together in one signal).
- A simulated drill shows the drilled row's cells as "commanded" with a dashed outline (what would be commanded);
  the drilled zone's time is the drill's time on the Firefighter page, not in the row header.
- Not built: the stretch's make-up air.
