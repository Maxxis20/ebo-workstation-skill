# DH-ex2: the prompt that reproduces it

What a user with the public `ebo-workstation` skill installed would give their agent to get this example, or one
close to it: a district heating substation with domestic hot water and heating, a plant model, a graphic.

Skill version: `ebo-workstation` has no version number. This prompt fits the skill as of 2026-12-03 (its last
change); the example itself was built on 2026-11-21 and corrected on 2026-11-22 with the skill of those days.

## Short

> Build a district heating substation in EBO as one Function Block program: domestic hot water loop (valve TV1
> holds TE1 at 58 °C, circulation pump P1) and heating loop (valve TV2 holds the supply TE2A on an outdoor curve,
> pump P2, summer stop). Add a small plant model so it runs without I/O, and an operator graphic with live values.
> Load all of it on /Server 1, bind it and show me a screenshot.

## Full

> I want a worked example of a small district heating substation in EcoStruxure Building Operation, with your
> ebo-workstation skill, on /Server 1. No field I/O: program inputs and outputs only, bound to a simulation.
>
> **Controller** (one Function Block program, modules OUTDOOR, TC1_DHW, TC2_HEAT, ALARM):
> - Outdoor temperature TE2B: fault outside -45...+50 °C, fallback value 0 °C while faulty, first-order filter
>   900 s. The filtered value drives the curve and the summer stop.
> - Hot water: P1 runs while hot water is enabled. PI controller on TE1, set value 58 °C, proportional band
>   60 K, integral time 15 s, output to TV1 0...100 %. On a TE1 sensor fault (outside -20...+120 °C) TV1 closes.
>   Alarm when TE1 is above 65 or below 50 °C for 300 s while the loop runs.
> - Heating: supply set value from a three-point curve, 58 / 41 / 20 °C at -20 / 0 / +20 °C outdoor, cut to
>   18...70 °C. PI on TE2A, band 40 K, integral 60 s, to TV2. Summer stop above 18 °C outdoor for one hour,
>   back below 16 °C at once (reset dominant). P2 runs while heating is enabled and not in summer stop.
>   Alarm when TE2A is above 80 or below 8 °C for 600 s.
> - Pump faults from the motor protection: P1 fault is an alarm only (hot water still flows through the exchanger
>   when a tap opens, so TV1 keeps controlling). P2 fault is an alarm and closes TV2 to 0 %.
> - A common alarm that ORs every fault. Set values as named constants in the program.
>
> **Plant model**: a second small program in which the temperatures react to valves and pumps (first order is
> fine), so the loops have something to control. Not calibrated, just plausible.
>
> **Graphic**: a TGML page drawn in the layout of the substation drawing: exchangers, the two valves, pumps where
> the drawing has them (P1 on the hot water circulation, P2 on the heating return), live temperatures and valve
> positions, the set values, alarm lamps. Buttons to step the outdoor temperature and to trip each pump.
>
> **Check**: both programs compile and run, the loops settle at plausible values, an outdoor step made on the
> graphic reaches the controller, and both pump faults behave as above (pump red, alarm lit, TV2 to 0 % for P2
> only, recovery after reset). Screenshots of normal running and of a P2 trip.
>
> Stretch: publish the main values over MQTT to a broker on the same machine and make a FUXA view of them.
>
> Keep everything as Python generators next to the output files, and tell me plainly what you did not test.

## What the prompt alone did not produce

- The first build got its description of operation from a document written for another controller family (an
  Ouman Ouflex version of the same example). An agent built the first EBO version (program, plant model, graphic)
  from that document in 18 min 39 s; the pump faults were not in it and were added afterwards.
- On review by an engineer: the pumps were moved to where the reference drawing has them, and the two pump fault
  alarms with their different consequences (P1 alarm only, P2 closes TV2) were added by hand-written instruction.
- Block-set differences had to be worked out: the PID is EBO's PIDA (gain = 100 / proportional band, a disabled
  loop forced to 0 %), SR made reset dominant by gating, and block parameters (filter time, delays, curve points)
  cannot be wired, so they became named constants instead of adjustable set value blocks.
- The plant model's numbers were chosen by the builder; they are a teaching model, not a calibrated one.
- Not exercised, though in the program: sensor faults, temperature limit alarms, summer stop.
