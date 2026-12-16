# Conference room floor: the prompt that reproduces it

What a user with the public `ebo-workstation` skill installed would give their agent to get this example, or one
close to it: a floor of eight conference rooms on an EcoStruxure Building Operation Enterprise Server, every room
the same Function Block program with its own plant model, pop-up and trend logs, copied from one room folder per
entry of a room list; a floor program with aggregates, a weekly schedule with holidays, the run request and duct
pressure reset of the air handling unit that supplies the floor; an animated floor plan and one room pop-up; and
scripted tests with a real pass / fail, one room first, then the floor.

Skill version: `ebo-workstation` has no version number. Written against the skill as of 2026-12-10,
EBO 7.1. The example builds on the AHU01 example (`../ahu01`), which supplies the floor.

## Short

> Build a repeatable conference room program in EBO with the skill: room sensor (temperature, RH, CO2, PIR), a VAV
> box and heating and cooling radiators with control valves. Verify one room first with scripted tests, then draw
> a floor plan and copy the program to eight rooms, each with its own bindings. The existing AHU01 supplies the
> floor. The HMI needs a floor plan with averages, highs and lows, and a pop-up per room with occupancy,
> temperature and the air quality set values.

## Full

> On an Enterprise Server alone (no automation server, no I/O), with the ebo-workstation skill, build a floor of
> conference rooms in `/Server 1/Floor1`. Everything from Python generators, loaded and bound by script.
>
> **One room = one program**, the same `.aut` file in every room. Make the first room the normal way (Function
> Block editor, compiled), export it as a template and copy one room folder per entry of `rooms.json` (name,
> label, seats, area, airflow limits `q_max` / `q_occ` / `q_stby` / `q_unocc`, place on the plan, bindings that
> differ from the defaults). A room folder holds the control program, the plant model, the pop-up and a trend log
> folder; everything inside it is bound relative to the folder.
>
> - Inputs: temperature, RH, CO2, PIR, measured airflow, damper position, supply air temperature and duct pressure
>   from AHU01, AHU running, building schedule, two valve fault inputs. Outputs: airflow set value (l/s), heating
>   and cooling valve 0..100 %.
> - Modes: occupied while the PIR is held (15 min off-delay), standby while the schedule says in use, otherwise
>   unoccupied; movement at night makes the room occupied. Operator override: only 1, 2, 3 force a mode, anything
>   else is auto; it expires after 4 h (settable, 0 = never).
> - Set values heating / cooling: occupied 21 / 24, standby 19 / 26, unoccupied 16 / 28 degC; offset +-3 K, held
>   in its limits, not in unoccupied; cooling at least 1 K above heating.
> - Sequence heating valve - dead band - cooling valve, two PI loops (band 5 K, Ti 300 s). The interlock and the
>   safe positions act on the final command that goes to the valve, after the operator's manual values; "open" is
>   above 0.5 % everywhere; heating wins a conflict. A latch in the program that sets if both final commands are
>   ever open in one cycle. Show on the page when an interlock acts.
> - A loop whose valve is held by something else (interlock, guard, fault position, manual) tracks the value that
>   really went to the valve: no wind-up, and when the hold ends the valve never steps open; it may shut at once
>   if the room is past its set value.
> - The loops never see a bad temperature: they keep the last good value from the first bad reading; a 3 s spike
>   of -40 degC moves no valve by more than 2 %. A temperature fault acts after 5 s (heating 30 %, cooling shut)
>   and the return is bumpless.
> - Sensor fault = out of range (not-a-number too) or a bad status from the source (a status input per sensor),
>   held 5 s. A value that does not move by one sensor resolution (0.1 K / 0.1 %RH / 1 ppm) for 8 h of OCCUPIED
>   time is a maintenance warning only: no fault, still counted, airflow unchanged; it clears when the value moves.
>   A steady value in an empty room is normal: no warning, no fault. Every input over a link (sensors, airflow,
>   damper, supply air, duct pressure) gets a range check and no fallback value; a bad airflow, damper, supply air
>   or duct pressure reading raises a link fault alarm. An input reads 0 until its binding is live, so the sensor
>   ranges exclude 0 and no valve may open or step in the first seconds after a deploy or a server restart. A CO2
>   value that is high for a long time is NOT a fault: a
>   crowded room gets maximum air and the CO2 alarm. A faulted CO2 or RH sensor gives a fixed airflow (occupied:
>   minimum plus half the span; else the minimum). A faulted sensor is left out of the floor's min / avg / max.
> - Airflow = the mode minimum plus the span to the room maximum times the largest of: CO2 demand (800 -> 1000 ppm,
>   the limit kept at least 50 ppm above the set value whatever the operator writes), cooling assist (cooling
>   valve 80 -> 100 %), RH demand (60 -> 70 %RH).
> - Condensation guard: dew point (Magnus) within 2 K of the chilled water temperature (15 degC, a set value) shuts
>   the cooling valve, 0.5 K hysteresis, 60 s on and off; on while temperature or RH is faulted; an alarm only
>   while it holds back a cooling that is wanted (otherwise an indication).
> - Alarms as alarm blocks in the program, priority 1 fault / 2 comfort: CO2 above 1200 ppm for 10 min (back below
>   1150, never from a faulted value); temperature 2 K outside the mode's set values for 15 min, not within 60 min
>   of a mode change; sensor fault 30 s; airflow off its set value by 20 % or 10 l/s for 5 min, only while the AHU
>   runs, its duct pressure is above 30 Pa and 5 min after its start; two valve fault placeholders; condensation;
>   link fault. A rogue zone: damper above 95 % for 30 min with its airflow alarm, a sensor fault, or a bad airflow
>   or damper reading.
> - Operator values as public, writable, backed-up parameters of the program.
> - A plant model per room as a second program: heat balance (outdoor losses, people, light, radiators, supply
>   air), CO2 and RH from people diluted by the airflow, the VAV box following the damper and the duct pressure,
>   a little sensor noise; test inputs for people, extra heat, extra moisture, a broken sensor, a stuck sensor, a
>   short spike, a failed VAV box.
>
> **The floor**: eight rooms CR101..CR108 (20, 16, 8, 8, 4, 4, 10 and 6 seats; 60, 45, 24, 24, 12, 12, 30, 16 m2),
> three on the north side, four on the south, one on the west, a corridor ring, a core, a lounge. A floor program:
> min / avg / max of temperature, CO2 and RH over the good rooms only with "N of M rooms", occupied rooms, rooms in
> alarm, rogue zones, total airflow measured and set, most open damper. AHU01 supplies the floor: the rooms' supply
> air and duct pressure are its points, and the floor's mean damper opening goes into AHU01's plant model so its
> duct pressure follows the dampers. A weekly schedule object Mon-Fri 07:00-18:00 with a holiday calendar (New Year,
> May Day, 24-26 Dec), local time with daylight saving, drives the rooms and AHU01's run; a room occupied outside
> the schedule (movement or forced) also runs AHU01 with a 15 min run-on, and the floor card says "after hours".
> Duct pressure reset, trim and respond: every 2 min most open damper above 90 % -> +4 Pa, below 70 % -> -2 Pa, else
> hold; 50..150 Pa; held while AHU01 is stopped and for 5 min after its start; rogue zones left out and named on
> the card; all rooms rogue -> hold. Add two inputs to AHU01 for the external pressure set value and its enable.
>
> Adding a room = one entry and a script that adds it WITHOUT touching the other rooms: their set values,
> overrides and trend history stay; the floor program is reloaded with its operator values carried over.
>
> **HMI** (TGML): a floor plan page, every room coloured blue / green / orange by its temperature band and grey
> on a sensor fault, occupancy and alarm marked, name, temperature, CO2, RH, mode, airflow and valve bars scaled to
> the room's own maximum; "fault" instead of a number on a faulted sensor; one mark per cause for forced mode,
> interlock, rogue zone, alarm and a valve in manual (a sensor fault is not shown as an interlock). Subtle animation: air marks along a supply duct from AHU01 through the corridors, a branch into each room
> with its VAV damper drawn open or shut, running only while that room gets air. A side card with the aggregates,
> supply air, the run request and the reset. A click on a room name opens ONE pop-up drawing, copied into every
> room folder and bound relative to it: occupancy and override buttons with the time left, temperature with set
> values and offset, CO2 and RH with their set values and +/- buttons, airflow against set value, damper, supply
> air, valves with manual values, interlock / manual / condensation lamps, the seven alarms, a button to the
> room's trend chart. No text below 11 px, nothing overlapping, nothing cut off; show me previews and screenshots.
>
> **Tests** as a script over MQTT (a harness that writes program values by path and a trace of every value),
> pass / fail, results as files. One room first: unoccupied holds 16 degC; occupied switches set values and
> airflow; CO2 raises the airflow and is held between set value and limit; heating to cooling and back, both
> valves above 20 % in turn, the latch still false; standby after the off-delay; CO2-high and sensor-fault alarms.
> Then the floor: two rooms occupied and only they respond; schedule closed -> all rooms unoccupied and AHU01
> stops; the reset trims down on an empty floor and up with full rooms, no step above 4 Pa, held with AHU01
> off; a supply air change moves the valves in at least three rooms. Every test sets its own starting state
> (including the other valve and the mode it needs), restores what it changed and reads the restore back. An
> alarm delay is proven from both sides. The aggregates are computed from the rooms by the test and compared,
> once with one room faulted. One test per requirement above: override against the interlock, manual to
> automatic without a step, guard release without a step, the spike, the guard, a crowded room for two hours, a
> stuck sensor, a bad override value, night occupancy, the rogue zone, a dead link, the first minute after a
> server restart, the holiday and daylight saving dates on the schedule, a ninth room that keeps the others' set
> values.

