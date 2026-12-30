# DH-ex2: district heating substation, worked example

Prompt to reproduce this with the skill: [PROMPT.md](PROMPT.md)

Domestic hot water and heating, one control valve and one pump each, after example connection 2 of Finnish
Energy's publication K1/2013 (District heating of buildings, regulations and guidelines). An AI agent wrote the
first version with this skill from `DESCRIPTION.md` alone, in 18 minutes 39 seconds. Afterwards, on the
engineer's review: pumps drawn where the K1 drawing has them, and pump fault alarms added.

**Repaired (2026-12-27), measured on a server (2026-12-28): one bad sample switched a controller off.** Before, one cycle of 1 s
with TE1 or TE2A out of range, or with the fault contact of P2 made, forced the controller to 0 % and took its integral away: hot
water 40 to 60 % off for 83 to 110 s, heating 24 to 76 % off for 184 to 310 s. Now the controller gets the last good reading at once
(`TE1_GOOD`, `TE2A_GOOD`), and the fault, or the P2 contact, closes the valve only after `SENS_DLY` = 5 s. Beside an undisturbed twin,
at -5 °C outdoors:

| Wrong for | Valve off by, at most | More than 1 % off for | Temperature off by, at most |
|---|---|---|---|
| 1 or 2 cycles (all three inputs) | 0.0 % | 0 s | 0.0 K |
| 10 cycles, TE1 | 40 % (shut, as meant) | 79 s | 28 K |
| 10 cycles, TE2A | 24 % (shut, as meant) | 184 s | 5 K |
| 10 cycles, P2 fault contact | 24 % (shut, as meant) | 184 to 209 s | 5 to 7 K |

Offline with the example's plant model (`wrong_state.py`, table `wrong-state.txt`), with both assumptions about what the block PIDA
remembers while it is forced to 0 %. The alarm for a pump fault still comes at once, the one for a sensor fault after the 5 s; the server record below does not show that sensor
alarm (one row in 10 s, no row fell into the few seconds it stood), only the valve that the fault shuts. A wrong value INSIDE the sensor range still reaches the controller.

**Known fault, by reading: a not-a-number reading counts as good.** The range check is written `A<-20|A>120`, which is false for not-a-number, so such a value would be kept as the last good reading. The mechanism was measured on a server (7.1.1, 2026-12-30) with `LN(-1)`, which gives not-a-number there: a range check in this form lets it pass, `!((A>=lo)&(A<=hi))` catches it, and a memory it enters once stays spoiled. Whether a sensor or a binding ever delivers such a value is not measured. Offline in the interpreter ONE such reading of TE1 or TE2A takes the output of that controller away for good; `DHW_ENABLE` or `HEAT_ENABLE` at 0 for a few seconds and back to 1 clears it. The right form is `!((A>=-20)&(A<=120))`; not changed yet.

**Known fault, by reading from the measured rule, not run (2026-12-30): the minimum and maximum columns of the set value table in `DESCRIPTION.md` are not enforced by the program.** The program takes any value. A server gives `X/0` = `X`
(7.1.1, measured), so a proportional band (`DHW_PID_P`, `HEAT_PID_P`) of 0 gives a gain of 100 % per kelvin: the valve goes practically open and shut. What an integral time (`DHW_PID_I`, `HEAT_PID_I`) of 0 does inside the block PIDA was
not measured. *What to do today:* set none of the four to 0, and stay inside the table.

**Known fault, found 2026-12-30, offline, not repaired: after a start the heating curve begins at 0 °C outside.** The outdoor temperature goes through a filter (`TOUT_FILT_T`, 900 s) that starts at 0 and not at the
reading. Offline in the interpreter, heating set value `HEAT_SP`: at -20 °C outside 41 °C at the start instead of 58, 51.7 after 15 min (6 K too low), 55.7 after 30 min, 57.7 after 1 h; at +10 °C it is 41 instead of 30.5,
34.4 after 15 min. That the filter block starts at 0 on a server too was not measured. *What to do today* (by reading, not tried): after a start set `TOUT_FILT_T` to its minimum of 10 s for a minute, then back to 900.

On an Enterprise Server 7.1, 4 h in real time, this program and the one before, each beside its plant model, against an undisturbed copy (`wrong-state-server.txt`, one row in 10 s; the record carries
the date but no fingerprint of the program that ran; the program has not been changed since):

| Wrong for | This program, valve and temperature | The one before |
|---|---|---|
| 1 or 2 cycles, TE1 (-50 or 150 °C) | 0.0 %, 0.0 K | valve shut (39 % too far), more than 1 % off for 90 s, water 22 K too cold |
| 1 or 2 cycles, TE2A (-50 or 150 °C) or P2 contact | 0.0 %, 0.0 K | valve shut (24 % too far), 140 s, supply 4.9 K too cold |
| 10 cycles, TE1 | valve shut as meant, 80 s, 27 K too cold | 100 s, 36 K |
| 10 cycles, TE2A or P2 contact | valve shut as meant, 130 s, 5.2 to 5.7 K too cold | 170 s, 7.6 K |

