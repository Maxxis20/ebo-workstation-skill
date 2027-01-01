---
name: ebo-workstation
description: Drive Schneider EcoStruxure Building Operation (EBO 7.1 WorkStation, Enterprise Server, the Function Block editor / Menta) on the Windows machine it is installed on, without hand clicking - create Function Block programs, load their logic from a generated .aut text file, save, read live values back, build and bind graphics, publish values over MQTT and take values from an MQTT broker (also LoRaWAN sensors through a ChirpStack-format network server); also EBO servers run as containers (Enterprise Server, Edge Server) and bindings between two servers. Use when the task is to build, change, inspect or verify an EBO Function Block program or graphic, to read an EBO export xml, or when the user mentions Schneider EBO, EcoStruxure Building Operation, WorkStation, Enterprise Server, SmartX, AS-P, Edge Server, EBO-Servers containers, Menta or .aut files.
---

# EBO WorkStation by script

Working (2026-11-22, EBO 7.1.1): a Function Block program described in Python becomes a `.aut` text file with a
clean right-angle layout, is created on the Enterprise Server, imported in the Function Block editor, compiled,
and checked from an export, all by script. Also by script: bindings between objects, and a graphic (HMI)
generated from Python, loaded and bound. Values go out over MQTT too (EBO MQTT client, Mosquitto and FUXA on
the same machine): findings, section MQTT. And values come in from a broker (works, 2026-11-24): MQTT clients that
subscribe and map a JSON message to server values by JSON pointers, also the one-message-many-values uplinks of a
LoRaWAN network server in ChirpStack format, with units, staleness and a stale alarm: findings, section "MQTT
subscription", `objects.py` `mqtt_subscriber()` / `value(..., unit=, foreign=)`, `examples/lora-mqtt/`.

Read `reference/findings.md` before touching WorkStation: what the machine needs, the rules (one command at a
time, the driver owns keyboard and mouse while it runs), what each driver function does, the `.aut` format with its traps (pin numbers, wire
point offset), and what is still open.

## First use on a machine

Run `$E check` before anything else, and again whenever something basic fails. It prints one line per
requirement. Fix every TODO yourself where you can (`$E setup` makes the work folder and copies the block
catalogue from the user's own installation; `$E logon` starts WorkStation and logs on). Ask the user only for
what needs their hands: typing the password into the box that `logon` opens, switching Classic Mode on, starting
a stopped service, installing something. Tell them exactly what to do and wait. Also tell them, once, to keep
their hands off keyboard and mouse while a driver command runs.

## Usual sequence

```bash
E=<folder of this skill>/scripts/ebo.sh                  # run in a bash on the EBO machine itself (Git Bash)
python3 make_program.py                                   # uses scripts/aut.py, writes X.aut (+ expected.json)
$E put X.aut 'C:\agentwork\ebo\X.aut'
$E run "Fb-Load '/Server 1' 'X' 'C:\agentwork\ebo\X.aut'" 150
$E run "Log (Ws-Export '/Server 1/X' 'C:\agentwork\ebo\X.xml')" 90
$E get 'C:\agentwork\ebo\X.xml' X.xml                    # then check it against Program.expected()
$E run "Gfx-Load '/Server 1' 'G' 'C:\\agentwork\\ebo\\G.tgml'" 200        # graphic from a .tgml (scripts/tgml.py)
$E run "Log (Ws-Bind '/Server 1/G' @(@('TE1','/Server 1/X/MOD/TE1')))" 300   # bind points by typed paths
$E run "Log (Ws-Import '/Server 1' 'C:\agentwork\ebo\objs.xml')" 120       # trend logs, alarms, values, charts from scripts/objects.py
$E run "Log (Ws-Export '/Server 1/X' 'C:\agentwork\ebo\X.xml' 'Special')" 90   # Special = with every binding
python3 <skill>/scripts/ebox.py unpack X.xml out/         # any export: program text, graphics, script source; also tree | binds | aut
$E shot out.png                                           # screenshot
$E run "Log (Mq-Client '/Server 1/IoT' 'Broker'); Log (Mq-Group '/Server 1/IoT/Broker' 'G' @(@(@('X','MOD'),'TE1')))" 240   # publish over MQTT (IoT Interface first: Ws-New '/Server 1' 'IoT Interface' 'IoT')
$E mqtt 12                                                # what the local broker receives
$E fuxa project.json                                      # FUXA project from scripts/fuxa.py into the local FUXA
```

Traps that cost a retry before (details in the findings): a PIDA / PIDP needs its own output wired back to TSg; a
reload of a program drops its own input bindings, so bind again after every `Fb-Load`; an export does not hold
computed public signals; a public constant cannot be used in an expression (`const(..., public=False)` can); an
import never replaces an object (delete first, or it arrives as `Name_2`); one `ebo.sh` call at a time.

Another server than the one on this machine (a server in a container, findings "Servers in containers"):
`EBO_SERVER=<address> $E logon`; a server nobody has logged on to yet: `EBO_SERVER=<address> $E firstlogon`; plain
`$E logon` goes back to localhost. Starting a container means accepting Schneider's EULA and needs licences: that
is the user's decision, ask first.

Two servers (an Edge / automation server below the Enterprise Server; findings, "An Edge Server below an Enterprise
Server"): bind on the side of the lower server. Going down, the lower server's input is bound to the Enterprise
Server's value by absolute path (`ebox.py bind` does that; a relative path above the lower server's root is dropped
silently and reads 0). Going up, do not let the Enterprise Server read the lower server's value (reads 0, no
error): make plain value points on the Enterprise Server (`objects.py value()`), bind the lower program's output
blocks (`<tag>_OUT`) to them with `Ws-Bind`, and read those points.

