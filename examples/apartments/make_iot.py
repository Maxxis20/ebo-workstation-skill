#!/usr/bin/env python3
"""make_iot.py [--stage S1|S2|S3|S4] [--only A11,...] - the MQTT test harness, the apartment trend logs and the
real sensor path.

    Block-iot.xml      import below <server>: IoT Interface Block_IoT, MQTT client Harness on the local broker.
                       Commands in: topic apartments/cmd, {"pointId": "<server>/Block/Apts/A11/Sim/Test/T_Force",
                       "value": 19.5}, written to any operator value or test input of every program (groups In*).
                       Trace out: one client Trace_* per group of at most 60 points; it publishes the signals the tests
                       read under <group>/ + their EBO path, the whole group every 10 s, not on change, each value with the server's
                       time stamp (`<value>|<unix time>`): a sample that arrives late still has its own time.
    AptLogs.xml        import below ONE apartment folder (the template, deploy.sh): Logs/T, Logs/RH (interval
                       10 min), Logs/Water (cold + hot litres, interval 1 h), Logs/Chart. Copied with the folder.
    SiteLogs.xml       import below the site (deploy.sh): Logs/Flow (main flow, 5 min), Logs/NightMin (night minimum,
                       change of value: one row per night), Logs/OT_F, TS, TS_SP, TDHW, R_Min (10 min) and the charts
                       WaterChart, NightChart, HeatChart, DhwChart that the buttons of the Water, Heating and DHW pages
                       open (TGML draws no trend curve).
    Sensors-iot.xml    (only for apartments with "bindings": {"sensor": "mqtt"}; their value folders
                       Apts/<id>/Sensor/* are put into the apartment copies by clone.py) one MQTT client per quantity for the whole block: a ChirpStack-format uplink carries no
                       point id, so the device EUI is the point id (JSON pointer /deviceInfo/devEui) and every value
                       has its apartment's EUI as Foreign address (findings "MQTT subscription",
                       examples/lora-mqtt). Four clients per IoT Interface.
    iot.json           the point lists (for benchlib.Live and the README).
"""
import json, os, sys
import xml.etree.ElementTree as ET
from aptlib import HERE, SCRIPTS
sys.path.insert(0, SCRIPTS)
from objects import ObjectSet                                     # noqa: E402
from make_binds import apartments, CFG                            # noqa: E402

ONLY = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else None
STAGE = sys.argv[sys.argv.index("--stage") + 1] if "--stage" in sys.argv else None
SRV, SITE = CFG["server"], CFG["site"]
B = f"{SRV}/{SITE}"


def io():
    d = {}
    for f in ("apt_io.json", "sub_io.json", "bldg_io.json", "fan_io.json"):
        j = json.load(open(os.path.join(HERE, f)))
        d.update(j if "Apt" in j or "Site" in j or "Fan" in j else {"Bldg": j})
    return d


APT_READ = ["Inputs/T", "Inputs/RH", "Inputs/Batt", "Sensor/Age", "Sensor/Stale", "Sensor/Missing", "Sensor/T_Valid",
            "Sensor/RH_Valid", "Sensor/Window", "Sensor/Sensor_Fault", "Sensor/Batt_Low", "Sensor/T_Flat",
            "Bldg/T_Use", "Bldg/T_State", "Bldg/Any_Alarm", "Bldg/Leak", "Bldg/W_Day", "Bldg/W_Month",
            "Comfort/Too_Cold", "Comfort/Too_Cold_T", "Comfort/Too_Warm", "Comfort/Humid_High", "Comfort/RH_7d",
            "Comfort/RH_7d_Full", "Comfort/RH_Mean_High", "Comfort/RH_Peak_High", "Comfort/Moist_Excess",
            "Leak/Leak_Running", "Leak/Leak_Burst", "Leak/Leak_Night", "Leak/Leak_Type", "Leak/Leak_Lost",
            "Leak/Leak_Since", "Leak/Leak_Wet_On", "Leak/Nights_Flow", "Water/Flow_Lpm", "Water/Cold_Day",
            "Water/Hot_Day", "Water/Cold_Month", "Water/Hot_Month", "Water/Cold_Last_Month", "Water/Hot_Last_Month",
            "Water/Cold_Total", "Water/Hot_Total", "Water/Cold_Swap", "Water/Cold_Auto_Offset", "Comfort/AH_7d",
            "Comfort/New_Day", "Comfort/RH_Day_Mean", "Comfort/RH_7d_N", "Comfort/AH_Day_Mean", "Comfort/AH_7d_N",
            "Comfort/AH_Excess"] + \
           [f"Month/Last_{c}" for c in ("T_Mean", "T_Min", "T_Max", "RH_Mean", "RH_Min", "RH_Max", "H_Lo", "H_Mid",
                                        "H_Hi", "H_RH60", "Hours", "Avail", "Cold_m3", "Hot_m3")]
