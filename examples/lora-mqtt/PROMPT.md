# lora-mqtt: the prompt that reproduces it

What a user with the public `ebo-workstation` skill installed would give their agent to get this example, or one
close to it: LoRaWAN sensor values from an MQTT broker (ChirpStack v4 uplink format) into EBO server values with
units, and an alarm when the sensor stops reporting.

Skill version: `ebo-workstation` has no version number. This prompt fits the skill as of 2026-12-03 (its last
change); the example was built on 2026-11-23 and extended on 2026-11-24 with the skill of those days.

## Short

> My LoRaWAN network server publishes ChirpStack-format uplinks on an MQTT broker. Get one sensor's temperature,
> humidity and battery voltage into EBO on /Server 1 as values with units, by import file, not by clicking.
> Add an alarm when the sensor has not reported for 30 minutes.

## Full

> A LoRaWAN network server publishes every uplink as one JSON message on
> `application/<app>/device/<devEui>/event/up` (ChirpStack v4 format, decoded values under `/object/...`), on a
> broker the EBO machine can reach on TCP 1883, anonymous, nothing retained. One sensor, devEui
> `0011223344556677`, reports every 10 minutes. With the ebo-workstation skill, on /Server 1:
>
> 1. A folder `Sensor01` with one analog value per signal: temperature (°C), humidity (% Rh), battery voltage
>    (mV), radio level rssi at the first gateway (`/rxInfo/0/rssi`) and the uplink counter (`/fCnt`). Each value
>    carries the devEui so the MQTT client can find it.
> 2. The MQTT subscription that fills them: an IoT Interface with clients on that topic, one JSON pointer per
>    signal. Work out how EBO maps a pointer to a value and how many clients one interface takes.
> 3. A generator script for both import files, with the devEui, broker, names and signal list as arguments, so
>    another sensor is one command. Units must arrive as sent: 3678 mV must read 3 678 mV, not scaled.
> 4. Staleness: a small program that counts minutes since the uplink counter last changed, and an alarm object
>    that trips after 30 minutes without a report and resets on the next uplink.
>
> **Prove it**: rehearse on a broker of your own first (publish a saved uplink JSON with `mosquitto_pub`), do not
> publish on the real network server's uplink topic. Then wait for a real uplink and read the values back by
> script (an export of the folder), and compare with what the network server shows for the same uplink. Trip
> the stale alarm with a short limit (1 minute) and see it reset.
>
> Tell me the limits you find (pointer per client, clients per interface, units, what happens after a restart).

## What the prompt alone did not produce

- The first round brought the values in without units and without staleness; units, rssi, the uplink counter,
  the second interface, read-back by export and the stale alarm came in a second round the next day.
- Traps found on the way, now in the skill's findings: a subscribed number is scaled to the base SI unit unless
  `ScaleToBaseSIUnit` is 0 (3678 mV showed as 3 678 000 mV); at most four clients per IoT Interface; a folder
  and an interface of the same name make the second import `<name>_2` with references that point nowhere.
- The comparison against the network server's own reading (another protocol from the same server) was done
  by the builder on a real installation; a stranger needs a network server and sensor of their own.
- The `object` keys depend on the sensor's decoder: `--signals` has to be adjusted per sensor type.
- The age program is the one from `../room-sensor` (`SensorAge.aut`), bound with V1 on the counter.
- Not tried: binary values, response messages, the data group's update rate and min / max filters.
