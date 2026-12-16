# Apartment block: the prompt that reproduces it

What a user with the public `ebo-workstation` skill installed would give their agent to get this example, or one
close to it: a 30-apartment block with a district heating substation whose curve is corrected by what the
apartments measure, a leak watch and water metering per apartment, roof extract fans, plant models, scripted tests
and an overview with an apartment pop-up.

Skill version: `ebo-workstation` has no version number; the example was built against the skill of 2026-12-09..12
and taught it the findings in the skill's `reference/findings.md`, section "Apartment block on the bench". Stage S1 runs on EBO 7.1; S2..S4 run on the example's
offline interpreter only (README, "State").

## Short

> In EBO, build an apartment block: 30 apartments (3 stairwells x 5 floors x 2) from a JSON file, each with a
> wireless temperature / humidity sensor and cold / hot water meters, a district heating substation with an
> outdoor curve that is shifted by the measured building temperature, DHW with legionella watch and weekly
> disinfection, and an extract fan per stairwell. One reusable program per apartment, leak detection, comfort
> alarms, plant models so it runs without I/O, scripted pass / fail tests, an overview page and a pop-up.

## Full

> On an Enterprise Server alone (no controllers), with the ebo-workstation skill, build an apartment block as
> Function Block programs generated from Python, everything driven by `apartments.json` (30 entries `A11`..`C52`:
> stair, floor, N / S side, area 35..80 m2, riser, top / end flags, occupants, sensor and meter bindings).
>
> - **One apartment program, the same file everywhere.** Sensor health from the report counter: stale after
>   45 min, missing after 6 h, out of range (5..40 degC, 5..100 %RH), flat for 6 h, battery < 20 %; a stale value
>   is shown but never used. Window open = a fall of more than 1.5 K within 20 min, held 60 min. In the heating
>   season only: too cold < 20 for 6 h, too warm > 25 for 6 h. Humidity: 7-day mean > 60 % or > 75 % for 24 h;
>   moisture excess (indoor - outdoor absolute humidity > 4 g/m3, 7-day mean). Water: litres per hour / day /
>   month that survive a restart and a meter swap. Leaks: running toilet (never a 15-min gap for 3 h), night flow
>   (> 5 l between 02 and 05 on 3 nights), burst (> 12 l/min for 30 min, or above 25 l/min for 5 min; a shower of 8..12 l/min or a bath fill of
>   15 l/min for 10 min is no burst), wet sensor.
>   Monthly figures (mean / min / max, hours below 20, above 25, above 60 %RH, availability, m3).
> - **Substation**: curve +20/20, +10/30, 0/41, -10/50, -20/59, -26/64 degC on the outdoor temperature filtered
>   2 h, PI 2 %/K, 60 s, high limit 75 latched (acting on the final valve command, over manual too), summer
>   shut-off on the 24 h mean (> 17 off, < 15 on) with a Monday exercise, primary return > 45 for 1 h. DHW 58 degC,
>   six riser returns, legionella alarm < 55 for 1 h / < 50 for 30 min, thermal disinfection Sunday 03:00 to 65
>   until every return is above 60 for 10 min (max 2 h) with a log. Water main (1 l pulses or a bus value) with
>   the lowest 15-min night flow.
> - **Room compensation**: building temperature = mean of the valid apartments within 2.5 K of their median
>   (window, stale and faulted ones out, at least 60 % valid); shift 3 K per K below 21.5, filtered 2 h, -6..+6,
>   at most 1 K/h; no fall while 3 or more apartments are below 20; a solar term when the south runs warmer.
> - **Fans**: duct pressure 120 / 70 at night / 160 at cooking hours, x0.8 below -15 and x0.6 below -25 degC with
>   2 K hysteresis, belt fault after 3 min.
> - **Plant models** in programs too, with fault switches: heavy apartments (0.2 MJ/K per m2, envelope 0.67 W/K
>   per m2 x1.3 for top / end apartments, radiators 0.73 W/K per m2 x a balancing factor 0.8..1.2), the substation
>   with valve dead time, six DHW risers each losing 2..4 K, meters with 3 % common use, leaks to inject (drip 3 l/h,
>   running toilet 6 l/h, burst 25 l/min, wet sensor), fans. Our server has no time warp: give the block its own clock with
>   one.
> - **Tests** by script over MQTT, each with a real pass / fail, lower and upper bound of every delay, restoring
>   what it changed: stale sensor, window, too cold, humidity, the leaks, the curve, summer and exercise, DHW and
>   disinfection, building mean with faulted apartments, shift rate and limit, the cold-apartment interlock, sun,
>   billing within 5 % over a month, ventilation, the monthly report as CSV.
> - **HMI**: a building elevation (three stairwells, tiles coloured by temperature, markers for humidity, leak,
>   stale, battery), a card with the building values and the shift, a ventilation strip; ONE apartment pop-up
>   shared by all 30, bound relative to the apartment. Show me two tile styles first.
> - Adding an apartment = one entry and a redeploy that keeps operator values and history. Generic ids only.
> - **Stages**, each ending in something verified (a builder short of time delivers the first ones working): S1 the
>   substation and ONE apartment with its tests; S2 the 30 copies, the plant model and the room compensation; S3
>   water and DHW; S4 ventilation; S5 the HMI.

