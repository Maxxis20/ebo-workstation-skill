# Fan sequence: the prompt that reproduces it

What a user with the public `ebo-workstation` skill installed would give their agent to get this example, or one
close to it: a start / stop step chain for one fan with a shut-off damper, with supervision, sequence alarms, a
trip, a steps panel on the graphic and scripted tests.

Skill version: `ebo-workstation` has no version number. This prompt fits the skill as of 2026-12-03 (its last
change); the example was built on 2026-11-26 with the skill of that day.

## Short

> Build a start / stop step chain in EBO for a fan with a shut-off damper: open damper, start fan, run, stop fan,
> run-on and close damper. Each step has requirements, a settle time and a supervision time; a requirement not met
> in time gives a sequence alarm and an ordered stop. Simulate the feedbacks, make a graphic that lists every step
> with its live status, and test it by script.

## Full

> On an Enterprise Server alone (/Server 1, no controller, no I/O), with the ebo-workstation skill, build a step
> chain for one fan and its shut-off damper as a Function Block program. Keep the step table in one Python file
> that the program, the graphic and the tests all read:
>
> | Step | Does | Requirements | Settle | Supervision |
> |---|---|---|---|---|
> | 1 Damper open | opens the damper | open end switch | 2 s | 20 s |
> | 2 Fan start | starts the fan | running feedback; duct pressure 50 Pa or more | 3 s | 20 s |
> | 3 Run | fan runs | running feedback; damper open (watched all the time) | - | 5 s |
> | 4 Fan stop | stops the fan | feedback off; duct pressure below 20 Pa | 2 s | 30 s |
> | 5 Run-on | waits 10 s, closes the damper | run-on passed; closed end switch | 1 s | 40 s |
>
> - Start with mode On, or Auto with a demand. Requirements are checked in order; show which one is checked now.
> - A requirement not met within the supervision time: sequence alarm (class B) that keeps the step and the
>   requirement, an alarm object per step and requirement whose text names both, jump to step 4, ordered stop.
>   A new start needs Reset. Demand off: jump to step 4.
> - Emergency stop (class A): step 0 at once, commands drop in the same cycle (interlock in the commands, not
>   through the chain), held until Reset with the stop released.
> - Store each step's duration when it is left, cleared at a new start.
> - Simulate damper stroke, fan feedback and duct pressure inside the program, with fault switches.
>
> **Graphic**: header with state, active step, step time, mode, Reset, emergency stop; the plant (damper, fan);
> test switches; a steps list with every step and requirement live (checking / OK / NOT MET, "done in 6.0 s"),
> the failed one in red. An Alarm View of the example's alarms.
>
> **Tests** by script, commands and trace over MQTT, results as timeline files and screenshots cropped to the
> graphic and the alarm list: t1 normal start and stop, t2 damper not open in time, t3 fan feedback lost in Run,
> t4 emergency stop in Run. Each with a pass condition; write the results down. Stretch: an animated GIF of the
> screenshots for the README.

## What the prompt alone did not produce

- A review round fixed: screenshots cropped to the graphic, the alarm list captured active and after Reset, and
  alarm texts that were empty on the server (a single quote inside the `.aut` string; the skill now refuses it).
- The blinking alarm lamp never showed lit in a screenshot (the capture lands in the dark half of the blink);
  plain lamps were used instead.
- WorkStation logs off after 5 idle minutes and closes the graphic: the test script logs on and opens the
  graphic before each test. The Alarm View object was added by the deploy script after review.
- The chain is a Function Block program (expressions closed through one-cycle delays), not a Script program:
  the Script route cannot yet be loaded and checked by script. Say so if you ask for Script.
- The GIF came afterwards, as a separate step after the review.
- Not tried: a real controller with I/O, acknowledging the alarms.
