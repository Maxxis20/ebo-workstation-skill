# Fire mode cause-and-effect matrix: the prompt that reproduces it

What a user with the public `ebo-workstation` skill installed would give their agent to get this example, or one
close to it: the building automation side of fire mode on an EcoStruxure Building Operation Enterprise Server: a
reusable smoke damper Function Block program with travel supervision, a cause-and-effect matrix kept as data and run
by one generic engine, a plant model so it runs without I/O, a periodic damper test, a fire drill, and scripted tests
with a real pass / fail.

**A demonstration, not a certified life-safety system. Do not use it as is in a building: real fire functions
belong to the fire alarm system, certified equipment and the local codes.**

Skill version: `ebo-workstation` has no version number. Written against the skill as of 2026-12-10,
EBO 7.1. Built offline first (the example's own interpreter), then deployed and tested live on an Enterprise
Server (README, "Live on the server").

## Short

> With the ebo-workstation skill, build the BMS side of fire mode for a 4-floor office: two fire zones per floor,
> two AHUs, a supply and an extract smoke damper per zone, two extract fans, two stair pressurisation fans, door
> magnets, lifts and access release. One reusable damper program with travel supervision, a cause-and-effect matrix
> in a CSV file run by one generic engine, a plant model, and scripted tests. Not a life-safety system: a demo.

## Full

> On an Enterprise Server alone (no automation server, no I/O), with the ebo-workstation skill, build the building
> automation side of fire mode in `/Server 1/Fire`. Everything from Python generators; check offline before
> loading. It is a demonstration, not a certified life-safety system: say so in the README.
>
> **Building**: 4 floors, zones 1A .. 4B (A west, B east). AHU01 serves the A zones, AHU02 the B zones. Per zone a
> supply damper on its AHU branch and an extract damper on its side's riser (16 dampers), extract fans A and B,
> stair pressurisation fans A and B, door magnets per floor, two lifts, an access control release.
>
> **Damper**: one program type, one copy per entry of `dampers.json` (id, zone, supply / extract, riser,
> commissioning travel times, its own I/O). Inputs: open command, open and closed limit switches, actuator power.
> Fail-safe closed; "closed by power loss" reported apart from "closed by command". Travel time from the command
> change to the end limit, 0.1 s if the platform allows; limit = the smaller of 1.5 x commissioning and 60 s, else
> travel fault; last open and close times kept. Mismatch: end limit lost with the command unchanged > 5 s; both
> limits > 2 s = switch fault. States CLOSED, OPENING, OPEN, CLOSING, TRAVEL_FAULT, MISMATCH, LS_FAULT, POWER_LOSS.
> A command arbiter inside it: firefighter override > fire matrix > live drill > damper test > normal; the winning
> source is an output. Verify ONE damper first against a model (45 s motor open, 15 s spring close, faults stuck,
> slow, limit lost, power loss): open in 45 +- 2 s, spring close in 15 +- 2 s, stuck while closing -> travel fault at
> 22.5 +- 1 s, slow x 1.8 opening -> travel fault at 60 +- 1 s, mismatch after 5 s, switch fault after 2 s, and the
> override interlock.
>
> **Matrix as data**: `matrix.csv` (zones in rows, effects in columns, cells C O S R X L -, `R+5` = 5 s after the
> cause), `effects.json` (type, de-energised safe action, merge rule, prerequisites, feedback time, drill allowed),
> `zones.json`. One generic engine, nothing per zone in the logic: editing a cell and regenerating changes the
> behaviour without touching a logic file (prove it with checksums). Rows latch until the panel reset and the input
> back to normal; a panel common fault is an alarm only. Several zones: the safest action wins for AHUs, supply
> dampers, doors, lifts, access; the first zone in alarm wins for extract dampers and fans. A supply damper closes
> once its AHU is off, at the latest 20 s after the stop; an extract fan starts only when its open extract damper is
> proven open (not proven within 60 s -> "extract path not proven" alarm). The example matrix: the alarmed side's
> AHU stops and its four supply dampers close, the other AHU runs on; only the fire zone's extract damper opens and
> its side's extract fan runs; the own side's stair fan runs at once, the other one 5 s later (`R+5`); door magnets
> release on the alarm floor and the one above; both lifts recall; access releases. Each zone line is supervised
> (normal, alarm, open circuit, short circuit; a bus heartbeat lost for 10 s counts as a line fault on all zones): a
> broken line runs only the safe cells of its row. After a reset nothing moves until the operator confirms Restart;
> then a staged restart gated by feedback (fans stop, dampers open and proven, AHU01, AHU02 at least 60 s later,
> lifts / access / doors; a step not confirmed in 120 s -> "restart failed" alarm). Feedback not confirmed in time
> (damper its limit, fan / AHU start 15 s, stop 20 s, door 5 s, lift 120 s, access 5 s) -> effect failed alarm, the
> row carries on. Firefighter overrides per zone: AHU off, extract on, one enable switch, highest priority.
>
> **Plant model** (no I/O): AHUs and fans give run feedback 5 s after start, off 10 s after stop; AHUs at 70 % in
> normal mode, duct pressure p = 300 Pa x (speed / 100)^2 x sqrt(4 / max(n_open, 0.25)), n_open = the AHU's open
> supply dampers (147 Pa with all open); a door closes 5 s after release (fault "wedged"); a lift is recalled 30 s
> after the signal; access releases 1 s after; panel test inputs per zone line plus common fault, silenced, reset.
>
> **Also**: an event log (every cause, command, confirmation, failure, override, reset, test, drill step, time
> stamped, at least 1000 entries, CSV); the first zone in alarm with its time; a weekly (Sunday 02:00) or monthly
> (first Sunday) damper test: one damper at a time, close, time it, hold 10 s, open, time it, 30 s pause; AHUs at
> 40 %; abort above 450 Pa duct pressure (reopened, "aborted", not "fail"); PASS when both times are within 1.3 x
> commissioning and 60 s, FAIL raises a low-priority maintenance alarm; a CSV report line per damper; skipped and
> counted while anything is active; aborted by a real alarm within 2 s. A fire drill, simulated (outputs inhibited,
> the matrix shows what would happen, marked DRILL) or live (only the effects allowed to move, 15 min at most, then
> the normal restart); a real alarm cancels it at once.
>
> **Stretch**: stair pressurisation, a PI on the stair fan speed holding 45 Pa across the closed doors, never above
> 60 Pa (door force); a door contact adds +40 % speed ahead of the PI within 2 s; model p = 80 Pa x (speed / 100)^2,
> / 8 with a door open, first order 3 s.
>
> **Tests** with result files and a real pass / fail: (D1..D7) the damper tests above; (T1) each zone alone, 8
> runs: after 120 s all 29 effects compared automatically with its matrix row, confirmed, order kept, the latch
> holds after the input returns to normal; (T2) Z1A, 10 s later Z3A -> first zone Z1A, X1A open, X3A closed, EFA
> runs; then Z2B -> X2B open, EFB runs; (T3) panel common fault -> alarm within 2 s, no output moves; (T4) open
> circuit Z2B -> only the safe cells act (no EFB, PFA, PFB, lifts, access), line fault alarm within 2 s; (T5) S3A
> stuck open, Z3A -> S3A failed 22.5 +- 1 s after its close command, the rest confirmed; (T6) reset refused while
> Z1A is in alarm, with it normal nothing moves until Restart, steps in order, AHU02 >= 60 s after AHU01; (T7) full
> damper test with S2B slow x 1.8 -> 16 report lines, 15 PASS, S2B FAIL plus maintenance alarm, at most one damper
> away from normal, duct pressure <= 450 Pa; (T7S) the schedule starts the test, a line fault skips it; (T8)
> simulated drill Z4B -> the matrix shows the row, physical outputs identical before and after; (T9) matrix edit
> Z3A / AH2 `-` -> `S`, regenerate, logic files unchanged by checksum, Z3A now stops AHU02, restore; (T10) during
> Z1A firefighter extract on Z2A -> X2A opens, X1A closes, EFA runs on, auto -> the matrix returns; (T11) Z1B during
> a damper test -> the test aborted within 2 s, the row runs; stretch (ST1) both stair fans running -> each stair
> 45 +- 3 Pa within 60 s, never above 60 Pa; (ST2) a stair door opens -> +40 % within 2 s, door closes -> 45 +- 3 Pa
> within 60 s, <= 60 Pa. Run them offline first, then live on the server.
>
> **HMI**: a live matrix page (causes down, effects across, each cell its letter: grey inactive, outlined and
> pulsing while waiting with its delay counting down, solid when confirmed, red when failed, dashed for a drill;
> row header with its time and "1st"); a building section (4 floors x 2 zones coloured by state, AHUs and fans as
> circles with a triangle, each damper as a bow-tie on its riser, stairs, doors, lifts, air marks only where air
> flows, a status card); ONE damper pop-up shared by all 16 (state, source, limit lamps, travel against the limit,
> last times against commissioning, last test, alarms, test this damper with confirm, acknowledge); a damper test
> report page; a firefighter page with a banner while an override is active. Red and yellow only for alarms and
> faults.
>
> README with what was built, the engine rules, the binding scheme, how to add a damper and edit the matrix, the
> test table (offline and live), deviations, what was not tested, and what only the server can decide (compiler
> rules, block counts, cycle time).

## What the builder added that the prompt alone did not produce

- How a Function Block program can be "driven by data": one Effect program type per column holding its cells as
  operator values, and the zone state packed in one number per zone (kind x 100000 + seconds), so each column needs
  one binding per zone.
- A multi-rate offline interpreter (dampers at 100 ms, engine at 1 s) to run the tests before any server session.
- Practical choices listed as deviations in the README (door feedback 10 s, all-or-nothing reset, fault reset of a
  latched travel fault, the conflict rule for firefighter buttons).