SIM_READ = ["Model/T", "Model/RH", "Water/F"]
# With many apartments (S2..) only the first one (the S1 test apartment) is traced in full; the others carry what
# the building tests read and the test inputs they write (one MQTT client sends only about 90 to 105 points per round, so the
# trace is split into clients of <= 60 points: a full trace of 30 apartments would need ~60 clients).
APT_READ_MANY = ["Inputs/T", "Sensor/Stale", "Sensor/Window", "Sensor/Sensor_Fault", "Sensor/T_Valid", "Bldg/T_Use",
                 "Bldg/Any_Alarm", "Bldg/Leak", "Leak/Leak_Night", "Leak/Leak_Type", "Leak/Leak_Since",
                 "Leak/Leak_Lost", "Water/Cold_Last_Month", "Water/Hot_Last_Month"] + \
                [f"Month/Last_{c}" for c in ("T_Mean", "T_Min", "T_Max", "RH_Mean", "RH_Min", "RH_Max", "H_Lo",
                                             "H_Mid", "H_Hi", "H_RH60", "Hours", "Avail", "Cold_m3", "Hot_m3")]
SIM_READ_MANY = ["Model/T", "Test/T_Force", "Test/Drop", "Test/Leak", "Test/Wet"]


PER_CLIENT = 60


