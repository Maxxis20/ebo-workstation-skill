# Hybrid heating plant: ground-source heat pumps, storage, peak heat, PV and spot price (EBO)

The task and a prompt to reproduce it: [PROMPT.md](PROMPT.md).

**Status: offline 16 of 16. Live 15 of 16, with the programs in this folder (one run on the server, 2026-12-26 to 27): test 14 failed.**
Test 14 wants the export 25 % below the baseline's and got 24.2 %. Test 16 passed, with 30.0 min where the task allows 30: the plant does not
hold that robustly (section "Limit of the task"); an earlier run with older programs failed it. Stages 1-3 are EcoStruxure Building Operation (EBO 7.1)
Function Block programs (`.aut`), stage 4 the HMI. Offline means `autsim.py`, this example's own interpreter, not EBO. Live means the
programs on the server, read and driven over MQTT (section "Live results"). Stage 5 (stretch) is not built.

"The task" is what [PROMPT.md](PROMPT.md) asks for; its equations are in "Plant model", its limits in the table "Must hold" under "Tests".

### Changed after the first live run (programs of commit `8573458`)

| What was wrong | How it showed | Now |
|---|---|---|
| The top sensor B1 had no substitute | open circuit (150 degC) looks like a full tank: all peak heat cut, a lost unit's included; 8.8 K under the curve at -10 degC (offline) | choice 16; test 11 has the case |
| Range checks passed "not a number"; heat pump, outdoor and supply sensors had no check at all | `sensors.py`: 45 of 214 cases failed | choice 16; 0 of 244 fail, 5 named limits. Two more reads of the substitutes found faults that one bad sensor at -10 degC does not show: 71 scenes with other weather, two faults at once and a restart; 0 fail now |
| Immersion heater and peak stages chattered against each other | live 13 immersion turns in the evening, five of 5 min; offline 25, six of them half a minute | choice 13; offline 11 turns, the shortest 9.3 min; test 16 judges the count |
| Test 7 judged lag calls through a 0.3 K allowance, because the condition is gone before the next trace row | 4 of 7 live calls passed only by it | the program keeps the values it called on; the test judges those |
| "A lost row at the judged moment makes a test invalid" was applied by hand | test 4 | in `test.py`, for a pass as much as for a fail |

**Known fault, by reading from the measured rule, not run (2026-12-30): an integral time of 0 gives the FASTEST integral, not none.** A server gives `X/0` = `X` (7.1.1, measured), so with `Ti` at 0 the integral moves by gain x error in every cycle, as with 1 s. Here that is `Set/Mix_Ti` of `Ctl`
(mixing valve, 120 s) and `Set/Ti` of `HP` (pump, 20 s). A `Set/DM_Step` of 0 (150 K min) calls too little peak heat: the degree minutes are held one below `DM_Start`, so the deficit calls one stage, at most two, however large it is
(stages for a lost unit come on top). The program limits none of the three. *What to do today:* never set them to 0.
The offline interpreter `autsim.py` gives `X/0` = 0 in this version; on the development state the offline tests and checks were run under both rules, 365 output and result files, none differs, and no test divides a value other than 0 by 0.

## Deviations (what EBO cannot do, or what this build does differently)

What the platform cannot do, and the nearest thing:

| Task asks | On EBO | Nearest thing built |
|---|---|---|
| Hourly day-ahead prices | A Function Block program cannot fetch anything (and the controller must not, per the task) | `Price.aut`: 48 operator values `Set/P00..P47` (c/kWh), `Set/Start` (plant hour number of P00), `Set/Count`, written from outside: an MQTT command per value (the harness of `../firematrix`), or a bridge as in `../spot-price` (there an MQTT client fills server values from a bridge that fetches day-ahead prices; 15 min feeds are averaged to hours by the writer). Built-in test profile: `Set/Test = 1` |
| Time of day, weekday, 1 September | The clock blocks (`HOUR`, `WDAY`) read the server's wall clock (a test bench clock may stand still) and know no warp | A plant clock in `Site.aut`: dt = cycle time x `Warp`, plant seconds since a sync (`Set/Base`, command `Sync`), day 0 = a Monday; hour, weekday, day of year, 5 min and hour counters from it. Every timer, lag, ramp, counter and integral uses dt |
| Time warp x60 | The program cycle stays 1 s, so dt = 60 s at x60: coarser than the 30 s flow proof and the 60 s brine delay | Timers resolve to one dt. Stage-1 tests run at warp 10 (3, 4, 5, 8 and 11 at warp 1 around the event); live, stage 1 needs warp <= 10 |
| PI loops on plant time | `PIDA` integrates over wall time | Velocity-form PI written in expressions on dt, tracking its final command (charge pump speed, mixing valve) |
| An optimiser | none needed: the task asks for an explainable rule | The rank rule of the task, 48 comparisons per quantity in `Price.aut` |
| HMI: shared faceplate, gradient tank, 48 h price chart | possible on EBO (graphics bound per copy, `../apartments` popup) | Built offline (section "HMI"): one pop-up graphic bound per unit folder; the gradient as 8 coloured bands per layer, interpolated by a script; the price classes per hour computed in the graphic by the controller's own rule (the program knows only the class of the current hour) |
| HMI: 24 h trend of condenser out and COP in the faceplate, set value page, alarm list | trend charts need trend logs; the alarm list is WorkStation's own alarm view | **Not built**: no trend logs yet; alarm lamps per alarm object on the pages (their AlarmState), no set value page |
| Logged set value changes | EBO's own audit trail of operator writes (not tried here) | nothing extra in the programs |

Choices and changes against the task (each says why):

1. **Hot water pre-heat also on D2 < 40 degC** (`HW_Pre_D2`, when B1 >= T_curve + 2 K, not in expensive mode, and not while
   space heating asks for a peak stage). With the task's immersion rule (on below 58 at D1) the top never falls below 50 except
   in a big draw, so the heat pumps would never pre-heat and the immersion would make all hot water. Start on D1 < 50 is
   kept. The last condition is there because a warm top layer alone is no reserve: at -16 degC, with B2..B4 at 38 degC, the
   pre-heat took both units for 22 min and the supply fell 10 K below the curve.
2. **A running lag unit keeps running through hot water priority** (its heat goes to Tank B through the common
   diverting valve); releasing it there, then waiting its minimum off time, cost 5 K of supply in test 9.
3. **Expensive mode also stops charging at B1 >= T_curve + 3 K**: otherwise a start on B1 < T_curve + 1 runs until
   B4 >= T_cs - 3 and charges the whole tank in the dearest hours.
