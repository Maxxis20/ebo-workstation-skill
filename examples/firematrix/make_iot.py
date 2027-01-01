#!/usr/bin/env python3
"""make_iot.py - the MQTT test harness and the event log (sequence of events) for the server. Not imported yet.

    Fire-iot.xml    import below <server>: IoT Interface Fire_IoT, MQTT client Harness on the local broker (same
                    pattern as ../apartments/make_iot.py). Commands in: topic fire/cmd, {"pointId": "<server>/Fire/
                    Plant/Panel/Line_1", "value": 1}, written to any operator value of the programs (groups In*).
                    Trace out: groups Tr_* publish what the selected tests read and write, on change;
                    PublishAllOnCOV on, so a point that never moved still arrives once something in its group
                    moves (confroom finding). That flag publishes the WHOLE group on any change of one point: with
                    models that move every cycle, big groups flood the client and points go missing (confroom
                    lesson). So the trace is small and chosen per test: TRACE=<test>[,<test>] (D1 .. T11, `d` =
                    every D test, `t` = every T test, `s` = the stair tests ST1 ST2, default `t`) takes the points those tests touch, recorded
                    offline (`python3 test.py all --record-trace` -> trace_sets.json); groups of at most 12
                    points, the points that move all the time (duct pressure, positions, timers) in groups of
                    their own of at most 4. Renew on the server with `./set_trace.sh <test>`.
    Fire-logs.xml   import below <server>/Fire: folder Log with one change-of-value trend log per event signal
                    (1000 records each, the ring of the brief): zone states, first zone, restart step, reset refused,
                    panel fault, silenced, firefighter word, drill, every effect's command / state / failure / source,
                    every damper's state / source / test phase / verdict. Exported as CSV from WorkStation (trend
                    log list, export) or read back by script with a Special export. Time stamps are the server's.
    iot.json        the point lists.
"""
import json, os, re, sys
import xml.etree.ElementTree as ET
from firelib import HERE, SCRIPTS, load
sys.path.insert(0, SCRIPTS)
from objects import ObjectSet                                       # noqa: E402

EFF = load("effects.json"); SITE = EFF["site"]
SRV, F = SITE["server"], SITE["folder"]
B = f"{SRV}/{F}"
INST = load("instances.json")
IO = {**load("damper_io.json"), **load("engine_io.json"), **load("plant_io.json"), **load("stair_io.json")}
AUT2IO = {"Cause.aut": "Cause", "Plant.aut": "Plant", "DTest.aut": "DTest", "Effect.aut": "Effect",
          "Damper.aut": "Damper", "DamperSim.aut": "DamperSim", "Stair.aut": "Stair", "StairSim.aut": "StairSim"}
IO["DStim"] = load("damper_io.json")["DStim"]


FAST = re.compile(r"(P_Duct|/DP$|/Speed$|/PI$|P_Target$|/Pos$|Cmd_T$|Phase_T$|Step_T$|Zones/[TS]\d+$|Up_S$|TOD$|Drill_S$|_T$)")


