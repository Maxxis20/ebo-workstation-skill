#!/usr/bin/env python3
"""make_iot.py - the MQTT test harness for the server (same pattern as ../firematrix/make_iot.py); deploy.sh step 10.

    HPP-iot.xml     import below <server>: IoT Interface HPP_IoT on the local broker.
                    Harness: the command client. Topic hpp/cmd, {"pointId": "<server>/HPP/Site/Clock/Warp",
                    "value": 10}, written to any operator value of the programs (PVR / PVB / PVI of every program
                    copy, groups In*, Allow subscription, no publishing). The warp and the clock sync are operator
                    values like any other, so a live test sets its own warp and restarts plant time.
                    Trace_1..n: the trace, chosen per test: TRACE=<test>[,<test>] (1 .. 16 or T1 .. T16, s1 s2 s3
                    the stages, all; default s1) takes the points those tests touch, recorded offline (`python3
                    test.py all --record-trace` -> trace_sets.json). One Data Group per MQTT client, NOT event
                    driven, 10 s interval, PublishAllOnCOV, with the plant clock Tp in it (it moves every cycle, so
                    the whole group goes out every round). Measured on the server: a 31-point group arrives as one
                    complete batch every 10 s, one publish stamp, at most 2 s late, never out of order. That is what
                    makes a trace row one consistent snapshot:
                      group J     every signal the test's checks compare with each other (JUDGED below): a trace row
                                  is one batch of J;
                      group R1..  the rest (operator values, plots), taken from the batch nearest in time (<= 5 s).
                    Topic prefix = the group name ("J/Server 1/HPP/..."), payload "value|publish time (unix s)".
                    What failed before (first live round, 7 of 16): event-driven groups of values that move every
                    cycle, about 25 messages/s per client against the ~9/s one client sends (skill findings): the
                    client queued and replayed old values for up to an hour, the plant clock ran backwards in the
                    trace. An interval below 10 s published nothing at all. Renew on the server with
                    `./set_trace.sh <test>`.
    iot.json        the point lists.

Not here yet (../firematrix has them): change-of-value event logs.
"""
import json, os, re, sys
import xml.etree.ElementTree as ET
from hplib import HERE, SCRIPTS, load
sys.path.insert(0, SCRIPTS)
from objects import ObjectSet                                       # noqa: E402

CFG = load("heatpumps.json")
SRV, F = CFG["site"]["server"], CFG["site"]["folder"]
INST = load("instances.json")
IO = {}
for n in ("site_io.json", "hp_io.json", "tank_io.json", "plant_io.json", "energy_io.json"):
    IO.update(load(n))
GROUP, CLIENTS = 40, 15          # points per group, one group per client (31 proven at 10 s; ~88 per round is the limit)
IFACES = [f"{F}_IoT", f"{F}_IoT2", f"{F}_IoT3", f"{F}_IoT4"]   # deploy.sh and set_trace.sh delete them all first
STAGES = {"s1": [1, 2, 3, 4, 5, 6], "s2": [7, 8, 9, 10, 11, 12], "s3": [13, 14, 15, 16], "all": list(range(1, 17))}


TICK = f"{F}/Site/Clock/Tp"                       # moves every cycle: in every group, the time tag of its batches

# the signals a test's checks compare with each other: one group, so one row is one publish round
_U = lambda u, *n: [f"{F}/Main/Units/{u}/{x}" for x in n]
_M = lambda *n: [f"{F}/Main/{x}" for x in n]
_B14 = _M(*[f"Model/Sensors/B{i}" for i in (1, 2, 3, 4)])
_UNIT = _U("HP01", "HP/Seq/Comp", "HP/Seq/Step", "HP/State/State", "HP/Prot/Lock", "HP/Prot/CND", "HP/Prot/BL_Wait",
           "HP/Prot/NF_Brine", "HP/Seq/Run_T", "HP/Seq/Off_T", "HP/Count/Starts_60", "Sim/Model/T_Co", "Sim/Model/T_Ci",
           "Sim/Model/T_Bo", "Sim/Model/T_Bi_Out", "Sim/Set/Fault") + _B14 + \
    _M("Ctl/Curve/T_Curve", "Ctl/Curve/T_Cs", "Ctl/Charge/Charge")