4. **PV run**: the run gives the lead the cheap-hour set value; the lag joins only by the task's rule
   applied once more (`Energy/PV/PV_Run2`: export still > 8 kW for 5 min while a unit runs on the surplus). Three
   additions: (a) the import that ends a run is counted without the immersion heater, which runs on its own thermostat
   with or without the run (the task's "unless normal charging needs it"); (b) a unit that already runs while the
   plant exports for 60 s gets the run too (`Export_Run`, `Set/PV_T_Run`): it keeps charging on the sun instead of
   stopping at its normal stop and then waiting 5 min + 15 min minimum off for a new start (no start, so no
   short-cycling to filter); (c) during a PV run the lag rule uses the normal T_cs, not the raised one.
5. **The peak-power guard also sheds** (`Energy/Guard/Shed`): a running peak stage steps down every 2 min, the
   immersion heater goes off, when the energy of the hour plus the present load would pass 50 kWh. Blocking starts
   only (the task) left hours of 56-72 kWh in test 15. The shedding has a band (`Shed_Band`: 5 kW x the time left, at most
   0.7 kWh): without it a stage that just fitted was thrown out again on the next ripple of the load and then waited its
   10 min. The band is less than one shed step saves in the time left, so the hour still ends within 50 kWh.
6. **60 degC condenser maximum**: the model clamps T_co at 60 (the unit unloads at its pressure limit); the
   controller acts on the 57 degC margin only, as test 3 asks.
7. **No-flow trips count toward the 3-trips-in-24-h lock-out**; a retry waits the minimum off time.
8. `HP/Set/Score_Ofs`: wear of a used unit at commissioning, added to the score (test 7 uses it).
9. Peak source modelled: the electric boiler 3 x 20 kW on the buffer top (not the district heating exchanger).
    Immersion heater "own thermostat" (D1 lost) modelled as 65 on / 70 off at the top layer.
10. COP now = mean of the last complete 5 min block of plant time.
11. **Coast before the sun** (`Energy/Mode/Mode` = 3): the expected surplus window comes from outside like the prices
    (`Energy/Set/Sur_From`, `Sur_To`, plant hours, from a PV forecast; -1 = none). From `Coast_H` (2 h) before it to
    its end, outside a PV run, the plant charges only to the curve's need (normal T_cs, no over-charge) and the lag
    starts on the B1 rule only on a real deficit (B1 < T_curve), also during a PV run. Charging as lean as in
    expensive hours was tried and was worse: the lead then cycles in a 2 K band, B1 falls under the curve while it
    sits out its minimum off time, and the lag starts from the grid.
12. **Take-over (c) as a floor**: two stages per lost unit are released together after the 5 min (not one per 10 min
    gap); the bivalence and degree-minute stages still step every 10 min.
13. **The immersion heater and the peak stages share a tight clock hour by turns** (`Ctl/HW/Space_Turn`, `Ctl/Peak/Give_Way`). At
   -16 degC the plant wants about 26 kW of electric heat (space heating 14 to 17, hot water 9 to 12), but the 50 kWh guard leaves
   16 to 19 kW between 19 and 22 h. It divides a shortage, it does not remove it: see "Limit of the task, test 16". Whoever starts first keeps the other out for the hour. While a peak stage is asked for but
   not on (`Peak/Want_More`), the hot water has the first minutes of the clock hour (`Tap_Min` 5 min + `Tap_K` 3.5 min
   per K that D1 is below `Tap_Ref` 57), then space heating has the rest: in that order, because a stage that fits can run
   to the end of the hour. Hot water gets its turn at any time when B1 is `Share_Hi` 1.7 K above the curve, or from D1 below
   `Tap_Floor` 50.6 until it is `Tap_Band` 1.2 K warmer (at 50 hot water priority would take both heat pumps). In the hot water's turn a running stage steps down, but only if the
   guard held something back within the last hour (`Hour_Tight`), and never against the stages of a lost unit.
   Against chatter: the immersion gives its turn up only when a stage may start at once (`Peak_Gap` 10 min over), starts at the earliest `Load_T`
   60 s after the stages changed or after it gave way (the meter shows a new load two or three cycles late: both started into the same
   room and the guard threw one out), and goes off on a shed only after `Shed_T` 30 s. A simple
   "the immersion yields while D1 >= 55" was tried first and does not work: D1 settles at 55 and the immersion holds the budget.
14. **Time stamps from before a clock sync do not count** (`HP`: `Count/Starts_60`, the 24 h trip window of the
    lock-out). Plant time restarts at 0 on every sync (`Site/Clock/Sync`), so a start or trip stamped before it lies
    in the "future" and counted as recent: after a re-sync on a running server a unit could stay blocked for up to
    an hour (three old starts) or lock out on its next trip. A stamp later than the plant time is now ignored.
    Found by the live-path dry run (`test.py --live-sim`, section "Tests"); offline the bench is always fresh.
15. **The degree-minute sum has a floor** (`Ctl/Peak/DM`): one step below the threshold of the last peak stage
    (-601 K min with the deployed set values). Without it the sum fell to -1838 K min in a night at -20 degC, every stage stayed
    called for long after the deficit was gone and used up the 50 kWh of the hour. Found on the server, where test 16
    started with the sum test 15 had left.
16. **Every sensor may fail, and no rule reads a raw one.** Good = status good and inside the range, written so that a value that is not a number
    fails too. What stands in for a bad one:

    | Sensor | Range | Bad: |
    |---|---|---|
    | B1 | 2..110 degC | while the supply is on the curve: worked back from the valve, supply + drop x (100 - Y) / Y, with the usual drop over the radiators `Ret_K` x (curve - 25); no other sensor lies in the layer the boiler heats. Valve open and supply short: the supply itself. Else B2 + 2 K, else B3 or B4 + 3 K, else the curve |
    | B2, B3, B4 | 2..110 | B1 - 3 K; B4 or B2 - 3 K; B3; stop with B4 and one more lost on the lead's condenser in |
    | D1, D2 | 2..110 | D2 + 10 K, both lost 60 degC (the immersion heater is then on its own thermostat); D1 - 5 K, not counted for the disinfection |
    | outdoor | -60..60, status | the last good value; alarm |
    | supply | 2..110 | the valve goes to the position the same relation gives, 100 x drop / (B1 - curve + drop); alarm |
    | brine out, condenser out | -40..60, 2..110, status | the frost and the pressure limit hang on them: after 30 s the unit stops and counts as lost (no trip), its peak stages take over; alarm |
    | brine in, condenser in | -40..60, 2..110, status | the last good value (starts go on); kept out of the COP and SPF sums, electricity included; alarm |
    | powers of the units, boiler, immersion | 0..200 kW, not 0 for a minute while commanded on (the immersion only with D1 good: else its own thermostat switches it) | rated power x command in the meter, so that the hour guard goes on; alarm |
    | base load, PV, room | from 0.5 kW, 0..500 kW, from 5 degC | the last good value; 0; the room exception does not count. Alarm for the first two |

    `Ret_K` 0.45 is this plant's radiators: with the model it is near exact, on a real plant it is to be set from a day's trace. After a start of the program
    no charging and no lag call for 30 s: the inputs read 0 until their bindings are live. The last good values are kept over a restart.
    An input whose binding is gone reads 0. Where 0 is no real value the range catches it. For the outdoor and the four heat pump sensors it is one, so
    their status is bound as 1 = good: a point that is gone as a whole reads bad. **Not seen**: one lost value binding while the status of the same
    sensor still says good (outdoor, brine). Outdoor then counts as 0 degC, which leaves a house too cold in frost; brine out as 0 degC hides the
    frost limit. That comparisons with not-a-number are false on a server too was measured (7.1.1, 2026-12-30, with `LN(-1)`).

## What is built

| Program (`.aut`) | Generator | Blocks | Copies on the server |
|---|---|---|---|
| `Site` plant clock, weather, PV, base load, hot water draws | `make_site.py` | 53 | `HPP/Site` |
| `Price` 48 prices, rank, mean, class with hysteresis | `make_site.py` | 285 | `HPP/Price` |
| `HP` HEATPUMP type | `make_hp.py` | 225 | `HPP/<copy>/Units/<id>/HP` per `heatpumps.json` entry |
| `HPSim` heat pump model | `make_hp.py` | 53 | `HPP/<copy>/Units/<id>/Sim` |
| `Tank` TANK type (up to 4 layers, `Set/N`) | `make_tank.py` | 59 | `HPP/<copy>/Tanks/TankA`, `TankB` |
| `Ctl` plant controller | `make_plant.py` | 325 | `HPP/<copy>/Ctl` |
| `Model` borehole, tanks, building, draws | `make_plant.py` | 115 | `HPP/<copy>/Model` |
| `Energy` price mode, PV run, guard, meter, cost, KPIs | `make_energy.py` | 191 | `HPP/<copy>/Energy` |

`<copy>` = `Main` (controlled) and `Base` (the parallel baseline: same programs, `Energy/Set/Price_En`, `PV_En`,
`Guard_En` = 0). Each unit's `HP/Set/Unit_No` (1, 2 ... in `heatpumps.json` order) lets the shared pop-up show its
id and whether it is the lead. 20 programs, 311 bindings (`make_binds.py` -> `instances.json`, `binds.json`). The largest program
(Ctl, 325 blocks) is below the largest one seen compiled (about 490 blocks). `hplib.py` is the helper layer over
the skill's `aut.py` (expression rules checked before writing); `*_io.json` list the public signals.

## Control description (as built)

- **HEATPUMP** (`HP.aut`). Step chain 0 OFF, 1 STARTING (brine and charge pump, both flow proofs within 30 s, else
  a no-flow trip and alarm), 2 RUNNING, 3 POST-RUN (charge pump 120 s). Start needs demand, enable, minimum off
  15 min (from the compressor stop), fewer than 3 starts in the last 60 min (the last three start stamps), no
  fault / lock-out / brine wait / cannot-deliver. Stop on no demand after the minimum run of 20 min, at once on a
  protection. Condenser out set value = the plant's request capped at 55 degC; charge pump speed PI 0.8..2.4 kg/s
  (more flow when too hot; 1.9 kg/s during start and post-run). Condenser out above 57 degC for 2 min -> "cannot
  deliver", stop, no lock-out, restart once condenser in < 52 degC and the minimum off time ran. Brine out below
  -5 degC for 60 s -> stop and alarm, restart after 30 min and brine in > 0. Fault -> stop; 3 trips (fault or no
  flow) within 24 h -> lock-out until `Set/Reset` (acts on any change). Counters: run hours, starts total / 60 min /
  today, heat (flow x delta-T) and electricity kWh, COP now, COP today, SPF since 1 September (plant day of year
  244), wear score = run h + 0.5 h x starts + offset. State 0 off, 1 starting, 2 running, 3 hot water, 4 cannot
  deliver, 5 fault (or a lost sensor), 6 locked, 7 post-run, 8 brine low. Eight alarms (ALARM blocks).
- **TANK** (`Tank.aut`): per layer fault when not inside 2..110 degC, on bad status or on a step above 5 K per plant minute (held
  120 s); energy above 20 degC over the valid layers, charge %.
- **Plant** (`Ctl.aut`): curve 25.5 + 0.75 (17 - T_out), 25..55; T_cs = curve + 3 (cheap: + 10, max 55); condenser
  request T_cs + 2 (max 55; hot water 55). Charging: start B2 < T_cs - 2 (cheap: B4 < T_cs - 5; expensive: B1 <
  T_curve + 1), stop B4 >= T_cs - 3 (expensive also B1 >= T_curve + 3; coast: never the cheap T_cs); lost sensors: choice 16. Lead = available unit with the lower score, the preference taken only while
  both are off. Lag on (B2 < T_cs - 4 after 20 min of the lead) or B1 < T_curve + 1, off B3 >= T_cs - 3 (`Stage/Lag_N`, `Lag_B2`, `Lag_B1`, `Lag_RunT` keep the number of calls and what the last one was called on); none in
  expensive mode or when the guard blocks (in coast or on a PV run the B1 rule only below the curve). Hot water priority (D1 < 50, or D2 < 40 with a buffer reserve and no peak stage asked for): valve to
  Tank B, ends at D2 >= 50 (cheap 53), on cannot-deliver or after 45 min; then the buffer at least 30 min if B1 <
  T_curve + 2. Immersion 58 / 61 on D1, not during priority; it shares the clock hour with a held-back
  peak stage by turns (choice 13). Disinfection Sunday 02-05 on the plant clock:
  recirculation, immersion to 65, D2 >= 62 for 60 min -> done; window end without -> alarm; energy `Dis/E_Dis`.
  Peak: (a) T_out < -10 with both units running -> 1; (b) degree-minutes DM (never below -601) < -300 with all available units
  running -> 1 + one per further -150 (not in expensive mode); (c) two stages per unit lost for 5 min, at once as
  a floor (at most 3). (a), (b) one step per 10 min; down after B1 > T_curve + 2 for 10 min (or shed by the guard); stages cut while B1 >= T_cs. Mixing valve
  PI 2 %/K, Ti 120 s on plant time, closed at once when the heating is off (T_out above 17 +- 0.5).
- **Energy** (`Energy.aut`): mode from the price class; the supply guard (valve 100 % and T_sup < T_curve - 1 for
  10 min) leaves expensive mode until the class changes; coast (mode 3) from 2 h before an expected surplus to its
  end; PV run on export > 8 kW for 5 min (or a running unit while exporting for 60 s), a second unit on 5 more min of
  export > 8 kW, off on import (without the immersion) > 3 kW for 5 min or at the cheap-hour charge level; the 50 kWh hour guard with exceptions counted; meter, cost today,
  saving against the baseline, heat by source, COP of the plant, brine in mean.
- **Price** (`Price.aut`): slot = plant hour - Start; N = Count - slot; cheap = fewer than N/4 of the known hours are
  cheaper and price <= mean - 3, left outside the cheapest third; expensive likewise; N < 12 ->
  normal.

## Binding scheme

Every input block (`<program>/Inputs/<name>`) reads a public signal of another program by absolute path
(`binds.json`, written into a Special export by `ebox.py bind`). Units read the plant clock (`Site/Clock/Warp_Eff`,
`Tp`, `Day`, `Doy`, `Min5`), their demand and set value from `Ctl`, and their own model (`Sim/Model/*`); each model
reads its unit's commands and the plant model (`Model/Sensors/T_Ci`, `Model/Bore/T_Bi`). `Ctl` reads every unit's
`Avail`, `Lost`, `Comp`, `CND`, `Brine_Req`, `Run_T`, `Score`, the tank sensors and the tank OK flags, `Energy`'s
mode, PV run, blocks and shed. Main's `Energy/Inputs/Base_Cost` reads `Base/Energy/KPI/Cost_Day`.

## How to add a heat pump

One entry in `heatpumps.json` (id, kW, pump range, model fit), then `python3 make_binds.py` and redeploy: the unit's
two programs are copies of `HP.aut` and `HPSim.aut`. Limit: `Ctl.aut` and `Model.aut` are generated for exactly two
units (lead / lag and the charge flow sum); `make_plant.py` refuses another count. A third unit needs a staging
order (by score) in `Ctl` instead of lead / lag.

## Plant model (bench without I/O)

The task's equations with an explicit Euler step of dt: heat pump fit, 2 min start lag, condenser
flow = the controller's pump command (the ideal flow is what the speed PI reaches), brine 2.5 kg/s; borehole
C_g = 3.5e7 kJ/K, H_g = 20 kW/K, state kept in mK below 7 degC (32-bit floats would lose the 1e-6 K steps); Tank A
4 x 1000 kg, Tank B 2 x 750 kg with buoyancy mixing, losses, peak boiler and immersion on the top layers,
recirculation 1 kg/s; building 4.5e5 kJ/K, 2.5 kW/K, radiators 110 kW x (dT/27.5)^1.3 written as
`EXP(1.3*LN(x))`, internal gains 7.5 kW x 0.7 / 1.2 / 1; hot water 2400 l/day profile plus a test pulse. Test
inputs: `Tbh_On/Tbh_Val`, `Tci_On/Tci_Val`, `Fault`, `BF_Fail`, `CF_Fail`, `B1_Fail .. D2_Fail`, `Tout_Fail`, `Sens_Fail` (1 to 4: a unit's
brine in / out, condenser in / out; each gives 150 degC + bad status), `Init` with start values.

## Tests (offline: autsim.py, not EBO; live: on the server)

`python3 test.py [all | s1 | s2 | s3 | 1 .. 16] [--live | --live-sim] [--record-trace]`. Results in
`results/offline/T<n>.txt` (PASS / FAIL lines) and `T<n>.csv` (one row per plant minute; live every row). Every test sets its own
stage on a fresh bench. Whole run: about 15 s. Stage 1 (tests 1-6) runs the same programs with HP02, hot water and
peak switched off (operator values). Each offline log ends with the estimate of its live run (below).
`test.py`, `sensors.py`, `sweep16.py` and `make_hmi.py` run as they are. The generators (`make_site.py` .. `make_energy.py`) need the block catalogue
`MentaBlocks.xml` of your own EBO installation in the skill's `reference/` folder first (the skill's SKILL.md says where it lies; it is not shipped).