def trace_points(sel):
    """The points the selected tests touch (trace_sets.json), and the stage-1 stand-in if a D test is chosen."""
    sets = load("trace_sets.json")
    names = []
    for x in sel.split(","):
        x = x.strip()
        names += [n for n in sets if n.startswith("D")] if x == "d" else \
                 [n for n in sets if n.startswith("T")] if x == "t" else \
                 [n for n in sets if n.startswith("ST")] if x == "s" else [x.upper()]
    miss = [n for n in names if n not in sets]
    if miss:
        raise SystemExit(f"TRACE: no recorded set for {miss} (python3 test.py all --record-trace)")
    # plus what the live reset before every test reads (test.py T.normal): drill, damper test, rows, restart,
    # AHU feedback, damper states, the damper travel-fault reset toggles
    reset = [f"{F}/Cause/Drill/Drill_St", f"{F}/DTest/Seq/Test_Run", f"{F}/Cause/Zones/Any_Row",
             f"{F}/Cause/Restart/Step", f"{F}/Cause/Restart/Restart", f"{F}/Cause/Drill/Stop", f"{F}/DTest/Set/Stop",
             f"{F}/Plant/AH1/Fb", f"{F}/Plant/AH2/Fb", f"{F}/Plant/Panel/Reset"]
    for d in load("dampers.json")["dampers"]:
        reset += [f"{F}/Dampers/{d['id']}/Damper/{s}" for s in ("State/State", "Set/Fault_Reset")]
    # points only the live variant of a test reads (test.py, `if LIVE`): not in the offline recording
    live_extra = {"T11": [f"{F}/Dampers/S2A/Damper/Test/Phase", f"{F}/Dampers/S1A/Damper/Test/Verdict",
                          f"{F}/DTest/Seq/Test_Run"],
                  "T6": [f"{F}/Cause/Restart/Step", f"{F}/Cause/Panel/Reset_Refused"],
                  "ST1": [f"{F}/Plant/{st['fan']}/Fb" for st in load("stairs.json")["stairs"]]}
    extra = [p for n in names for p in live_extra.get(n, [])]
    pts = sorted(set().union(*[set(sets[n]) for n in names], reset, extra))
    return names, pts


def groups(pts, size=12, fast_size=4):
    """Chunks of the sorted points, slow and fast apart: [(group name, [absolute paths])]."""
    slow = [p for p in pts if not FAST.search(p)]
    fast = [p for p in pts if FAST.search(p)]
    out = [(f"Tr_{i // size + 1:02d}", slow[i:i + size]) for i in range(0, len(slow), size)]
    out += [(f"Tr_Fast_{i // fast_size + 1:02d}", fast[i:i + fast_size]) for i in range(0, len(fast), fast_size)]
    return [(n, [f"{SRV}/{p}" for p in g]) for n, g in out]


def points():
    ins = []
    for path, aut, _c in INST["programs"]:
        sig = IO[AUT2IO[aut]]
        ins += [f"{SRV}/{path}/{k}" for k, t in sig.items() if t in ("PVR", "PVB", "PVI")]
    ins += [f"{B}/Stim/{k}" for k, t in IO["DStim"].items()]           # stage 1 stand-in (deploy step 4)
    return ins


def events():
    out = []
    Z = load("zones.json")["zones"]
    out += [f"{B}/Cause/Zones/K{k}" for k in range(1, len(Z) + 1)]
    out += [f"{B}/Cause/{s}" for s in ("Zones/First", "Zones/First_TOD", "Restart/Step", "Panel/Reset_Refused",
                                        "Panel/Common_Fault", "Panel/Silenced", "FF/FF", "Drill/Drill_St")]
    for e in EFF["effects"]:
        out += [f"{B}/Effects/{e['id']}/Effect/Out/{s}" for s in ("Cmd", "State", "Failed", "Source")]
    for d in load("dampers.json")["dampers"]:
        out += [f"{B}/Dampers/{d['id']}/Damper/{s}" for s in ("State/State", "Arb/Source", "Test/Phase", "Test/Verdict")]
    out += [f"{B}/DTest/Seq/{s}" for s in ("Test_Idx", "Test_Abort", "Skipped_N")]
    for st in load("stairs.json")["stairs"]:
        out += [f"{B}/Stairs/{st['id']}/Stair/{s}" for s in ("Ctrl/Door_Step_On", "Alarms/Over", "Alarms/Low")]
    return out