def build(apts, fans):
    build.groups = {}
    d = io()
    s = ObjectSet(SRV)
    iot = s.obj(None, "iot.IoTInterface", f"{SITE}_IoT")
    c = s.obj(iot, "iot.StandardMQTT", "Harness", {
        "URL": "127.0.0.1", "EnableTLS": 0, "Enabled": 1, "ValueFormat": "@(Value)",
        "SubscriptionTopic": "apartments/cmd", "JsonPtrPointID": "/pointId", "JsonPtrValue": "/value",
        "ScaleToBaseSIUnit": 0})
    writable = lambda prog: [k for k, t in d[prog].items() if t in ("PVR", "PVB", "PVI")]
    computed = lambda prog: [k for k, t in d[prog].items() if t not in ("RI", "BI", "RO", "BO")]
    progs = [("Site", f"{B}/Site"), ("Sub", f"{B}/Substation/Sub"), ("SubSim", f"{B}/Substation/SubSim"),
             ("Bldg", f"{B}/Bldg")] + ([("Fan", f"{B}/Fan{x}/Fan") for x in CFG["stairs"]] +
                                       [("FanSim", f"{B}/Fan{x}/FanSim") for x in CFG["stairs"]] if fans else [])
    ins, tr_bldg = [], []
    for prog, path in progs:
        ins += [f"{path}/{k}" for k in writable(prog)]
        tr_bldg += [f"{path}/{k}" for k in computed(prog)
                    if not (prog == "Bldg" and k.startswith("Apts/")) and not (prog == "SubSim" and "/T_" in k)]
    tr_apt = {}
    for a in apts:
        A = f"{B}/{CFG['apartments_folder']}/{a['id']}"
        ins += [f"{A}/Apt/{k}" for k in writable("Apt")] + [f"{A}/Sim/{k}" for k in writable("Sim")]
        if len(apts) <= 3 or a is apts[0]:
            tr_apt[a["id"]] = [f"{A}/Apt/{k}" for k in APT_READ] + [f"{A}/Sim/{k}" for k in SIM_READ] + \
                              [f"{A}/Apt/{k}" for k in writable("Apt")] + [f"{A}/Sim/{k}" for k in writable("Sim")]
        else:
            tr_apt[a["id"]] = [f"{A}/Apt/{k}" for k in APT_READ_MANY] + [f"{A}/Sim/{k}" for k in SIM_READ_MANY]
    for i in range(0, len(ins), 120):
        g = s.mqtt_group(c, f"In{i // 120 + 1}", ins[i:i + 120], event_driven=False)
        g.find("PI[@Name='EnableInterval']").set("Value", "0")
        ET.SubElement(g, "PI", {"Name": "AllowSubscription", "Value": "1"})
    # Trace: every group as a whole every 10 s, NOT on change, one group per client and at most PER_CLIENT points in it. An interval below
    # 10 s is refused by the server and nothing is sent. The form before (an event group of 60 and a snapshot group of 61 points on one client)
    # sent 121 messages together once a minute; about 100 fit, the server dropped the rest and wrote an event and an alarm record for each.
    # Each group carries the always-moving Sim_S: PublishAllOnCOV needs one change, and a group whose values stand still would never go out.
    live = f"{B}/Site/Clock/Sim_S"
    N = PER_CLIENT - 1
    full, short = [("Bldg", tr_bldg)], []
    for a, pts in tr_apt.items():
        (full if len(pts) >= 40 else short).append((a, pts))
    chunks = [(n + (f"_{i // N + 1}" if i else ""), pts[i:i + N]) for n, pts in full for i in range(0, len(pts), N)]
    rest = [p for _a, pts in short for p in pts]               # the reduced apartments, one after the other
    chunks += [(f"Apts_{i // N + 1}", rest[i:i + N]) for i in range(0, len(rest), N)]
    ifs = [iot]
    for j, (name, pts) in enumerate(chunks):
        if (j + 1) % 4 == 0:                           # at most 4 clients per IoT Interface (Harness + 3, then 4)
            ifs.append(s.obj(None, "iot.IoTInterface", f"{SITE}_IoT{len(ifs) + 1}"))
        sc = s.obj(ifs[-1], "iot.StandardMQTT", f"Trace_{name}", {
            "URL": "127.0.0.1", "EnableTLS": 0, "Enabled": 1, "ValueFormat": "@(Value)|@(TimeNowUnix)", "ScaleToBaseSIUnit": 0})
        pts = pts if live in pts else pts + [live]
        g = s.mqtt_group(sc, f"Tr_{name}", pts, seconds=10, publish_all=True)
        ET.SubElement(g, "PI", {"Name": "Prefix", "Value": f"g{j + 1}/"})       # which group a sample belongs to; the stamp: when it was made
        build.groups[f"g{j + 1}"] = [p[len(B) + 1:] for p in pts]
    build.interfaces = [x.get("NAME") for x in ifs]
    return s, ins, tr_bldg, tr_apt


def group_points(apts, fans):
    """{group: [points below the site]} as the trace carries them (benchlib.LiveSim)."""
    build(apts, fans)
    return build.groups


def logs(base):
    s = ObjectSet(base)
    f = s.folder("Logs")
    t = s.trend_log(f, "T", f"{base}/Apt/Inputs/T", seconds=600, size=8000)        # 55 days at 10 min
    rh = s.trend_log(f, "RH", f"{base}/Apt/Inputs/RH", seconds=600, size=8000)
    cw = s.trend_log(f, "Cold", f"{base}/Apt/Water/Cold_Total", seconds=3600, size=20000)   # 2 years hourly
    hw = s.trend_log(f, "Hot", f"{base}/Apt/Water/Hot_Total", seconds=3600, size=20000)
    s.trend_chart(f, "Chart", [t, rh], "Apartment temperature and humidity")
    return s


