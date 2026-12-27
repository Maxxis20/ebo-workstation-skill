# Hybrid heat pump plant: the prompt that reproduces it

What a user with the public `ebo-workstation` skill installed would give their agent to get this example, or one
close to it: a ground-source heat pump plant for an apartment block on an EcoStruxure Building Operation
Enterprise Server, as Function Block programs from Python generators, with a plant model and scripted tests.

Skill version: `ebo-workstation` has no version number; written against the skill as of 2026-12-10, EBO 7.1.
Built and tested offline (the example's own interpreter of the generated `.aut` files) and live on an Enterprise Server; the
prompt itself was not replayed by a fresh agent.

## Short

> With the ebo-workstation skill, build the controls of a hybrid heating plant for a 30-apartment block: two
> 40 kW ground-source heat pumps on one borehole field, a 4000 l buffer tank, a 1500 l hot water tank with an
> immersion heater, a 3 x 20 kW electric peak boiler, one radiator circuit, 30 kWp PV and hourly spot prices.
> One reusable heat pump program and one tank program, a plant model with a time-warp clock, and scripted tests.

## Full

> On an Enterprise Server alone (no I/O), with the ebo-workstation skill, build the plant in `/Server 1/HPP` from
> Python generators, checked offline before anything is loaded.
>
> **Units**: one heat pump program type, one copy per entry of `heatpumps.json` (id, kW, pump range, model fit).
> Start: brine and charge pump first, both flows proved within 30 s, then the compressor; charge pump post-run
> 120 s. Minimum run 20 min, minimum off 15 min, at most 3 starts in any 60 min. Charge pump speed holds the
> condenser out at its set value (0.8..2.4 kg/s), set value capped at 55 degC; above 57 degC for 2 min = "cannot
> deliver", stop without lock-out. Brine out below -5 degC for 60 s: stop, alarm, restart after 30 min and brine
> in above 0. Three trips in 24 h: lock-out until reset. Counters: run hours, starts, kWh heat and electricity, COP
> now / today, SPF since 1 September. One tank program for up to 4 layers: sensor faults (range, status, step),
> energy above 20 degC.
>
> **Plant**: heating curve 25.5 + 0.75 (17 - T_out), 25..55; charge set value curve + 3 K; start charging on B2 < set - 2, stop on B4 >= set - 3, with
> a substitute for every sensor that may fail (open circuit, not a number, binding lost), read by every rule, and a test that makes each one bad in turn. Lead / lag by a wear score (run hours + 0.5 h per start). Hot water priority with
> a 45 min time-out, immersion heater 58 / 61 degC, weekly disinfection Sunday 02-05 (65 degC, D2 >= 62 for
> 60 min). Electric peak stages on bivalence (-10 degC with both units running), degree-minutes and lost units (two
> 20 kW stages per lost 40 kW unit).
> Mixing valve PI on the supply.
>
> **Price, PV, guard**: 24..48 hourly prices written from outside (the controller never fetches), a cheap /
> expensive class by rank and mean with hysteresis; cheap hours charge 10 K higher, expensive hours charge only
> to keep the supply; a supply guard leaves expensive mode. PV surplus runs a unit. At most 50 kWh per clock hour
> at the main meter, with logged exceptions; the immersion heater and the peak stages share a tight hour by turns without chatter (count the starts). A parallel baseline copy without these, and the day's cost of both.
>
> **Plant time**: every timer, ramp and integral on a simulated clock with a warp input; no wall clock blocks.
> **Model**: heat pump fit, borehole field, stratified tanks, one-zone building, hot water profile, all with
> stated equations. **Tests**: 16 scripted tests, pass / fail with the limits of the table "Must hold" in the README
> (paste that table here), results as files.
> README with deviations (what EBO cannot do and the nearest thing), a deploy checklist and server-only risks.

## What the builder added by hand

The prompt alone did not give: the plant clock as its own program (the task says plant time; EBO's clock blocks
are wall time), PI loops written in expressions on plant time instead of PIDA, the curve tuning found by running
the model, the hot water pre-heat on the lower sensor, the guard's load shedding, the turns the immersion heater and the
peak stages take in a tight clock hour, and the offline interpreter
(copied from the fire matrix example) that runs the generated files with their bindings.
