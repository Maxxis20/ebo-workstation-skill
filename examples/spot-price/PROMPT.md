# Spot price load: the prompt that reproduces it

What a user with the public `ebo-workstation` skill installed would give their agent to get this example, or one
close to it: a load (a storage heater, say) switched by the day-ahead electricity price, with prices over MQTT,
a price graph on the operator graphic, a no-price fallback with alarms and scripted tests.

Skill version: `ebo-workstation` has no version number. This prompt fits the skill as of 2026-12-03 (its last
change); the example was built on 2026-11-27 with the skill of that day. It needs a spot price bridge that
publishes the prices over MQTT; that bridge is a separate program, not part of the skill.

## Short

> I have a bridge that publishes day-ahead spot prices on MQTT as one JSON list (`spot/FI/points`). In EBO, run a
> load in the cheapest N hours of the day, or in the cheapest block of N hours in a row. Show the price now and
> the next 36 hours as bars on a graphic. If the prices stop coming, fall back to normal operation and alarm.

## Full

> A spot price bridge publishes, every 10 s and retained, `spot/<AREA>/points`: a JSON list of
> `{"id": "spot.<key>", "v": <number>}` with the price now, its rank, a valid flag, a heartbeat counter, today's
> 24 hours and ranks, the upcoming 48 hours and 96 quarters, and where the cheapest block of N hours starts for
> N = 1..12. Prices in c/kWh without VAT. With the ebo-workstation skill, on an Enterprise Server alone:
>
> - **Values**: one MQTT client that takes the whole list into a folder of server values, each found by its id.
>   The bidding area is set in one place (the subscription topic).
> - **Decide**: mode 0 = the N cheapest hours of today; mode 1 = the cheapest block of N hours in a row among the
>   known hours. Over both: at or below a force limit (default 0) the load runs, above a block limit (default
>   20 c/kWh) it does not. A switch for price control off. Output `Load_Cmd`; "normal operation" (what the load
>   does without prices) is an input value.
> - **Hold the block**: take the plan once and count it down with the clock, so it cannot slide ahead for ever.
>   Plan again only when the block has run, or while waiting when two more hours become known (tomorrow's
>   prices) or N changes. A running block runs to its end.
> - **No price**: valid 0, or the heartbeat standing still for 60 s, hands the load back to normal operation and
>   raises an alarm saying which. Show the reason for on / off as a number with a text.
> - **Options**: hourly or 15-minute prices for the limits and the graph; prices shown in c/kWh or EUR/MWh.
>
> **Graphic**: header with the reason and the load lamp and the two alarm lamps; the price now, rank, today's
> average / min / max, bridge state; the upcoming 36 hours as bars from the running hour, green chosen, grey not
> chosen, red above the block limit, blue at or below the force limit, both limits as lines; settings clickable;
> the plan (hours to start, hours left).
>
> **Tests** with the bridge's fake source (price days as files, each setting the bridge's clock), settings and
> trace over MQTT, timelines and cropped screenshots: t1 normal day, t2 negative prices, t3 block planned,
> counted down and planned again when tomorrow arrives, t4 a held block not abandoned for a cheaper night, t5
> source invalid, t6 bridge stopped, t7 15-minute prices and EUR/MWh. Say plainly what was not tested.

## What the prompt alone did not produce

- The bridge itself, and its fake source: they existed before this example and are not part of the skill.
- A Special export (used for the bind round trip) drops the values' Foreign addresses; `add_foreign.py` puts
  them back. Found on the way, now in the skill's findings.
- WorkStation logs off after idle minutes; the tests needed a user in a group whose automatic logoff is Never.
- After review: wording and input names changed (t1, t3, t4, t7 rerun), and the README section "Not tested"
  added (no real controller, no live bridge through a broker EBO could reach, no whole real day, no clock
  change).
- The live bridge was run as a container beside a containerised server (`bridge-container/`); connecting it to
  this server was not done.
- 15-minute prices apply to the limits and the graph only; choosing quarters stays hourly (ranking 96 values in
  a Function Block program is not practical).
