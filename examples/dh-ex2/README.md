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
| 10 cycles, TE1 | 40 % (shut, as meant), then up to 17 % too far open | 74 s | 30 K |
| 10 cycles, TE2A | 24 % (shut, as meant) | 183 s | 5 K |
| 10 cycles, P2 fault contact | 24 % (shut, as meant) | 183 to 203 s | 5 to 7 K |

Offline with the example's plant model (`wrong_state.py`, table `wrong-state.txt`), with both assumptions about what the block PIDA
remembers while it is forced to 0 %. The alarm for a pump fault still comes at once, the one for a sensor fault after the 5 s; the server record below does not show that sensor
alarm (one row in 10 s, no row fell into the few seconds it stood), only the valve that the fault shuts. A wrong value INSIDE the sensor range still reaches the controller.

**Repaired (2026-12-30): a not-a-number reading counted as good.** The range check was written `A<-20|A>120`, which is false for not-a-number, so such a value was kept as the last good reading; offline ONE of them from TE1 or TE2A took the output of the controller away
until `DHW_ENABLE` or `HEAT_ENABLE` went to 0 and back, and ONE from the outdoor sensor TE2B shut the heating valve for the whole 30 min looked at, the supply 20 K too cold (second table of `wrong-state.txt`). Now it is `!((A>=-20)&(A<=120))`, and such a reading is a sensor fault like any other out of range. Checked offline for 1, 2 and 10 cycles (`wrong_state.py`, `wrong-state.txt`), not on a server.
That comparisons with not-a-number are false on a server was measured with `LN(-1)` (7.1.1); whether a sensor or a binding ever delivers one is not measured.

**Known fault, by reading from the measured rule, not run (2026-12-30): the minimum and maximum columns of the set value table in `DESCRIPTION.md` are not enforced by the program.** The program takes any value. A server gives `X/0` = `X`
(7.1.1, measured), so a proportional band (`DHW_PID_P`, `HEAT_PID_P`) of 0 gives a gain of 100 % per kelvin: the valve goes practically open and shut. What an integral time (`DHW_PID_I`, `HEAT_PID_I`) of 0 does inside the block PIDA was
not measured. *What to do today:* set none of the four to 0, and stay inside the table.

**Repaired (2027-01-01), offline: after a start the heating curve began at 0 °C outside.** The filter of the outdoor temperature (`TOUT_FILT_T`, 900 s) started at 0 and not at the reading: at -20 °C the heating set value was 16.7 K too low at the start and 6.2 K
too low after 15 min. Now the first 20 s, while the inputs come alive, pass the reading itself; then the filter begins at the middle one of the last three readings, is their running mean until the filter time is over, and a filter of `TOUT_FILT_T` after it. Offline the set value is within 0.1 K of the right one
from the 5th reading after these 20 s on, with one wrong reading of 40 K anywhere in the first ten too. After a whole minute of zeros it is 1.1 K off after 15 min (before: 6.6 K). Table: `../apartments/results/offline/outdoor-start.txt` (`outdoor_start.py` there). Not run on a server; the program compiles there.
While the sensor is lost the program goes on with the fallback 0 °C, as designed, and after it the filter needs its time again, as in the version before: after 5 min without the sensor at -15 °C the set value is 3.6 K too low and within 1.5 K after 13 min; after 12 h, in which it fell from 5 to -15 °C, 12.3 K and 32 min (same table).

On an Enterprise Server 7.1, 2027-01-01, 4 h in real time, this program and the one of 2026-11-22 (before the repair of the one bad sample; the version between the two did not run beside it), each beside its plant model, against an undisturbed copy
(`wrong-state-server-20270101.txt`, one row in 10 s, with the sha256 of both programs):

| Wrong for | This program, valve and temperature | The program of 2026-11-22 |
|---|---|---|
| 1 or 2 cycles, TE1 (-50 or 150 °C) | 0.0 %, 0.0 K | valve shut (39.5 % too far), more than 1 % off for 90 s, water 24 K too cold |
| 1 or 2 cycles, TE2A (-50 or 150 °C) or P2 contact | 0.0 %, 0.0 K | valve shut (24 % too far), 130 to 140 s, supply 5 K too cold |
| 10 cycles, TE1 | valve shut as meant, 80 s, 26 K too cold | 100 s, 36 K |
| 10 cycles, TE2A or P2 contact | valve shut as meant, 130 s, 5.3 to 5.7 K too cold | 170 s, 7.5 K |

A first run on 2026-12-28 (`wrong-state-server.txt`), with the program before the change for not-a-number, gives the same picture: 0.0 % in the same ten rows, the other valve figures within 2 %,
the temperatures within 2.1 K.
The column F (sensor fault shown) is 0 for this program in the ten-cycle rows of TE1 and TE2A and 1 for the older one: this program shows the fault from the 5th wrong second (offline: in seconds 5 to 10), and the rows of the trace fell 3 and 13 s after the event, in the first run 2 and 12 s. The older one shows it at once.

**Known property: a controller starts from ONE reading.** When the heating is switched on and exactly the reading at
that moment is 10 K too high, TV2 is up to 25 % off, more than 1 % for up to 171 s, and the supply up to 5.6 K. That holds
if the block PIDA takes the measured value into its memory while it is forced to 0 %; if it does not, it is 3.7 %, 27 s
and 2.9 K. On the server it behaves like the second: one cycle at 150 °C, with the controller forced to 0 %, is not followed by an opening of the valve, which the first would give (+64 %). Hot water: up to 16 %, 42 s, 6.7 K. Offline in the interpreter with the
example's plant model, not on a server (`../confroom/wrong_start.py`, table `../confroom/results/wrong-start.txt`).

![The operator graphic in WorkStation, live values](hmi-normal.png)

| File | What |
|---|---|
| `make_program.py` → `DH-ex2.aut` | The controller: 78 function blocks, 100 wires, modules OUTDOOR, TC1_DHW, TC2_HEAT, ALARM |
| `make_sim.py` → `DH-ex2-SIM.aut` | A small plant model (18 blocks) so the loops have something to control |
| `make_hmi.py` → `DH-ex2-HMI.tgml` | Operator graphic, 113 elements, 27 bound points, buttons to step the outdoor temperature and to trip a pump |
| `make_fuxa.py` → `DH-ex2.fuxa.json` | FUXA view of the main values over MQTT |
| `wrong-state-server-20270101.txt` | The same on a server, beside the program of 2026-11-22 |
| `wrong-state-server.txt` | The first server run, 2026-12-28, program before the change for not-a-number |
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