**`python3 sensors.py`** (offline only: a NaN or a missing binding cannot be made on the server from outside) makes every sensor input of every
control program bad in turn: not a number, far out of range, 0, one binding lost, with both units and with the lead faulted, at -10 degC. It judges the plant:
supply, room, hot water, the real energy of every clock hour, no unit running on without its frost or pressure sensor, and nothing left "not a number"
afterwards. [results/offline/sensors.txt](results/offline/sensors.txt): 244 cases, 239 pass, 0 fail, 5 are the known limits of choice 16. The programs of
`8573458`: 45 of 214 failed. Then 71 scenes that one bad sensor at -10 degC does not show: mild and summer weather, all four sensors of the tank, both units lost,
a restart of the controller, power readings that fail in the evening of test 16, the COP sums, the travel of the valve, the stop
of a unit that loses its brine out or condenser out while its demand stays, and the alarm of every sensor and power reading. 71 pass.
**One of these rows says more than was tested** (found 2027-01-01): "controller restarted, all sensors good, 12 moments" restarted the programs at 6 moments only, four
at +5 degC outside and two at 0 degC. At the other 6, among them all four at -5 degC, the second unit was already called, and the test skips those without saying so. In the 6, and in the row
"supply sensor bad, controller restarted", every signal of the six control programs was 0 after the restart and their memories had changed (checked again offline; the record does not show it). On a server: not tested.

