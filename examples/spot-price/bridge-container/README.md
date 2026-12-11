# The spot price bridge as a container beside an EBO server container

`compose.yaml` runs two containers on the host network, next to an EBO Enterprise or Edge Server container that
also uses the host network:

- `mosquitto`: the broker. Listener 1: 127.0.0.1:1883, anonymous, for the EBO container on the same host.
  Listener 2: the host's LAN address, port 1883, **logins and an ACL, no anonymous**: `spotd` may write `spot/#`,
  `relay` and `ebo` may only read it (`acl`). Other brokers (a read-only relay on a plant network) and EBO servers
  elsewhere log in there.
- `spotd`: the bridge (`spotd.py`, Python 3.12 with `tzdata`), live source, logs in as `spotd`, publishes
  `spot/<AREA>/...` for every area in `config.json` (one request per 65 s at start, then once a day).

Set up, with the passwords coming from your secret store and never written into this folder's version control:

```bash
cp <path of spotd.py> .                          # the bridge itself (not part of this skill)
cp config.example.json config.json               # replace <LAN address>; areas, time zone
sed -i 's/<LAN address>/192.0.2.10/' mosquitto.conf   # the host's LAN address
# passwd: one line per user, made with mosquitto_passwd (or the same PBKDF2-SHA512 "$7$" format);
# spotd.env: SPOT_MQTT_PASSWORD=<password of user spotd>; both readable by their user only (chmod 600)
docker compose up -d --build
docker exec <mosquitto container> mosquitto_sub -h 127.0.0.1 -t 'spot/FI/now' -C 1
```

An EBO server on this host points its MQTT client `Prices` at 127.0.0.1 (`make_objects.py --broker 127.0.0.1`);
one elsewhere at the LAN address with user `ebo`. Only the bridge needs the internet (outbound HTTPS to the price
source). On an Edge Server with a second network on the field side, the prices reach the field (BACnet, Modbus,
own I/O) without the field network ever seeing the internet.

Seen working 2026-11-27: 15 areas fetched; anonymous refused on the LAN listener; `relay` reads `spot/FI/now`; a
retained message published by `relay` is dropped (read only).