## Pass limits

The limits each test is judged by (README test table, `test.py`, `results/`). Long hold delays may be shortened on
the live bench through their operator values (Missing 2 h, too cold / warm 1 h, RH peak 2 h, flat line 1 h,
primary return 30 min); the limits then follow the delay in force, and the full values are proven offline.

| # | Test | Passes when |
|---|---|---|
| A6 | `clock` | the block's clock = the server's local time (hour, date, weekday 1 = Monday); DST on / off, leap day, year change right; a new day / month only on a date change |
| 1 | `stale` | stale at age 45..46 min, missing at 6 h; while stale: value shown, not used (T_Use -99), no alarm; missing -> alarm; valid again within 11 min of the next report |
| 2 | `window` | a 2 K fall -> window flag within 20 min, off 59..61 min later, apartment left out meanwhile |
| 3 | `cold` | 19.5 degC: too cold between delay - 10 min and delay + 2 min; 25.5 the same for too warm; none with the heating off |
| 4 | `humid` | 2 h at 85 %: none; 65 %: 7-day alarm at the 7th midnight (-30 min .. +1 h), none before, moisture excess with it; 80 %: peak alarm after its delay (-10 .. +12 min) |
| 5 | `leaks` | 48 h normal use: no leak; toilet 6 l/h: running after 2 h 45..3 h 15; burst 25 l/min: 4..7 min; bath 15 l/min for 10 min: none; wet at once; drip: night rule on the 3rd night, never running |
| - | `meter` | meter swap: total never falls and counts on; battery 15 % -> low at the next report; stuck value -> flat fault at its delay -20 .. +20 min, clears |
| 6 | `curve` | -20 / 0 / +10 degC -> set value and supply 59 / 41 / 30 +-1 for 10 min; +5 K step settles within 600 s; a 3 s -40 degC spike moves the valve <= 2 %, no fault; manual 60 % -> auto without a jump; high limit trips, beats manual, latched, bumpless reset |
| A2 | `retn` | primary return 50 degC: alarm after its delay +-2 min; heating off: none |
| 7 | `summer` | 24 h mean 16: stays on; 20 -> summer, pump off, valve 0; Monday 10:00 exercise 5 min (valve 100 then 0), none on Tuesday; back on below 15 |
| 8 | `dhw` | riser 52 degC: alarm after 60..90 min; 48: high alarm after 30..45 min; disinfection passes with a log row; a stuck riser fails at 2 h (-2 .. +3 min) |
| 9 | `bldg_mean` | one window, one stale: 28 of 30 valid, building temperature within 0.2 K of the others' mean |
| A1 | `agg_fault` | a -40 degC sensor: 29 of 30, coldest / warmest / mean of the others; all silent: no value (-99), no compensation, alarm |
| 10 | `shift_rate` | all at 23.5: fall <= 1 K/h over any 30 min, stops at -6 K |
| 11 | `guard` | 3 apartments at 19.5: the shift never falls; 2: it falls |
| 12 | `solar` | 7 sunny days: solar term acts while the north side stays >= 21 |
| 13 | `bldg_leaks` | 7 days x 30 apartments normal: no leak alarm; injected leaks found within their limits |
| 14 | `billing` | a month: main meter vs sum of apartments 0..5 % |
| 15 | `vent` | set values by outdoor temperature and time (96 / 72 / 120 / 160 / 70 Pa as given above); belt fault after 170..200 s |
| 16 | `disinf` | starts Sunday 03:00, not before; log row with that start; none on Saturday |
| 17 | `monthly` | a month's figures as CSV: hours add up, availability with a 2-day drop-out 92.9 % |

## What the prompt alone did not produce

- The skill has no offline runner: the builder wrote `autsim.py` (an interpreter of the generated `.aut`) to test
  before any time on the server, and fixed an ordering fault in it that made a PI loop oscillate.
- Some of the task's own numbers did not fit together and were changed with a note: riser losses, radiators sized
  for top / end apartments, the burst limit (24 instead of 25 l/min). The main meter is a 0.1 l bus value (1 l
  pulses cannot show a 3 l/h drip in 15-min buckets).
- The EBO limits had to be worked around by hand: no file writer (the CSV is written by the test script), no trend
  element in a graphic (a button opens the trend chart), the pop-up is one graphic copied into each apartment
  folder, no time warp (the block's own clock).
- Live on EBO the builder found and fixed what the offline interpreter could not show (`reference/findings.md`,
  "Apartment block on the bench"): the clock blocks give UTC, an MQTT client sends only ~88 points per round, a PIDA tracking a foreign
  command swings 0 <-> 100 %, an SHR output lags one cycle.
- Not produced: the monthly report page, per-riser valves, the exhaust air heat pump; stages S2..S4 on EBO.