def site_logs():
    s = ObjectSet(B)
    f = s.folder("Logs")
    S = f"{B}/Substation/Sub"
    flow = s.trend_log(f, "Flow", f"{S}/Water/Main_Flow", seconds=300, size=20000)            # 69 days at 5 min
    night = s.trend_log_cov(f, "NightMin", f"{S}/Water/Night_Min", delta=0.1, size=2000)
    ot = s.trend_log(f, "OT_F", f"{S}/Outdoor/OT_F", seconds=600, size=8000)
    ts = s.trend_log(f, "TS", f"{S}/TV1/TS_Good", seconds=600, size=8000)
    sp = s.trend_log(f, "TS_SP", f"{S}/TV1/TS_SP", seconds=600, size=8000)
    td = s.trend_log(f, "TDHW", f"{S}/DHW/TDHW_Good", seconds=600, size=8000)
    rm = s.trend_log(f, "R_Min", f"{S}/DHW/R_Min", seconds=600, size=8000)
    s.trend_chart(f, "WaterChart", [flow], "Building water flow (main meter)")
    s.trend_chart(f, "NightChart", [night], "Building night minimum flow, one value per night")
    s.trend_chart(f, "HeatChart", [ot, ts, sp], "Outdoor (filtered), supply and supply set value")
    s.trend_chart(f, "DhwChart", [td, rm], "DHW supply and lowest circulation return")
    return s


def sensors(apts):
    """Real sensor path for the apartments bound by MQTT: values + one client per quantity."""
    mq = [a for a in apts if a.get("bindings", {}).get("sensor") == "mqtt"]
    if not mq:
        return {}, None
    vs = {}                                       # one file per apartment, imported below its folder (an import
    for a in mq:                                  # never merges into an existing folder: it would come as A12_2)
        v = vs[a["id"]] = ObjectSet(f"{B}/{CFG['apartments_folder']}/{a['id']}")
        fo = v.folder("Sensor")
        for n, _p, u in q:
            v.value(fo, n, 0, unit=u, foreign=a["dev_eui"])
    b = ObjectSet(SRV)
    iots = []
    for i, (n, ptr, _u) in enumerate(q):
        if i % 4 == 0:
            iots.append(b.obj(None, "iot.IoTInterface", f"{SITE}_LoRa{len(iots) + 1}"))
        targets = [f"{B}/{CFG['apartments_folder']}/{a['id']}/Sensor/{n}/Value" for a in mq]
        cl = b.obj(iots[-1], "iot.StandardMQTT", f"Q_{n}", {
            "URL": "127.0.0.1", "EnableTLS": 0, "Enabled": 1, "ValueFormat": "@(Value)",
            "SubscriptionTopic": "application/+/device/+/event/up", "JsonPtrPointID": "/deviceInfo/devEui",
            "JsonPtrValue": ptr, "ScaleToBaseSIUnit": 0})
        g = b.mqtt_group(cl, "In", targets, event_driven=False)
        g.find("PI[@Name='EnableInterval']").set("Value", "0")
        ET.SubElement(g, "PI", {"Name": "AllowSubscription", "Value": "1"})
    return vs, b


if __name__ == "__main__":
    apts = apartments(ONLY, STAGE)
    fans = STAGE not in ("S1", "S2", "S3")
    s, ins, trb, tra = build(apts, fans)
    s.save(os.path.join(HERE, f"{SITE}-iot.xml"))
    logs(f"{B}/{CFG['apartments_folder']}/{apts[0]['id']}").save(os.path.join(HERE, "AptLogs.xml"))
    site_logs().save(os.path.join(HERE, "SiteLogs.xml"))
    vs, b = sensors(apts)
    if vs:                                     # the value folders go into the apartment copies (clone.py)
        b.save(os.path.join(HERE, "Sensors-iot.xml"))
    json.dump({"in": ins, "trace_building": trb, "trace_apartments": tra, "groups": build.groups}, open(os.path.join(HERE, "iot.json"), "w"),
              indent=0)
    print(f"{SITE}-iot.xml: {len(ins)} command points, building trace {len(trb)}, {len(tra)} apartment traces of "
          f"{len(next(iter(tra.values())))}; AptLogs.xml, SiteLogs.xml; sensors over MQTT: "
          f"{sum(1 for a in apts if a.get('bindings', {}).get('sensor') == 'mqtt')}")