## What the prompt alone did not produce

- The first build came from the short prompt plus follow-ups (AHU01 as the supply, the duct pressure reset, a real
  schedule object, the animated plan). A second look at the first build then added
  most of the full prompt's requirements: interlock on the final commands, inhibits on the alarms, the crowded
  room that is not a stuck sensor, tracking loops with a release rule, the fail-safe guard, the ramp guards,
  operator values that survive adding a room, tests that set their own stage.
- Reading the generated code before the first runs found the interlock first read the heating request instead of the final command,
  a crowded room was taken for a stuck CO2 sensor, a division by zero when the CO2 limit equals its set value, a
  condensation guard that chattered and failed open, and tests that left the other valve in automatic. All were
  fixed in the generators before the runs.
- What the builder had to work out on EBO (now in the skill's findings, section "Conference room floor"): writing program parameters by full path over MQTT
  makes test inputs and operator values reachable without extra objects; Data Groups publish changes only, so a
  trace needs "publish all on change of value"; `ebox.py bind` could not write an object reference (a graphic's
  link); a log-on left the previous domain in the dialog; eight new TGML forms for the plan (values replaced by
  "fault", bars scaled by a bound maximum, a damper blade, marks visible by a binary, links that open a room's
  pop-up). A shared pop-up cannot show its room's name without a string value per room.
- The pop-up has no trend element (TGML has none known): a button opens the room's trend chart object instead.
- Not done or not proven yet (README, "Deviations and not done"): one room bound to a live sensor (every room is
  bound to its model); the daylight saving and month-end dates of the schedule, and the holiday calendar seen
  acting; a ninth room and a server restart with changed operator values kept; the force of a final valve command
  from WorkStation past the program; what a dead EBO binding reads (only the 0 before a binding is live is known)
  and a last-update-time (stale) check; the total airflow AHU01 delivers (its model follows the mean damper
  opening only); the operator guards, the guard's RH-fault path, hysteresis and 60 s delays, and other built items
  without a test of their own; the flat-line warning on the pages; the single-room tests on the current build.
  Long tests use scaled times, and the room time constants are shortened to 300 s so a test takes minutes.

## What you need

- An EBO 7.1 Enterprise Server and WorkStation the skill can drive (licensed; licence decisions stay with you).
- The `ebo-workstation` skill installed in your agent, with access to the server as its README describes.
- An MQTT broker on the server's machine and the server's MQTT interface, for the test harness.
- An air handling unit on the server to supply the floor (the AHU01 example), or say that a stand-in supply air
  point and pressure set value point will do.
- Optional: one live room temperature (a Modbus, BACnet or MQTT point) to prove an individual binding.