- `--record-trace` writes `trace_sets.json`: per test the points it reads and writes (plus the plant clock `Tp` and
  `Warp_Eff`, which the live stage reads); `make_iot.py` builds the live trace from it.
- `--live`: the programs on the server through the MQTT harness (`benchlib.Live`; results below). Commands go to
  topic `hpp/cmd`; values come from a `mosquitto_sub` trace on the server machine. Results in `results/live/`.
- `--live-sim`: the same live code path on this machine (`benchlib.LiveSim`): the offline programs behind a stand-in trace
  with whole rounds every 10 s, all tests on ONE bench that carries its state on. It proves the test logic, not the
  server: 16 of 16 PASSED. Test 4 also runs there with a row dropped on purpose: at the judged event it must end INVALID, at an idle moment it must
  not matter.

How a live test runs (the same tests, the same warps as offline: 10, and 1 around the events of 3, 4, 5, 8 and 11):

1. **One row is one publish round.** Each trace group has its own MQTT client, is not event driven and is published whole
   every 10 s with a time stamp per value. Group `J` holds every signal the test compares, plus the plant clock `Tp`; the
   other groups are for the record. A row is built from a complete round of `J` only. The log counts incomplete
   rounds and replayed ones, and names every row that is lost (a jump in the publish stamps). At warp 10 a row comes every 100 plant seconds, at warp 1 every 10. A plant clock that goes back inside a
   test means that the server restarted: item 9.
2. **Settle** (the server is not a fresh bench): every operator value some test writes goes back to its deployed
   value (the `.aut` parameter or `instances.json`), tank and weather to a mild state, units off, lock-outs reset, degree-minutes
   cleared, a change of plant day so that the day totals restart, 17 plant minutes at warp 10 so that post-run and
   minimum off time are over.
3. **Stage** at warp 1: the stage's values are written and read back through the trace, the model's start values
   loaded, then the clock sync; the test waits until the trace shows the restarted plant clock, then writes the test's
   warp.
4. **Waits in plant time**: every `trace(span)` runs until the traced `Tp` has advanced by the span (or reached an
   absolute end, e.g. just before midnight for the day tests 13 and 14).
