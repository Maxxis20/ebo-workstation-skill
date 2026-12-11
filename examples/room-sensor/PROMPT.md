# Room sensor faceplate: the prompt that reproduces it

What a user with the public `ebo-workstation` skill installed would give their agent to get this example, or one
close to it: one faceplate drawing for a room sensor, used as a page of its own and as a click-open box on
another graphic, plus a small program that tells how old the last reading is.

Skill version: `ebo-workstation` has no version number. This prompt fits the skill as of 2026-12-03 (its last
change); the example was built on 2026-11-23 with the skill of that day.

## Short

> Make a faceplate for a room sensor (temperature, humidity, battery) in EBO: a page of its own, and the same
> drawing as a box that opens when I click a room sensor on the AHU01 graphic. Show how many minutes ago the
> sensor last gave a new value, with a lamp that goes red when it is too old.

## Full

> I have a room sensor on /Server 1 (temperature, humidity, battery voltage in mV) that is polled and carries no
> time stamp. With the ebo-workstation skill:
>
> **One drawing, used twice.** Write the faceplate once as a Python function and use it:
> 1. As a TGML page of its own for one sensor (`Room 101`): temperature large, with a thermometer whose colour
>    runs from blue at 20 °C and below through green to red at 25 °C and above; humidity with a bar; battery
>    voltage with a low lamp (low below 3300 mV); "Last new value: n min ago" with a lamp, green while fresh,
>    red when stale.
> 2. As a click-open box on the AHU01 graphic, at each of its three room sensors (a small marker on the drawing):
>    live temperature, the room mean, sensor fault, alarm lamp.
>
> **Age program.** A small Function Block program `SensorAge` with three inputs V1..V3 bound to the sensor's
> values: minutes since any of them last changed (`Age_Min`) and `Stale` after 30 minutes. Cycle 1 s.
>
> **Load and bind** both by script on /Server 1, with the bindings in a file, and send me a screenshot of the page
> with live values and one of the open box on the AHU01 graphic. Rows of the faceplate appear only for the values
> that exist, so the same drawing fits sensors without humidity or battery.
>
> Tell me what "age" really measures here and where it can be wrong.

## What the prompt alone did not produce

- The example was made alongside the AHU01 graphic, not from a prompt of its own; the AHU01 example has to be
  there for the click-open box (use `../ahu01`).
- The colour limits (20 / 25 °C) and the battery low limit (3300 mV) were the builder's choice for one real
  sensor; the public copy is generated with neutral names (`Room 101`, `Temperature`, `Humidity`, `Battery`).
- The age is "last change", not "last report": a reading that repeats all three numbers exactly does not reset
  it. The fix (bind V1 to a counter that changes with every report) was found later, in the `lora-mqtt`
  example, and is not part of this one.
- The `popup()`, `thermometer()` and `level_lamp()` drawing helpers were added to the skill's `tgml.py` while
  building this; with the current skill they exist already.
- Not done: an alarm object on `Stale` (see `lora-mqtt`, `make_alarm.py`), trend logs of the sensor.