A real BACnet/IP controller (SpaceLogic RP-C / MP-C; findings, "A real field controller on a container server"):
the server needs the device network itself (a container on host or ipvlan networking, not published ports), then
Device Discovery, `Initialize ID`, the device object with `Ws-New`, and the discovered row dragged onto it
(`Drag`). A blue arrow on an object means Download / Upload to the device is still owed.

Things that need no clicking at all (findings, "What production programs showed" and "Objects from a file"):
alarms as ALARM blocks in the program (`p.alarm(...)`), constants bound in the program file
(`p.const(..., bind=)`), trend logs / alarms / server values / weekly schedules / trend charts from `objects.py`, and many bindings
at once: Special export, `ebox.py bind`, delete, `Ws-Import` (7 s instead of 5 s per point).

WorkStation logs off when idle (5 minutes for the built-in administrators): run `$E logon` first (starts it if
needed, logs on, harmless when already logged on). When it has to log on, a Windows credential box opens on the
screen for the user to fill in: tell them to look at the screen. **Never ask for the password in the chat and
never read it from anywhere yourself.** Classic Mode must be on (the driver switches it on when it finds it off).

To check a generated file without the server, start the editor alone and use `File > Open`, then
`Options > Simulate` (findings, "Started alone").

Control and test traps from the conference room floor (findings, "Conference room floor"): a loop whose valve can
be held by something after it (interlock, guard, fault position, manual) is written as a **PI in expressions with an integral
of its own** (`u = G*e + I`), not as a PIDA and not as a velocity form that starts from the final command: there one wrong reading or a
release rule that acts for one cycle overwrites the only memory, and in a slow room the loop never settles. The integral follows the
valve only for a named cause (manual, sensor fault, guard, interlock); release, opening rate and changeover wait act on the valve alone.
Prove a loop beside a plain PI law, also with a plant several times slower (findings; measured on the server, `examples/confroom/twin/`);
one sample of a
sensor check or a feedback never enables a controller or sets a latch: hold the last good value at once, declare the fault after a
delay (dh-ex2, apartments and ahu01 had this fault); a range check is written
`!((A>=lo)&(A<=hi))` so not-a-number counts as bad, and its range must exclude 0 when a dead or not-yet-live
binding reads 0, and the program holds its valves at 0 for its first 20 s (after a server restart every linked
input reads 0 for some seconds: test a restart, not only a deploy); an alarm object stays in state 3 (reset, not acknowledged) after its cause is gone, so "active"
is state 1 or 2. An MQTT test trace lags its cause, can hold a value unchanged for a minute or more, and grows
without end: read it with `Get-Content -Tail`, start a fresh one per test, judge each effect with its own wait,
and judge delays and ramps loosely against the real read interval. WorkStation can be found logged off (after hours alone, and after every `Fb-Check`): take a shot before the first `Ws-*` call and
`ebo.sh logon` if it shows the log-on page. Screenshots of pages with blinking alarm lamps: three shots, pick
one. When a test wait is running out, read the live values at once, and write every test wait against the
program's own hold times and a plant model that stays inside the sensor ranges.
Build a test trace from whole publish rounds: one Data Group of at most 60 points per MQTT client, not event driven,
interval 10 s (shorter published nothing), `PublishAllOnCOV`, the simulated clock in the group, a time stamp in the
value; all signals of one check in the same group (findings, "Heat pump plant on the bench").
For a trace pass `publish_all=True` to `mqtt_group()` in `objects.py`, which publishes by interval unless
`event_driven=True` is given. Both together put the whole group in the queue at every change of any point, and
the server drops what one client cannot send: refused for more than 10 points.

## Many graphics: no editor

The Graphics Editor is slow (60 to 160 s per start) and can come up blank. Without it: make each graphic empty
(`Ws-New '<folder>' 'Graphic' '<name>'`), take a Special export, then `python3 <skill>/scripts/ebox.py gfx
export.xml out.xml pages.json` (`{"Folder/Page": "Page.tgml"}`) writes every drawing and declares its binding points
from the drawing's `Bind` / `Link` names; `ebox.py bind` on the result, `Ws-Delete` the folder, `Ws-Import` (linked
pages in one file: deleting a page drops the links others hold to it). `fill_graphics()` copies the graphic type
skeleton `scripts/graphic_type.xml` and gives each filled graphic a new type name (under the empty type's old name a
page draws but shows no live value). Worked examples: `examples/firematrix`, `examples/heatpump`.

