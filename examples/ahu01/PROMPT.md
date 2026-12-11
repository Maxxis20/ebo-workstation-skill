# AHU01: the prompt that reproduces it

What a user with the public `ebo-workstation` skill installed would give their agent to get this example, or one
close to it: a complete air handling unit with a plant simulation, an animated graphic, trends and a dashboard.

Skill version: `ebo-workstation` has no version number. This prompt fits the skill as of 2026-12-03 (its last
change); the example was built on 2026-11-22 with the skill of that day. The builder also had a long description
of operation (`DESCRIPTION.md`, here) and a plant model fitted to trend data of a real unit (not included).

## Short

> Here is the description of operation of an air handling unit (DESCRIPTION.md). Build it in EBO with the skill:
> the controller program with hierarchical blocks and alarm blocks, a plant simulation so it runs closed loop on
> /Server 1, an operator graphic with moving fans and air, trend logs and a dashboard, all bindings by script.
> One deploy script for the lot, then tell me the settled values you see.

## Full

> Build the air handling unit in DESCRIPTION.md in EcoStruxure Building Operation 7.1 on /Server 1, folder AHU01.
> Supply and extract fan, rotary heat recovery, heating coil with pump P1, cooling coil, three filters, freeze and
> frost protection, night cooling and night heating. Everything from Python generators, loaded by script.
>
> **Program**: one Function Block program, function groups as hierarchical blocks (fan control used twice,
> filter alarm three times). The numbers that matter:
> - Start: extract fan after 30 s, supply fan after 60 s, duct pressure setpoints 80 / 60 Pa. At or below 9 °C
>   outdoors the start loads the heating valve with 75 % and holds heat recovery at 100 % for 20 minutes.
> - Supply setpoint from the extract temperature: 21.5 °C at 18 °C extract down to 16 °C at 23 °C.
> - One PID per stage, one in control at a time: heat recovery, cooling coil as heater (when its water is warm),
>   heating coil. A stage is released after the one before has been at 100 % for 30 s, handed back after 30 s
>   at 0 %. Cooling season: cooling recovery when the extract air is 2 K cooler than outdoors, then the cooling
>   valve. No split ranges.
> - Season by yesterday's mean outdoor temperature (cooling from 11 °C, heating from 9 °C), or forced.
> - Freeze at 6 °C on coil return water or supply air, fire, emergency stop, pump fault and fire risk temperatures
>   stop the unit and latch until Reset. Coil return water kept at 10 °C or more. P1 stops only when outdoor
>   sensor, intake air and return water all say warm; a faulty sensor keeps it running.
> - 33 alarm blocks in classes A (stops the unit), B (fault), C (service). Two weekly schedules (day, night).
>
> **Simulation**: a second program with the plant (temperatures, fan speeds to pressure and flow, coils, rotor,
> frost) and a TEST module with outdoor temperature, season and fault switches.
>
> **Graphic**: two ducts in plant order, extract on top right to left, supply below left to right, rotor across
> both, coil water side as a shunt group with valve and pump. Fans turn, air drifts as streaks only when it moves,
> water marks run only where the valve or pump makes flow, air colours change with the season. Info box per
> component, operator setpoints clickable, one lamp per alarm, a yellow test bench panel. No clip-art.
>
> **Also**: 20 trend logs, three trend charts and a WebStation dashboard; every binding written by file; one
> `deploy.sh`. Stretch: publish the signals over MQTT to a broker on the same machine with a FUXA view, and
> prepare the same program offline in a SpaceLogic MP-C-36A with its I/O on terminals.
>
> Check on the server: heating season at -5 °C and cooling season at 30 °C must settle on setpoint; report the
> values. List every deviation from the description and what was not verified.

## What the prompt alone did not produce

- The input was not a prompt but a 1000-line description of operation and a plant model fitted to real trend
  data. A stranger gets the program from `DESCRIPTION.md`; a simulation of equal fidelity needs such data.
- Several review rounds by hand: split-range heating was replaced by one PID per stage with stage latches;
  binary stand-ins by real weekly schedules; setpoints changed after review (80 / 60 Pa,
  temperature setpoints 1 K lower, pre-heat valve 75 %); the pump stop rule with three sensors was added.
- The graphic went through rounds of taste: straight vertical pipes, air as drifting streaks, swept-blade fans,
  a side-view rotor, counterflow coil piping as a shunt group, season colours, water marks tied to the valve.
- The MQTT data groups first came from the WorkStation dialog, which picked wrong rows (32 of 92 right); the
  import-file route replaced it.
- `P1_Ex_Day` (weekday of the pump exercise) is a guess: the weekday numbering was not found offline; check it.
- The functional description (HTML) was checked against the program by hand.
- Not verified: download to a device, live I/O, alarm objects in the alarm list, most rows of the test plan in
  `PROGRAM_NOTES.md`.