5. **Timings.** From the test's own write (tests 5, 8, 11) the window widens by 10 s early / 30 s late of wall time x warp, the time
   a write needs to arrive. Between two events inside the trace there is no such allowance: an event lies between two rows,
   or is known to one cycle from a timer of the program (`Run_T`, `Off_T`, `Prio_T`), so a delay is a range, printed as such, and
   passes when the allowed window meets it. A range wider than the window decides nothing and fails ("not resolved by this
   trace"). Run and off times come from the unit's timers, with 2 cycles of tolerance.
6. **Test 1** runs 6 h at warp 10 and has 60 s windows: the moment a limit is passed comes from the straight line through the
   last two rows before the event, the event from the unit's timer. The offline test checks that line on its own trace seen
   every 100 s: at most 8 s off in 70 cases; 30 s are allowed. **Test 8** does the same when no row shows D1 < 50 or D2 < 40: the
   priority starts in the cycle that passes the limit and warms the tank again before the next row. The log then says that the start is
   an estimate, and gives the range one row allows. `--live-sim` runs test 8 at all ten positions of the rows. **Test 11** compares the stop
   signal with the condenser temperature to 0.3 K; the one row in which the diverting valve turns between hot water and buffer is left out: the condenser
   then moves by 9 to 17 K in one cycle and the signal follows one cycle later. The log gives the number of rows left out; more than there
   were turns fails the test.
7. **Test 16** judges every stretch below the curve that begins between 16:30 (start of the front) and 22:00 (2 h after the last
   expensive hour), each followed until it is over; a stretch still open at the end of the trace (24:00) fails. Later ones are in the
   log and not judged. Live limit: 30 min + one row. The task's hard limits have lines of their own: T_sup never 5 K below the curve for
   30 min, T_in, no clock hour above 50 kWh without a logged exception, expensive mode left by the supply guard.
8. Counters that carry over (violations, wear) are judged as differences. Values sampled between two rows are not seen live: a
   level ("T_sup within 1 K") is checked every 100 plant seconds, offline every 10.
9. **INVALID, neither passed nor failed**, is a test whose evidence is not there. `test.py` decides it, in the same way whether the checks would have
   passed or not: (a) the server restarted under it (the plant clock goes back, or the server process has another start time after the test);
   (b) the connection was cut (no row for 5 min, a command that could not be sent, a remote call that hangs); (c) a write of the test never showed in the trace
   (after 40 s it is sent once more, unless the test counts the time from it); (d) a trace row is lost between the two rows of a judged event: the line that judges
   it is INVALID, but a FAIL of another line stays a FAIL. A
   row lost elsewhere is only logged; an event known from a timer of the program needs no row. The files stay as `T<n>_invalid1.*`, and the test runs once
   more in the same run, once only. A second INVALID of the same test ends the run, or with `--keep-going` goes on to the next test; a second restart ends it always. None was invalid in the live run below.
   `results/live/server.txt` has the start time and the memory of the server process before and after every test.

`python3 test.py --live all` renews the trace on the server before each test (`set_trace.sh`, at most three tries, each failure with its
reason in the log) and stops at the first test that does not pass; with `--keep-going` it runs to the end.

Live wall time: estimated at the end of each offline log, together about 17.5 h.

| # | Test | Must hold | Offline | Live |
|---|---|---|---|---|
| 1 | hysteresis, one unit, 6 h at +10 degC | start within 60 s of B2 < T_cs - 2, stop within 60 s of B4 >= T_cs - 3, no stop before 20 min run | PASS: starts after 50 s, stops after 20 s, runs >= 51.5 min | PASS: starts 14..20 s and stops 9..16 s after the limit, runs >= 50.5 min |
| 2 | demand toggled every 5 min, 2 h | every run >= 20 min, every off >= 15 min, at most 3 starts in 60 min | PASS: runs >= 24.3 min, offs >= 15.7 min, 2 starts | PASS: runs >= 20.2 min, offs >= 15.2 min, 2 starts |
| 3 | condenser in forced to 56 degC | stop 120..150 s after condenser out > 57 degC, "cannot deliver", no lock-out, no restart in 30 min | PASS: 121 s | PASS: 116..128 s (the range of one row; it overlaps the window) |
| 4 | T_bh forced to -2 degC | stop 60..80 s after brine out < -5 degC, alarm, no restart before 30 min and brine in > 0 | PASS: 61 s, restart after 41 min | PASS: 55..67 s (the range of one row; it overlaps the window), restart after 66 min |
| 5 | brine flow proof withheld (interlock) | alarm within 30 s + one cycle of the start request, the compressor never runs, lock-out at the 3rd try | PASS: 32 s after the write | PASS: 30..50 s after the start request (the range of one row) |
| 6 | 3 fault pulses in 24 h | lock-out after the third, off for 2 h, runs after the reset | PASS | PASS |
| 7 | staging 24 h at -12..-4, then 12 h at +5 | the lag starts and stops by its rule, the lead swaps to the lower score and only while both are off, limits of test 2 | PASS: 7 lag calls, 2 lead swaps (only in the mild spell: at -8 the lead never stops) | PASS: 7 lag calls, each by its rule from the values the program kept; 2 lead swaps (in the mild spell) |
| 8 | draw 0.5 l/s for 20 min | hot water priority within 60 s of D1 < 50 or D2 < 40, over within 45 min, D1 >= 58 within 90 min, buffer charging resumes | PASS: 1 s (on D2), 20 min, 47 min | PASS: -8..4 s (an estimate, item 6), 19.1..20.8 min, 48 min |
| 9 | T_out stepped to -18 | first peak stage within 10 min, T_sup within 1 K of the curve from the 2nd hour, 6 h | PASS: 10 s, 0.18 K | PASS: 0..0.7 min, 0.17 K |
| 10 | lead fault at -10 | the lag carries on, two peak stages within 10 min, after the first hour D1 >= 55 and T_sup >= T_curve - 2 K, 6 h | PASS: 5.3 min, 58.0 degC, -0.50 K | PASS: 3.8..5.8 min, 58.0 degC, -0.45 K |
| 11 | B2, then B4 open circuit, 4 h; then B1 with the lead unit lost at -10 degC, 4 h | fault within 10 s, start on B1 - 3 K, stop on the lead's condenser in, limits of test 2; with B1 lost T_sup >= T_curve - 2 K after the first hour and the lost unit's stages not cut | PASS: 2 s; -0.56 K | PASS: 1 s; with B1 lost -0.48 K, the two stages never cut |
| 12 | disinfection Sunday 02-05 | D2 >= 62 degC for 60 min inside the window, energy reported | PASS: 112 min, 26.3 kWh | PASS: 112 min, 25.9 kWh |
| 13 | price day at 0..+4 | over-charge only in the cheapest quarter of the known hours; 17-20 h never both units, starts only on B1 < T_curve + 1 K; cost and 17-20 h energy below the baseline | PASS: 65.92 EUR against 66.70, 86.1 kWh against 87.6 | PASS: 65.71 EUR against 66.51, 85.4 kWh against 90.2 |
| 14 | spring day, flat price, PV | a unit runs on the surplus, export at least 25 % below the baseline, no over-charge 07-09 h, B1 <= 55 | PASS: 17.6 kWh against 23.6 (25.4 % less), B1 max 46.2 | **FAIL: 15.99 kWh against 21.09 (24.2 % less, 25 wanted)**; the other lines passed, B1 max 45.7 |
| 15 | -20 degC, draw at 18:00, 12 h | no clock hour above 50 kWh without a logged exception | PASS: 18 h 55.8 kWh, with an exception; no other above 50 | PASS: 18 h 53.3, 23 h 53.7 kWh, each with an exception; no other above 50 |
| 16 | cold front -4 -> -16 in the expensive hours | T_sup below T_curve - 1 K for at most 30 min at a time (item 7 above); the hard limits: never 5 K below for 30 min, no hour above 50 kWh without an exception, expensive mode left by the supply guard; the immersion heater and the boiler on at most 16 times each, the heater at most 3 times for less than 9 min | PASS: 23.7 min, then 18.0, 17.3 and shorter; deepest 2.7 K, hours up to 49.8 kWh; 11 heater and 10 boiler turns, none short. **The 30 min are not robust, see below** | PASS: **30.0 min** from 17:14, then 21.7, 18.3 and shorter; deepest 3.5 K, hours up to 49.9 kWh, guard left the expensive mode at 17:34; 10 heater and 11 boiler turns, none of the heater's short |

Tests 7 to 13 and 16 also ask for a room temperature (model T_in) of at least 20.5 degC throughout (lowest offline 20.95, live 20.93).

### Limit of the task, test 16: the 30 min are not robust

Test 16 passes offline from its one start state. `sweep16.py` runs the same evening from many (tank temperatures, start and depth of the
front; operator values only, the programs as built); its table is [results/sweep/T16.txt](results/sweep/T16.txt). Offline, not EBO.

| Start states | Early stretch (begins 16:30 to 19:00) over 30 min | Evening stretch (begins 19:00 to 22:00) over 30 min | Evening with the programs of `8573458` |
|---|---|---|---|
| 125 on a grid, front to -16 degC | **35**, longest 38.5 min | 0, longest 24.8 min | 13, longest 45.2 min |
| 144 others, front to -15.5 .. -16.4 degC | 12, longest 34.7 min | 0, longest 28.8 min | 41, longest 50.8 min |
| 160 drawn at random, -15.5 .. -16.4 degC | 27, longest 39.5 min | 0, longest 28.7 min | 35, longest 50.5 min |
| 125 + 125, front to -15 degC | 70, longest 38.5 min | 0, longest 8.5 min | 0, longest 14.2 min |
| 125, front to -17 degC | 35, longest 38.5 min | **125**, longest 56.3 min | **125**, longest 109.8 min |

So the limit is broken in two ways, and only one of them was a matter of the programs:

- **Early: the lean mode, still there.** In expensive hours neither the lag nor a peak stage by degree-minutes may start until the supply guard has
  seen the supply low for 10 min. How long it takes from there depends on what the tank holds when the front arrives. It is as frequent at -13 degC, and gone
  with price control off (0 of 125, longest 11.7 min).
- **Evening: a heat balance that does not close.** Between 19 and 22 h at -16 degC the plant without the hour guard uses about 26 kW of electric heat;
  inside 50 kWh per clock hour it gets 16 to 19 kW, beside two heat pumps running all the time and the base load. Any rule only decides who
  waits: space heating or the tap. One degree colder no rule here holds it: at -17 degC every start state is over.
- **What the turns lost on top.** With the programs of `8573458` the evening stretch took 46.7 min on the server (20:42 to 21:29), and the trace shows why (`results/live/T16_failed_8573458.csv`): D1 stood at
  `Tap_Floor`, whose band was only 0.5 K. `Tap_Short` came at 20:36, 20:44, 20:51 and 20:59, each time for 5 min; each time the running peak stage was
  dropped for the immersion heater, and the hot water had the first turn of the next hour as well. An earlier run of the same day had 48.3 min. Changed since: choice 13.
- **How the values were chosen.** On the first two groups of start states only, at -16 degC and 50 kWh; the random group came after, as a check that they are not
  fitted to their own test. The table shows a plateau, not a point, but a narrow one for `Tap_Band` (about 1 to 1.3): evening stretches over 30 min of 125 and of 144 are 125 and 98 at `Tap_Band` 0.5, 15 and 0 at 1, 0 and 0 at 1.2 (built), 23 and 55 at 1.5. `Load_T`: 0 and 0 at 30 s and at 60 s (built), 0 and 11 at 90 s, 10 and 49 at 120 s. `Share_Hi`: 0 and 0 from 0.7 to 2.2 (built 1.7).
  `Peak_Gap`: 0 and 0 at 120, 300 and 600 s; it stays at the task's 10 min, because a shorter one brings nothing now. With the earlier programs `Peak_Gap` 120 s and
  `Share_Hi` 2.2 did better than the built values; that was a sign of the chatter, not of a better setting.
- **What does hold, in every one of the start states to -16.4 degC as built:** T_sup never 5 K below the curve for 30 min (deepest 4.1 K), T_in at least 20.96 degC, no clock hour
  above 50 kWh, expensive mode always left by the supply guard, D1 at least 50.3 degC.

The numbers of the task (-16 degC, 50 kWh, 30 min) are at the edge of what this plant can do, and the early stretch crosses it from one start state in six. The test
stays as the task has it, and the limit is stated here. On the server the new turns held: the evening stretches were 21.7 min at the most, and the
heater came on 10 times, never for less than 10 min. The early stretch took 30.0 min, read in rows of 100 plant seconds, so there is no margin: the dry run of the live path
(`--live-sim`) reads 31.7 min where 31.7 are allowed, and 33.3 to 35.0 min when a write takes 10 to 15 s instead of 3. One PASS live does not make it robust.

**Test 14, what it took**: three rules. (1) The lag joins a PV run only on a second 5 min of export: two units at about 10.4 kW each
against 16 kW of surplus import, and every run ended after 5 min. (2) The immersion heater's 15 kW does not count as the import that ends a
run. (3) A running unit is kept running on the sun instead of stopping and then waiting for 5 min of export and 15 min minimum
off. The coast window (choice 11) comes on top. The margin is small: at +5 degC the building takes
about 32 kW, so one unit runs most of the day in both copies, and only the stop times of the lead differ. From twelve start temperatures of the
tank the export is 25 to 33 % lower at +5 degC, 25 to 45 % at +6, but only 21 to 26 % at +4: the rule holds the 25 % for the day the task names, not for every one.
On the server it was 24.2 % in the last run and 29 % in the run before (older programs); offline 25.4 %, on the live path's dry run 26 %. Both exports are the
programs' own day counters, so no lost row explains the difference. It was not repeated and no value was tuned.

**Cost against the baseline (test 13, one day at 0..+4 degC, test prices), offline:** 65.92 EUR against 66.70 EUR,
1.2 % less; electricity 17-20 86.1 kWh against 87.6. Small, because at 0..+4 degC the two units run most of the day in both
copies and the base load (8-12 kW) is the same. Both copies start with the same tank (a check in
tests 13 and 14).

## Live results (on the server, bench `Live`)

One run of all 16 tests, 2026-12-26 08:46 to 2026-12-27 02:46 (18 h). No edit in between; the eight `.aut` files on the server machine had the same
SHA-256 as those in this folder before the run and after it. The server process did not restart; its memory moved between 0.6 and 1.6 GB (`results/live/server.txt`).

**15 of 16 passed at the first try; test 14 failed.** No test was invalid, none was repeated.

- **Test 14: failed, not repeated**: 24.2 % less export where 25 % are wanted. See "Test 14, what it took" above.
- **Test 16: passed at its limit**, 30.0 min. See "Limit of the task" above.
- **Earlier runs, kept because they failed:** `T16_failed_8573458.txt` / `.csv` is test 16 with older programs: 46.7 min in the evening. (Its second FAIL, on the clock hours, was
  a fault of the judge: it counted the half minute after midnight as a ninth hour; no hour was above 49.8 kWh.) In `T8_failed_e0035db.txt` / `.csv`
  the hot water priority started in the cycle that passed the limit and warmed the tank before the next row, so the trace never showed D1 < 50 or D2 < 40. The judge then got
  the estimate from the straight line through the two rows before (item 6 above).

**Lost rows.** 29 rows were lost in 24 gaps, beside 5828 rows that arrived. `test.py` names each one and calls a line invalid when a gap hides the event it judges; that
happened to none. So no PASS rests on a lost row.

| Test | Rows lost | Gaps |
|---|---|---|
| 7 | 9 | 9 of 1 row |
| 8 | 2 | 2 of 1 |
| 11 | 6 | 2 of 2 rows, 2 of 1 |
| 13 | 1 | 1 of 1 |
| 14 | 6 | 1 of 2, 4 of 1 |
| 15 | 5 | 2 of 2, 1 of 1 |
| all others | 0 | |

**Why rows are lost is open.** What was measured beside the run:

- *Slow shared storage: a candidate, not the whole answer.* The server is a virtual machine; its disk lies on storage that other machines use as well. The commit latency of one storage disk stood at 100 to
  290 ms when the run began, the others under 40 ms. The nine single rows of test 7 and the two of test 8 were lost while it was high (about 200 to 900 ms), beside large copies of other machines.
  But in 40 minutes without a lost row (17:00 to 17:40) it went up to 674 ms too, and rows were lost with 278 and with 201 ms at the most (tests 14 and 15). The processor load of the
  server (about 21 %) and what it writes are the same with and without lost rows.
- *What the server writes itself: 11 to 14 MB/s, median about 12, all the time, and also after the run.* It is not this example, but the test harness of another
  one on the same server (`../confroom`), left running. Its trace groups publish every point whenever one of them changes, and the room model changes each second: about 1300 messages a second more than the one MQTT
  client can send, with the broker running. For every message it drops the server writes an event and an alarm: about 850 event and 1400 alarm records per second, 12 000 small writes per second into
  the two history databases (3.4 and 1.9 GB). The newest 30 000 events were all from it, so the event log of the whole server reaches back less than two hours. With that client
  switched off it stops (0.008 MB/s, 33 writes a second), see the soak below.
- *The server's own log* has two lines "Publish MQTT message failed: Buffer full" for the trace clients of this example, and stalls of its MQTT scheduler of up to 14 s; neither falls together with
  the gaps more than now and then.
- *A pattern without an explanation:* rows come every 10 s, but the nine gaps of test 7 all lie on one grid of 40 s.

**Soak without tests (2026-12-27).** The same trace, nobody working on the server, first with that client switched off (`Enabled` = No), then on again. All four trace groups lost
the same rounds, and no round came incomplete.

| | Hours | Rounds arrived | Rounds lost | Event / alarm records a second |
|---|---|---|---|---|
| Client off | 6.0 | 2175 | 0 | 2.0 / 2.1 |
| Client on | 6.0 | 2160 | 2 | 1294 / 1295 |
| For comparison: the 18 h run above, client on, with tests | 18 | 5828 | 29 | not counted this way |

- *What it does not show:* that the client causes the losses. Two against none in 6 h each is too few to tell from chance.
- *What it does show:* with the client on, far fewer rounds are lost without tests (0.3 an hour) than in the run with tests (1.6 an hour). So most losses go with the test runs or with
  what else happened on those hours (the storage was not measured in the soak). The cause stays open.
- The flood itself is not needed by anything here: switch the client off before a judged run.

## Deploy checklist (run on the server, 2026-12-18, 12-23, 12-24, 12-25 and 12-26)

Result: all 11 steps on an EBO 7.1 Enterprise Server. On 2026-12-26, with the programs in this folder, they ran in 35 min without a stop. Step 2: all eight `.aut` files compile (`Fb-Check`: "compiles").
On 2026-12-24 step 8 stopped once at its log-on without a message; the same log-on worked a minute later and `--from 8` went on.
On 2026-12-25 it stopped twice. Step 4: "Cannot edit the program because the Function Block Editor has lost connection with the server", with the server
process running on; cause open, a new start of the editor and WorkStation and `--from 4` went on. Step 8: a file copy to the server machine ran into its time-out
(the disk was busy and the session had lost its log-on to the file share); `--from 8` went on after both were settled.
Step 5 stopped twice on a blank Graphics Editor (also for the first graphic of the session), so no graphic uses the
editor any more (step 5 below). Read-back (step 11): 20 programs, 833 references (311 program bindings, 378 graphic
bindings, plus each program's task and each alarm's monitored variable, among others), 62 alarm objects, 2 pages + 4 pop-ups
each with a drawing, 60 operator values checked, 0 differ, no binding point without a reference.

`./deploy.sh [--from N] [--to N]`, the pattern of `../firematrix/deploy.sh` (that example is deployed and read back
on a server): numbered steps, each first removes what it makes, so after a failure it says `resume: ./deploy.sh
--from N`; it runs from a copy of itself; `EBO_DRIVER` selects the driver (default the skill's `ebo.sh`), `TRACE` the
harness trace (default `s1`). One template per program type, then the copies made in the file:

1. Generate (needs `MentaBlocks.xml` in the skill's `reference/`, see "Tests"; `make_site`, `make_hp`, `make_tank`, `make_plant`, `make_energy`, `make_binds`, `make_hmi --no-preview`,
   `make_iot`); `test.py all` must give 16 of 16; the `.aut` files, `Popup.tgml` and `HPP-iot.xml` to the server machine.
2. `Fb-Check` every `.aut` in the editor started alone; stop unless the compiler says "compiles". Expect questions
   on `ABS`, `COS` / `SIN` / `LN` / `EXP` in expressions, `XPI` truncation of a real, negative parameters
   (`PVR (-5)`, `SHR (-9999999)`), `DELI`, `TCYC` (`INT` of an expression, `%` on reals, `**`, `SQRT`, `PVI` and
   8-input expressions compiled in `../firematrix`).
3. Folders `HPP`, `HPP/Main/Units`, `HPP/Main/Tanks` (`HPP` and the harness `HPP_IoT`, `HPP_IoT2` deleted first).
4. `Fb-Load` Site and Price (shared), Main's Ctl, Model, Energy.
5. Template unit `Main/Units/HP01`: HP, Sim, and the pop-up as an EMPTY graphic like the pages: no graphic needs
   the Graphics Editor; `ebox.fill_graphics` writes the drawing into the skill's graphic type skeleton in step 8.
6. Template tank `Main/Tanks/TankA`: Tank.
7. Pages Overview, Prices as EMPTY graphics (`Ws-New ... 'Graphic'`), no editor: in `../firematrix` the Graphics
   Editor came up blank for every page after the first of a session.
8. Special export of `HPP`; `clone.py` first writes every drawing into the file (the skill's `ebox.fill_graphics`:
   the pages and the template pop-up from their `.tgml`, each graphic type's binding points declared from the
   drawing, values as `PropertyReference`, page links and the pop-up links as `ObjectReference`), then copies the
   unit folder per `heatpumps.json` entry and the tank folder per tank, then the whole `Main` folder as `Base`, and
   writes the operator values of `instances.json`; `ebox.py bind` writes `binds.json` + `hmi_binds.json` (311 + 378;
   a link target written `path/` is bound as an object) into the file (bindings drop on every `Fb-Load`, so bind
   last).
9. `HPP` deleted, the bound file imported. Read the import's warning list: an undeclared binding point is dropped
   ("Discarding property ... not defined in owning object").
10. MQTT harness: `HPP-iot.xml` below the server (`make_iot.py`): IoT Interface `HPP_IoT` with the command client
    `Harness` (topic `hpp/cmd`, `{"pointId": "/Server 1/HPP/Site/Clock/Warp", "value": 10}`, all 403 operator
    values of both copies, groups `In*` with Allow subscription) and one trace client per group (further interfaces
    `HPP_IoT2` ... when a trace needs more than three). A group holds at most 40 points, is not event driven and is
    published whole every 10 s (`PublishAllOnCOV`, the plant clock in each group); a shorter interval published nothing.
11. Read-back: Special export, `clone.py --check` (20 programs, 62 alarm objects, 2 pages + 4 pop-ups each with a
    drawing, every operator value, a reference on every binding point).

Then the tests: `python3 test.py --live all`, or one with `python3 test.py --live <n>`; `test.py` calls `./set_trace.sh <n>` first (the
harness renewed with that test's small trace from `trace_sets.json`: 51 to 186 points; `s1`, `s2`, `s3` give a stage's union:
61, 107 and 195). What a live test does: section "Tests".

Dry run (offline, with the programs of `8573458`): all 11 steps against a stub driver that logs the calls and returns a stand-in Special export of
the template state (program objects and alarm objects from the `.aut` text; graphic types shaped like a real export:
all three empty as `Ws-New` leaves them). Clone, drawings, bind and the
read-back check pass on it: 3 drawings written, 20 programs, 654 bindings, 52 alarm objects, 6 graphics, none
without a drawing, 0 values differ. `ebox.py unpack` of the bound file gives `Overview.tgml`, `Prices.tgml` and
`Popup.tgml` back byte for byte; the declared points match `hmi_binds.json` (Overview 103 values + 3 links, Prices
112 + 1, pop-up 38). Program types are fake in the stand-in, so this proves the script and the file handling, not
the server.

Public signal names: no signal is named like a property of an EBO object (`Path` was refused on save in another
example: "Property name 'Path' is not valid"); names such as `State`, `Mode`, `Enable`, `Reset` were saved there.

Still open after the deploy: event logs (the change-of-value logs of `../firematrix`); trend logs for the faceplate
trend; which task (cycle time) each program gets on the server.

## HMI (live on the server; the pictures show the version before the last three alarm lamps)

![Overview, live](img/overview.png)
![Prices and energy, live](img/prices.png)
![Heat pump pop-up, live](img/popup-HP02.png)

WorkStation with live values on 2026-12-24, test 13's price day at 03:48: a cheap hour, HP02 over-charging the buffer. Cut to the
page. What the pictures carry from the tests before: a red ring is an alarm that is gone but not acknowledged; "disinfection not
completed" is up because the test set-up switches the disinfection off inside its Sunday window; the 6 violations are hours
of test 9, which runs at -18 degC with the peak guard off (offline the same 6); the saving is negative at night because the plant buys
heat for the morning in the cheap hours, before the baseline does.

`python3 make_hmi.py` writes the graphics, `hmi_binds.json` and the previews (`tgml_live_preview.py`: the graphics'
own scripts run in node with values of the offline model in scripted situations, drawn by headless Chrome). Every
bound name is checked against the programs' public signals and alarm blocks before a file is written.

| Graphic | Where | What |
|---|---|---|
| `Overview.tgml` | `HPP/Overview` | the plant drawn simply: borehole field and brine pump, each heat pump as evaporator - compressor - condenser (rectangles with a diagonal, a circle), charge pumps (circle with a triangle), diverting and mixing valves (bow-ties, the open port green), Tank A and Tank B with a temperature gradient between their sensors on one colour scale (each value at its height, a failed sensor shown as "fault" and left out of the gradient), peak boiler stages, immersion heater, radiators, hot water and recirculation, PV, meter; pipe colour by temperature (blue 0 .. red 60 degC), flow marks shown and moving only where there is flow; two crossings, the lower pipe cut. Cards: mode, price and class now, curve and charge target, one tile per heat pump (state, lead / lag, heat, electric, COP now, brine and condenser in / out, starts, alarms; "details" opens its pop-up), plant alarms |
| `Popup.tgml` | `HPP/<copy>/Units/<id>/Popup` | ONE graphic, loaded per unit folder and bound to it: state, step, lead / lag, minimum run / off and brine recovery left, values, counters (run hours, starts, kWh, COP today, SPF since 1 September, wear score), the eight alarms, enable, demand mode (auto / off / on), reset |
| `Prices.tgml` | `HPP/Prices` | 48 price bars with the class each hour gets by the controller's rule (cheap = planned over-charge, expensive, normal; past hours faded, unknown hours empty), coast and expected surplus hours as bands, a now-line; mode now, PV and meter, the 50 kWh hour guard, heat by source as one stacked bar, the plant against its baseline copy (cost, saving, 17-20 h, import, export, plant COP), COP and SPF per unit |

Previews (drawn offline by `make_hmi.py` from the programs in this folder): `Overview_preview_cheap.png` and `Prices_preview_cheap.png` (test 13's price day at 03:30, over-charging),
`Overview_preview_expensive.png` and `Prices_preview_expensive.png` (18:30, lean), `Prices_preview_pv.png` (test 14's
PV day at 12:30, PV run, coast and surplus bands), `Overview_preview_fault.png` (-10 degC, HP02 fault, sensor B2
failed, two peak stages), `Popup_preview_HP01.png`, `Popup_preview_HP02.png`, `Popup_preview_HP02_fault.png`.

Tried in WorkStation: the pages and the pop-up show live values; "details" on the Overview opens the pop-up of that unit; enable Off
and On in the pop-up write the value, the button and the "available" lamp follow. First look: neither enable button was lit,
because a digital value reaches the button script as `true` / `false`, not as 1 / 0. Repaired in the skill's `tgml.py`; the four pop-ups
and the two pages were imported again (the programs were not touched; this was after the live tests). The read-back
afterwards: 778 references, 52 alarm objects, 6 graphics, 0 of 60 operator values differ. Not tried: the other buttons
(demand, reset), the "coast" and "surplus" bands with live values. The pages show the controlled copy (Main); the baseline's pop-ups
exist and are bound to Base.

## What only the server can decide (risks)

- Compiler acceptance: all eight programs compile (deploy step 2) with `ABS`, `COS`, `LN`, `EXP`, `INT` in
  expressions and negative `PVR` parameters (`DELI` is not used in the generated files). The plant clock's outputs are `XPR` with `INT()`, not `XPI`: an `XPI`
  saturates at 32767 (`Min5` after 113 plant days) and its rounding of a real is not proven; `INT` of a negative
  value is still untested (used on plant time only, which is never negative).
- 32-bit arithmetic: plant seconds stay below 7 days in the tests (0.06 s resolution); a year would give 2 s.
- Binding latency: the offline bench delivers a bound value one cycle late; a server binding may take longer, which
  adds to every loop (charge pump PI, mixing valve PI). At warp 60 the per-cycle gains are about 0.3: stable
  offline, untested live.
- Load: 2 copies x 9 programs + 2, 2948 blocks at a 1 s cycle on an Enterprise Server.
- Alarm objects from ALARM blocks: 8 per HP copy, 4 per tank, 6 in Ctl, 1 in Energy.

## Not tested

A sensor that reads NaN on the server; alarms seen in the alarm list; the HMI's demand and reset buttons; the stretch (free cooling, inverter units, disinfection in the cheapest night hour: not built); a real price writer
and a real PV forecast writer (`Sur_From` / `Sur_To` set by the test); the PV rules on other days than test 14's; a year of plant
time (SPF reset on 1 September only by construction); a 23/25 h day; a server restart with the programs running.

## Known limits

- **A restart of the server loses the charge latch and the place of the mixing valve** (offline, -10 degC, one unit lost): the supply is more than 2 K below the curve for 48 min, and
  the other unit waits about 18 min before it starts. It recovers by itself.
- **A brine-out value binding that is gone while its status still says good reads 0 degC**: the unit runs 133 to 179 min with the brine-low trip blind. Until then only the heat pump's own frost
  protection helps: do not build this without one. The same with the outdoor sensor: supply up to 12.7 K short, room 20.33 degC.
- **Ctl judges the condenser-in and the supply sensor by their range only**, not by their status: a value that stands still and looks right is used.
- **A limit that acts for one cycle overwrites the integral of the mixing valve and of the charge pump** (by reading, not measured): both PI loops start each cycle from their
  final command. One wrong supply temperature inside the range, 10 K too high, leaves the mixing valve (2 %/K) at 20 % or more, also where less is needed, until the loop has
  worked it off; one condenser-out reading 10 K too low leaves the pump (0.05 kg/s per K, limits 0.8..2.4) at 1.3 kg/s or more in the same way.
- **One cycle of a heat pump's `Fault` contact stops that unit** (by reading, not measured): the contact is the unit's own fault signal and acts without a delay. One wrong
  cycle while the unit runs costs 15 min without that unit (`Min_Off`), and counts as a trip: the third within 24 h locks the unit out until `Reset`.
- **Some starts and decisions rest on ONE reading.** Mixing valve and charge pump start from the last reading before they are released: 10 K wrong there moves the start of
  the valve by 20 % and of the pump by 0.5 kg/s (offline in the interpreter with the reading held, so how long it lasts is not measured). The outdoor value kept while its sensor is
  lost is the last good one: if that one was 10 K wrong, the heating curve is 7.5 K off for as long as the sensor is gone (offline in the interpreter). The one reading of
  the buffer top at the end of a hot water run decides whether the buffer comes first for the next 30 min (`Buf_T`; by reading). None of this was measured on a server.
  The repair is chosen, not built and not tested on a server: the start takes the median of the last three good readings, and after a sensor fault it
  waits until three good ones have come in a row; a value or an output held through a fault is the median of the last three, not the last one.
  Three wrong readings in a row will still count as real.
- **Three protections of a heat pump are judged only while the step chain says "running"** (by reading, not measured): brine out too cold, condenser out too hot, and no flow
  during the run. They look at the program's own step of the cycle before, not at the running feedback `Run_Fb`. A unit that runs without the program (switched on at the unit
  or by a forced output point) has none of the three; `Fb_Missing` looks only for a command without feedback, not for the opposite. The fault contact, the lock-out and
  a lost sensor are judged in every step, but they too only take away the program's command. The repair, not built: judge on the running feedback.
- **What can be forced** (measured 2026-12-27 on the server): `Seq/Comp` and `Seq/Step` are computed values; an MQTT message that writes 0 to them changes nothing.
  The inputs of a program can be forced in WorkStation, and a forced input goes past every protection that reads it (seen on the example `ahu01`, not tried here).
- **The count of heater turns in test 16 does not tell the old band (`Tap_Band` 0.5) from the new one**; the length of the stretch does.
- **Lost rows are counted in the judged group of the trace only.** A value of another group can be one round old at an edge.