## Growing a copied set

A set of copies (rooms, apartments) grows without touching the existing ones: export the program that reads them
(Special), `Fb-Load` the regenerated one, carry its operator values over from the old export
(`examples/confroom/keep_values.py`: every PI with a Value in a module of the old export written into the
new), bind again, import only the new copy. `examples/confroom/deploy_add.sh` is the worked pattern. Write
long deploy scripts as numbered steps that can be restarted at a step (`RESUME_ROOM=1` style): the command channel can
time out in the middle, and a half-made object is deleted and made again.

## Files

- `scripts/aut.py`: Function Block program generator (blocks, constants, wires, layout, routing).
- `scripts/tgml.py`: graphic (HMI) generator: shapes, live values, state colours, click-to-change, movement (turning
  fan, marks running along a pipe, blinking lamp), symbols from SVG files, component files for the editor's library.
- `scripts/objects.py`: import file writer for objects without an editor: folders, trend logs, alarms, values, weekly
  schedules, charts, dashboards with gauges, live values, period charts and embedded graphics (shown in WebStation).
- `scripts/ebox.py`: export reader (object tree, bindings, unpack program text / graphics / script source,
  program text summary with HFBs), binding writer, and programs / graphics out of a server backup (`xbk`).
- `scripts/fuxa.py`: FUXA project generator (MQTT device, tags, a view with live numbers and lamps).
- `scripts/ebo.sh`, `scripts/win/cli.ps1`, `scripts/win/lib.ps1`, `scripts/win/ebo.ps1`: driver.
- `reference/MentaBlocks.xml`: the editor's block catalogue (pins, parameters). Not shipped: copy it from your
  own installation (findings, "The machine").
- `examples/blink.aut`: smallest program that imports, compiles and runs.
- `examples/dh-ex2/`: worked example (controller with four modules, plant model in closed loop, graphic, MQTT,
  FUXA view) with the commands to load it. Read it for the patterns; do not copy it when asked to design something
  from a description of your own.
- `examples/room-sensor/`: one room sensor faceplate drawn twice, as a page and as a click-open box with live
  values (`Graphic.popup`), a thermometer that changes colour with the value, and a small program for "minutes
  since the last new value" of a polled device.
- `examples/lora-mqtt/`: values of a LoRaWAN sensor from a ChirpStack-format broker into EBO (one MQTT client per
  value, device EUI as foreign address, units, uplink counter for staleness, stale alarm); `make.py` writes the
  import files.
- `examples/ahu01/`: larger worked example (air handling unit: hierarchical blocks, staged PID controllers, alarms,
  simulation, animated graphic with info boxes and season colours, schedules, dashboard, MP-C controller, MQTT /
  FUXA); `deploy.sh` there is the pattern for loading a whole set and binding it from one file.
- `examples/confroom/`: a floor of conference rooms: one room program (sensor checks, heating / cooling sequence
  as velocity PI, VAV airflow, alarms with delays) with its plant model, copied per room from `rooms.json`; a floor
  program (aggregates over good sensors, schedule, AHU request with run-on, duct pressure reset with rogue zones);
  a floor plan and one pop-up drawing for all rooms; scripted tests over an MQTT test lane; `deploy_add.sh` adds a
  room to a running floor (findings, "Conference room floor").
- `examples/fan-sequence/`: start / stop sequence as a step chain (fan and damper, five steps, requirements with
  settle and supervision times, sequence alarm naming step and requirement, trip, step durations), a steps list on
  the graphic, and four tests driven by MQTT with timelines and screenshots (findings, "Step chain").
- `examples/spot-price/`: a load run by the day-ahead electricity price from an MQTT bridge (price now, upcoming
  hours, cheapest N hours in a row).
- `examples/apartments/`: an apartment block: substation with room-compensated curve, DHW legionella watch, one
  apartment program copied per apartment, leak watch and water metering, block clock with time warp, tests.
- `examples/firematrix/`: fire mode, BMS side: smoke damper program with travel supervision (16 copies), a
  cause-and-effect matrix as data run by one generic engine, staged restart, damper test, drill, pages filled into
  one import file without the Graphics Editor (`ebox.fill_graphics`), live tests over MQTT. A demonstration, not a
  certified life-safety system.
- `examples/heatpump/`: hybrid heating plant: heat pump and tank program types, plant controller (lead / lag, hot
  water priority, degree-minutes, disinfection), price / PV / hour-guard program with a baseline copy, plant models on
  a time-warp clock, and a live test harness whose trace rows are single publish rounds (`benchlib.py`, `make_iot.py`).

The WorkStation automation API needs an SDK licence key; do not work around it.