**Known property: a controller starts from ONE reading.** When the heating is switched on and exactly the reading at
that moment is 10 K too high, TV2 is up to 25 % off, more than 1 % for up to 173 s, and the supply up to 5.6 K. That holds
if the block PIDA takes the measured value into its memory while it is forced to 0 %; if it does not, it is 3.5 %, 26 s
and 2.8 K. On the server it behaves like the second: one cycle at 150 °C, with the controller forced to 0 %, is not followed by an opening of the valve, which the first would give (+64 %). Hot water: up to 17 %, 42 s, 5.9 K. Offline in the interpreter with the
example's plant model, not on a server (`../confroom/wrong_start.py`, table `../confroom/results/wrong-start.txt`).

![The operator graphic in WorkStation, live values](hmi-normal.png)

| File | What |
|---|---|
| `make_program.py` → `DH-ex2.aut` | The controller: 69 function blocks, 85 wires, modules OUTDOOR, TC1_DHW, TC2_HEAT, ALARM |
| `make_sim.py` → `DH-ex2-SIM.aut` | A small plant model (18 blocks) so the loops have something to control |
| `make_hmi.py` → `DH-ex2-HMI.tgml` | Operator graphic, 113 elements, 27 bound points, buttons to step the outdoor temperature and to trip a pump |
| `make_fuxa.py` → `DH-ex2.fuxa.json` | FUXA view of the main values over MQTT |
| `wrong-state-server.txt` | The same on a server, beside the program before the repair |
| `wrong_state.py` → `wrong-state.txt` | Offline check: one input wrong for 1, 2 or 10 cycles, beside a twin (repair above) |
| `points.py` | Bindings between the three objects and the MQTT point list |

## What it does

- **TC1, hot water**: TV1 keeps TE1 at the set value. P1 is the circulation pump.
- **TC2, heating**: TV2 keeps the supply temperature TE2A on a curve from the outdoor temperature. P2 is the
  network pump on the return. Summer stop by outdoor temperature.
- **Alarms** (HS): sensor faults, temperature limits, and pump faults from the motor protection.
  - P1 fault: alarm only. Hot water still flows through the exchanger when someone opens a tap, so TV1 keeps
    controlling.
  - P2 fault: alarm, and TV2 closes to 0 %. Without flow on the heating side an open valve would only send
    district heat back unused.

![P2 tripped: pump red, alarm lit, TV2 at 0 %](hmi-pump-fault.png)

## Load it

Set-up from the main README done, `E` = `scripts/ebo.sh`, run from this folder:

```bash
python3 make_program.py && python3 make_sim.py && python3 make_hmi.py
$E logon
$E put DH-ex2.aut 'C:\agentwork\ebo\DH-ex2.aut'; $E put DH-ex2-SIM.aut 'C:\agentwork\ebo\DH-ex2-SIM.aut'
$E run "Fb-Load '/Server 1' 'DH-ex2' 'C:\agentwork\ebo\DH-ex2.aut'; Fb-Load '/Server 1' 'DH-ex2-SIM' 'C:\agentwork\ebo\DH-ex2-SIM.aut'" 300
$E run "$(python3 points.py bind-prog)" 300
$E put DH-ex2-HMI.tgml 'C:\agentwork\ebo\DH-ex2-HMI.tgml'
$E run "Gfx-Load '/Server 1' 'DH-ex2-HMI' 'C:\\agentwork\\ebo\\DH-ex2-HMI.tgml'" 200
$E run "$(python3 points.py bind-hmi)" 500
$E run "Ws-Open '/Server 1/DH-ex2-HMI'" 60; $E shot hmi.png
# MQTT and FUXA, if Mosquitto and FUXA run on the same machine:
$E run "$(python3 points.py mqtt)" 560
python3 make_fuxa.py && $E fuxa DH-ex2.fuxa.json
```

The `.aut` and `.tgml` files can also be imported by hand: Function Block editor `File > Import...`, Graphics
Editor source view.

## Checked and not checked

Checked on a running server: both programs compile and run, the loops settle at plausible values, the graphic
shows live values, an outdoor temperature step made on the graphic reaches the controller, and both pump faults
behave as described above (pump red, alarm, TV2 to 0 % for P2 only, recovery after reset).

Sensors out of range and the pump contact for 1, 2 and 10 cycles: see the repair above.

Not checked on a server: temperature limit alarms, summer stop. They are in the program; nobody has exercised
them. The plant model is a teaching model, not calibrated. An example to learn from, not a design to commission.

`DESCRIPTION.md` was written for an Ouman Ouflex version of the same example and is kept as the agent got it.
File names it mentions (`plan.json`, `make_plan.py`, `layout.json`, `examples/dh2`) belong to that project and
are not here, and it does not yet describe the pump faults.