if __name__ == "__main__":
    ins = points()
    sel = os.environ.get("TRACE", "t")
    tests, tpts = trace_points(sel)
    tr = groups(tpts)
    s = ObjectSet(SRV)
    iot = s.obj(None, "iot.IoTInterface", f"{F}_IoT")
    c = s.obj(iot, "iot.StandardMQTT", "Harness", {
        "URL": "127.0.0.1", "EnableTLS": 0, "Enabled": 1, "ValueFormat": "@(Value)",
        "SubscriptionTopic": "fire/cmd", "JsonPtrPointID": "/pointId", "JsonPtrValue": "/value", "ScaleToBaseSIUnit": 0})
    for i in range(0, len(ins), 120):
        g = s.mqtt_group(c, f"In{i // 120 + 1}", ins[i:i + 120], event_driven=False)
        g.find("PI[@Name='EnableInterval']").set("Value", "0")
        ET.SubElement(g, "PI", {"Name": "AllowSubscription", "Value": "1"})
    # Trace: the layout that works live (skill findings, "Apartment block"). One client sends only about 88 points
    # per round, and a PublishAllOnCOV group with no moving point never sends (seen here: static points such as
    # Reset_Refused or a fan feedback never reached the trace, and one client with 32 groups gave stale values).
    # So: chunks of at most N points, each on its OWN client, with an event group Tr_ (every change, ~9 s) and a
    # snapshot group Sn_ (all points every 60 s under the prefix snap/, with the always-moving panel up-time in it).
    # The reader (benchlib Live) takes a snap/ value only for a point with no event value.
    live = f"{B}/Cause/Panel/Up_S"
    tick = lambda pts: pts if live in pts else pts + [live]
    N = 25                                    # 40 lost the last points of a chunk live (Tr 40 + Sn 41 per client)
    # One signal of all copies (the 16 dampers' Open_LS, ...) on ONE client: clients publish out of phase, and a
    # comparison across copies (T7 "one damper away at most") read from two clients saw a stale copy still away.
    # Points grouped by signal (copy name masked), a group of up to N points never split over two clients.
    sig = lambda p: re.sub(r"/(Dampers|Effects|Stairs)/[^/]+/", r"/\1/*/", p)
    bysig = {}
    for p in sorted((p for _, g in tr for p in g), key=lambda p: (sig(p), p)):
        bysig.setdefault(sig(p), []).append(p)
    chunks, cur = [], []
    for ps in bysig.values():
        if cur and len(cur) + len(ps) > N and len(ps) <= N:
            chunks.append(cur); cur = []
        for p in ps:
            cur.append(p)
            if len(cur) == N:
                chunks.append(cur); cur = []
    if cur:
        chunks.append(cur)
    ifs = [iot]
    for j, pts in enumerate(chunks):
        if (j + 1) % 4 == 0:                         # at most 4 clients per IoT Interface (Harness + 3, then 4)
            ifs.append(s.obj(None, "iot.IoTInterface", f"{F}_IoT{len(ifs) + 1}"))
        name = f"{j + 1:02d}"
        sc = s.obj(ifs[-1], "iot.StandardMQTT", f"Trace_{name}", {
            "URL": "127.0.0.1", "EnableTLS": 0, "Enabled": 1, "ValueFormat": "@(Value)", "ScaleToBaseSIUnit": 0})
        s.mqtt_group(sc, f"Tr_{name}", pts, seconds=10, event_driven=True)
        g = s.mqtt_group(sc, f"Sn_{name}", tick(pts), seconds=60, event_driven=False, publish_all=True)
        ET.SubElement(g, "PI", {"Name": "Prefix", "Value": "snap/"})
    tr = [(f"Trace_{j + 1:02d}", pts) for j, pts in enumerate(chunks)]
    s.save(os.path.join(HERE, f"{F}-iot.xml"))
    lg = ObjectSet(B)
    fo = lg.folder("Log")
    ev = events()
    for p in ev:
        lg.trend_log_cov(fo, p[len(B) + 1:].replace("/", "_"), p, delta=0.5, size=1000)
    lg.save(os.path.join(HERE, f"{F}-logs.xml"))
    json.dump({"in": ins, "trace_for": tests, "trace": dict(tr), "events": ev}, open(os.path.join(HERE, "iot.json"), "w"),
              indent=0)
    print(f"{F}-iot.xml: {len(ins)} command points; trace for {sel} ({len(tests)} tests): {len(tpts)} points in "
          f"{len(tr)} groups (largest {max(len(p) for _, p in tr)}); "
          f"{F}-logs.xml: {len(ev)} change-of-value logs")