_PLANT = _U("HP01", "HP/Seq/Comp", "HP/Seq/Run_T", "HP/Seq/Off_T", "HP/Seq/Lost", "HP/Count/Score", "Sim/Model/T_Ci",
            "Sim/Set/Fault") + \
    _U("HP02", "HP/Seq/Comp", "HP/Seq/Run_T", "HP/Seq/Off_T", "HP/Seq/Lost", "HP/Count/Score", "Sim/Model/T_Ci",
       "Sim/Set/Fault") + _B14 + \
    _M("Model/Sensors/D1", "Model/Sensors/D2", "Model/Bldg/T_Sup", "Ctl/Curve/T_Curve", "Ctl/Curve/T_Cs",
       "Ctl/Stage/Lead", "Ctl/Stage/Lag", "Ctl/Stage/Lag_Cond", "Ctl/HW/Prio", "Ctl/HW/Prio_T", "Ctl/Out/Div", "Ctl/Peak/Stages",
       "Ctl/Peak/DM", "Ctl/Charge/B2_Sub", "Ctl/Charge/Stop_Sig", "Ctl/Dis/Window", "Ctl/Dis/Done", "Ctl/Dis/Active",
       "Tanks/TankA/Tank/Layers/Fault2") + [f"{F}/Site/Clock/Hf"]
_ENERGY = _U("HP01", "HP/Seq/Comp", "HP/Seq/Run_T", "HP/Seq/Off_T") + _U("HP02", "HP/Seq/Comp", "HP/Seq/Run_T", "HP/Seq/Off_T") + \
    _M("Model/Sensors/B1", "Model/Sensors/D1", "Model/Bldg/T_Sup", "Ctl/Curve/T_Curve", "Ctl/Curve/T_Cs",
       "Ctl/Curve/Cheap", "Ctl/Curve/Expensive", "Ctl/HW/Prio", "Ctl/HW/Imm", "Ctl/Mix/Mix_Y", "Ctl/Peak/Stages",
       "Ctl/Peak/DM", "Ctl/HW/Tap_Short", "Ctl/HW/Space_Turn", "Ctl/HW/Space_Short", "Ctl/Peak/Hour_Tight",
       "Ctl/Peak/Give_Way", "Energy/Guard/Shed", "Energy/Mode/Mode", "Energy/Mode/Guard_Left", "Energy/PV/PV_Run", "Energy/PV/Coast",
       "Energy/Meter/P_Meter", "Energy/Meter/E_Hour", "Energy/Meter/E_Last_Hour", "Energy/Guard/Exc_Hour",
       "Energy/Guard/Exc_Count", "Energy/Guard/Viol_Count", "Energy/KPI/Cost_Day", "Energy/KPI/E_Exp_Day",
       "Energy/KPI/E_17_20") + \
    [f"{F}/Base/Energy/{x}" for x in ("KPI/Cost_Day", "KPI/E_Exp_Day", "KPI/E_17_20")] + [f"{F}/Site/Clock/Hf"]
JUDGED = {f"T{n}": _UNIT if n <= 6 else _PLANT if n <= 12 else _ENERGY for n in range(1, 17)}
# test 7 needs its lag calls (kept values, count) and neither faults nor disinfection; test 11 the substitute for B1
JUDGED["T7"] = [p for p in _PLANT if "/Dis/" not in p and "/Set/Fault" not in p] + \
    _M(*[f"Ctl/Stage/Lag_{x}" for x in ("N", "B2", "B1", "RunT")])
JUDGED["T11"] = [p for p in _PLANT if "/Dis/" not in p] + _M("Ctl/Charge/B1_Sub", "Ctl/Peak/Peak_N")


