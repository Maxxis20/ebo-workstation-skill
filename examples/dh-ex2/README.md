# DH-ex2: district heating substation, worked example

Prompt to reproduce this with the skill: [PROMPT.md](PROMPT.md)

Domestic hot water and heating, one control valve and one pump each, after example connection 2 of Finnish
Energy's publication K1/2013 (District heating of buildings, regulations and guidelines). An AI agent wrote the
first version with this skill from `DESCRIPTION.md` alone, in 18 minutes 39 seconds. Afterwards, on the
engineer's review: pumps drawn where the K1 drawing has them, and pump fault alarms added.

**Known fault (found 2026-12-27): one sample out of range switches a controller off and takes its integral away.**
`TE1_FAULT` and `TE2A_FAULT` are bare range checks, and `P2_FAULT` is the bare fault contact. One wrong cycle of 1 s
forces the controller to 0 %, and it has to build its output up again from there. Beside an undisturbed twin, at
-5 °C outdoors:

| One wrong cycle | Valve off by, at most | More than 1 % off for | Temperature off by, at most |
|---|---|---|---|
| TE1 (hot water) | 40 to 60 % | 83 to 110 s | 9 to 15 K |
| TE2A (heating) | 24 to 76 % | 184 to 310 s | 5 to 12 K |
| P2 fault contact | 24 % | 184 s | 5 K |

The ranges hold the wrong values -50 and 150 °C and two assumptions about the block PIDA: whether it still takes the
measured value into its memory while it is forced to 0 %. If it does, a wrong HIGH value drives the valve to 100 %
afterwards. Measured offline with the example's plant model (`wrong_state.py`, table `wrong-state.txt`), **not on a
server**. Until it is repaired, do not copy this enable into a plant. The repair, not made and not tested yet: the
controller runs on the last good value from the first bad sample, and the fault and the 0 % come only after a delay.

**Known property: a controller starts from ONE reading.** When the heating is switched on and exactly the reading at
that moment is 10 K too high, TV2 is up to 25 % off, more than 1 % for up to 173 s, and the supply up to 5.6 K. That holds
if the block PIDA takes the measured value into its memory while it is forced to 0 %; if it does not, it is 3.5 %, 26 s
and 2.8 K. What PIDA does inside is not known. Hot water: up to 17 %, 42 s, 5.9 K. Offline in the interpreter with the
example's plant model, not on a server (`../confroom/wrong_start.py`, table `../confroom/results/wrong-start.txt`).

![The operator graphic in WorkStation, live values](hmi-normal.png)

| File | What |
|---|---|
| `make_program.py` → `DH-ex2.aut` | The controller: 62 function blocks, 76 wires, modules OUTDOOR, TC1_DHW, TC2_HEAT, ALARM |
| `make_sim.py` → `DH-ex2-SIM.aut` | A small plant model (18 blocks) so the loops have something to control |
| `make_hmi.py` → `DH-ex2-HMI.tgml` | Operator graphic, 113 elements, 27 bound points, buttons to step the outdoor temperature and to trip a pump |
| `make_fuxa.py` → `DH-ex2.fuxa.json` | FUXA view of the main values over MQTT |
| `wrong_state.py` → `wrong-state.txt` | Offline check: one input wrong for 1, 2 or 10 cycles, beside a twin (known fault above) |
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

Not checked on a server: sensor faults (offline they show the known fault above), temperature limit alarms, summer stop. They are in the program; nobody has exercised
them. The plant model is a teaching model, not calibrated. An example to learn from, not a design to commission.

`DESCRIPTION.md` was written for an Ouman Ouflex version of the same example and is kept as the agent got it.
File names it mentions (`plan.json`, `make_plan.py`, `layout.json`, `examples/dh2`) belong to that project and
are not here, and it does not yet describe the pump faults.