def trace_points(sel):
    """The points the selected tests touch (trace_sets.json)."""
    sets = load("trace_sets.json")
    names = []
    for x in sel.split(","):
        x = x.strip().lower()
        names += [f"T{n}" for n in STAGES[x]] if x in STAGES else [x.upper() if x.startswith("t") else f"T{x}"]
    miss = [n for n in names if n not in sets]
    if miss:
        raise SystemExit(f"TRACE: no recorded set for {miss} (python3 test.py all --record-trace)")
    pts = sorted(set().union(*[set(sets[n]) for n in names]))
    return names, pts


def groups(names, pts):
    """[(group name, [points below the server])]: J, then the rest, each with the plant clock last."""
    judged = list(dict.fromkeys(p for n in names for p in JUDGED[n] if p in pts))
    rest = [p for p in pts if p not in judged and p != TICK]
    n = GROUP - 1
    out = [("J", judged)] if len(judged) <= n else [(f"J{i // n or ''}", judged[i:i + n]) for i in range(0, len(judged), n)]
    out += [(f"R{i // n + 1}", rest[i:i + n]) for i in range(0, len(rest), n)]
    if len(out) > CLIENTS:
        raise SystemExit(f"{len(out)} trace clients needed, at most {CLIENTS} (four IoT Interfaces): trace fewer tests")
    return [(name, g + [TICK]) for name, g in out]


def points():
    """Every operator value of every program copy: the command points."""
    ins = []
    for path, aut, _c, _cp in INST["programs"]:
        ins += [f"{SRV}/{path}/{k}" for k, t in IO[aut[:-4]].items() if t in ("PVR", "PVB", "PVI")]
    return ins


if __name__ == "__main__":
    ins = points()
    sel = os.environ.get("TRACE", "s1")
    tests, tpts = trace_points(sel)
    tr = groups(tests, tpts)
    s = ObjectSet(SRV)
    iot = s.obj(None, "iot.IoTInterface", IFACES[0])
    c = s.obj(iot, "iot.StandardMQTT", "Harness", {
        "URL": "127.0.0.1", "EnableTLS": 0, "Enabled": 1, "ValueFormat": "@(Value)",
        "SubscriptionTopic": f"{F.lower()}/cmd", "JsonPtrPointID": "/pointId", "JsonPtrValue": "/value",
        "ScaleToBaseSIUnit": 0})
    for i in range(0, len(ins), 120):
        g = s.mqtt_group(c, f"In{i // 120 + 1}", ins[i:i + 120], event_driven=False)
        g.find("PI[@Name='EnableInterval']").set("Value", "0")
        ET.SubElement(g, "PI", {"Name": "AllowSubscription", "Value": "1"})
    ifs = [iot]
    for j, (name, pts) in enumerate(tr, 1):
        if j % 4 == 0:                                 # at most 4 clients per IoT Interface: Harness + 3, then 4 more
            ifs.append(s.obj(None, "iot.IoTInterface", IFACES[len(ifs)]))
        tc = s.obj(ifs[-1], "iot.StandardMQTT", f"Trace_{name}", {
            "URL": "127.0.0.1", "EnableTLS": 0, "Enabled": 1, "ValueFormat": "@(Value)|@(TimeNowUnix)",
            "ScaleToBaseSIUnit": 0})
        g = s.mqtt_group(tc, f"Tr_{name}", [f"{SRV}/{p}" for p in pts], seconds=10, event_driven=False, publish_all=True)
        ET.SubElement(g, "PI", {"Name": "Prefix", "Value": f"{name}/"})
    s.save(os.path.join(HERE, f"{F}-iot.xml"))
    json.dump({"in": ins, "trace_for": tests, "interfaces": [x.get("NAME") for x in ifs], "trace": dict(tr)},
              open(os.path.join(HERE, "iot.json"), "w"), indent=0)
    print(f"{F}-iot.xml: {len(ins)} command points (topic {F.lower()}/cmd); trace for {sel} ({len(tests)} tests): "
          f"{len(tpts)} points in {len(tr)} groups, one client each ({', '.join(f'{n} {len(p)}' for n, p in tr)}) in "
          f"{len(ifs)} IoT Interfaces")
