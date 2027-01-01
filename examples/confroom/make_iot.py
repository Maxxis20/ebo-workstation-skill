#!/usr/bin/env python3
"""make_iot.py - the test harness objects (MQTT) and the room's trend logs.

    Floor1-iot.xml   import below <server>: IoT Interface <floor>_IoT, MQTT client Mqtt on the local broker.
                     Commands in: topic confroom/cmd, payload {"pointId": "<server>/<floor>/<room>/Room/Set/Offset",
                     "value": 1.5} written to any point of group In (operator values and test inputs of every room,
                     the floor program's operator values). Trace out: clients Trace1.. (at most 60 points each)
                     publish the signals the tests read under c<n>/ and their EBO path (topic
                     "c1/Server 1/Floor1/CR103/Room/Ctrl/Mode"), every 10 s, each value with the server's time stamp (`<value>|<unix time>`). More than three trace clients: the rest are in
                     a second IoT Interface, <floor>_IoT2.
    RoomLogs.xml     import below a room folder: Logs/T, Logs/CO2 (interval 10 s), Logs/Chart.
    iot.json         the point lists (for test.py).
"""
import json, os, sys
import xml.etree.ElementTree as ET
from roomlib import HERE
sys.path.insert(0, os.path.join(HERE, "..", "..", "scripts"))
from objects import ObjectSet                                   # noqa: E402

ROOM_IN = ["Room/Set/" + n for n in ("H_Occ", "C_Occ", "H_Stby", "C_Stby", "H_Unocc", "C_Unocc", "Offset", "CO2_SP",
                                     "CO2_Lim", "RH_Lim", "Mode_Ovr", "Ovr_Time", "HV_Man", "CV_Man", "HV_FaultPos",
                                     "CHW_T", "PIR_Delay", "CO2_Alm_Delay", "Temp_Alm_Delay", "Flow_Alm_Delay",
                                     "Mode_Hold", "Flat_Time", "Flat_Band_T", "Flat_Band_RH", "Flat_Band_CO2", "P_Duct_Min", "Rogue_Time", "Sens_Alm_Delay", "Ti", "Gain", "Latch_Reset", "Q_Max", "Q_Occ",
                                     "Q_Stby", "Q_Unocc", "Change_Wait")] + \
          ["Sim/Test/" + n for n in ("People", "Gain_W", "RH_Add", "T_Broken", "VAV_Fail", "Freeze", "Spike",
                                       "T_StBad", "RH_StBad", "CO2_StBad", "Link_Broken")] + ["Sim/Room/Area", "Sim/Room/Q_Max"]
FLOOR_IN = ["Floor/Env/OT", "Floor/Env/RH_Base", "Floor/Env/CO2_Out", "Floor/Sched/Sched_Ovr", "Floor/Sched/Run_On",
            "Floor/Reset/Reset_Enable", "Floor/Reset/Step_T", "Floor/Reset/Settle_T", "Floor/Reset/Respond",
            "Floor/Reset/Trim", "Floor/Reset/Band_Lo", "Floor/Reset/Band_Hi", "Floor/Reset/P_Min", "Floor/Reset/P_Max"]
ROOM_TR = ["Room/Inputs/" + n for n in ("T", "RH", "CO2", "Flow", "Damper", "T_Sup", "P_Duct", "PIR", "Sched", "AHU_Run")] + \
          ["Room/Ctrl/" + n for n in ("Occ", "Occ_T", "Mode_Auto", "Mode", "Ovr_Active", "Ovr_Valid", "H_SP", "C_SP", "T_Bad", "CO2_Bad", "RH_Bad",
                                      "CO2_Flat", "T_Flat", "RH_Flat", "Flat_Warn", "Sensor_Bad", "T_OK", "CO2_OK", "RH_OK", "T_Good", "Dew_Guard", "Mode_Occ", "In_Use", "Heat_PI", "Cool_PI", "HV_Req", "CV_Req", "HV_Cmd", "CV_Cmd", "Interlock",
                                      "Both_Open_Latch", "Valve_Manual", "Dew_Point", "Cond_Risk", "Comfort",
                                      "Cool_Want", "Cond_Alarm", "Link_Bad", "Up_T", "Start_HV_Max", "Start_CV_Max",
                                      "Start_E_Max")] + \
          ["Room/Air/" + n for n in ("Q_Min", "F_CO2", "F_Cool", "F_RH", "Demand", "VAV_Cmd")] + \
          ["Room/Alarms/" + n for n in ("CO2_Above", "CO2_High", "CO2_High_T", "Temp_Dev", "Sens_Fault", "Flow_Dev", "AHU_Settled",
                                        "Rogue", "Any_Alarm", "Since_Mode", "Alm_CO2", "Alm_Temp", "Alm_Sensor",
                                        "Alm_VAV", "Alm_Cond", "Alm_Link", "Link_Fault", "Link_Fault_T", "Temp_Dev_T", "Flow_Dev_T",
                                        "Sens_Fault_T", "Damper_Pinned", "Damper_Pinned_T")] + \
          ["Room/Set/" + n for n in ("Mode_Ovr", "Offset", "HV_Man", "CV_Man", "PIR_Delay", "CO2_Alm_Delay", "Latch_Reset",
                                     "Flat_Time", "Q_Max", "CHW_T", "Ovr_Time", "CO2_Lim", "Mode_Hold",
                                     "Flow_Alm_Delay", "Temp_Alm_Delay", "Sens_Alm_Delay",
                                     "Rogue_Time", "Change_Wait")] + ["Room/Ctrl/Wait_Used"] + \
          ["Sim/Test/" + n for n in ("Gain_W", "RH_Add", "VAV_Fail", "Spike", "T_StBad", "RH_StBad")] + \
          ["Sim/Test/People", "Sim/Test/T_Broken", "Sim/Test/Freeze", "Sim/Test/CO2_StBad", "Room/Inputs/CO2_St", "Room/Air/CO2_Lim_Used", "Sim/Model/HV_Pos", "Sim/Model/CV_Pos", "Sim/Model/T_Room", "Sim/Test/Link_Broken"]
# what the floor tests read per room: every room at once, so a short list (all points of a group are published
# on any change, and the models dither every cycle: 8 full room traces flood the client and points go missing)
ROOM_MIN = ["Room/Inputs/" + n for n in ("T", "RH", "CO2", "Flow", "Damper", "T_Sup")] + \
           ["Room/Ctrl/" + n for n in ("Mode", "Occ", "T_OK", "CO2_OK", "RH_OK", "T_Bad", "HV_Cmd", "CV_Cmd")] + \
           ["Room/Air/VAV_Cmd", "Room/Alarms/Rogue", "Room/Alarms/Any_Alarm", "Room/Alarms/Flow_Dev",
            "Room/Alarms/Damper_Pinned", "Room/Alarms/Damper_Pinned_T", "Room/Ctrl/Up_T", "Room/Ctrl/Start_HV_Max",
            "Room/Ctrl/Start_CV_Max", "Room/Ctrl/Start_E_Max"] + \
           ["Room/Set/" + n for n in ("Mode_Ovr", "PIR_Delay", "Flow_Alm_Delay", "Rogue_Time")] + \
           ["Sim/Test/" + n for n in ("People", "T_Broken", "VAV_Fail")]
FLOOR_TR = ["Floor/Agg/" + n for n in ("T_Avg", "T_Min", "T_Max", "CO2_Avg", "CO2_Min", "CO2_Max", "RH_Avg", "RH_Min",
                                       "RH_Max", "N_T", "N_CO2", "N_RH", "N_Rooms", "Flow_Total", "Flow_SP_Total",
                                       "Damper_Max", "Damper_Max_Used", "Occupied", "In_Alarm", "Rogue_Zones")] + \
           ["Floor/Sched/" + n for n in ("Building", "Sched_Eff", "Sched_Ovr", "Any_Occupied", "AHU_Request",
                                         "After_Hours", "Occ_RunOn", "Run_On")] + \
           ["Floor/Reset/" + n for n in ("AHU_Run", "AHU_Settled", "Step_Timer", "Step", "P_Reset_SP", "Reset_Active",
                                         "Reset_Hold", "Step_T", "Settle_T", "P_Max")] + ["Floor/Env/OT"]
AHU_IN = ["AHU/ST/SP_Y1", "AHU/ST/SP_Y2", "SIM/TEST/Reset_Press"]            # the AHU's supply set value curve (supply air test)
AHU_TR = ["AHU/ST/SP_Y1", "AHU/ST/SP_Y2", "AHU/Inputs/TE2", "AHU/Inputs/PE1", "AHU/Outputs/SC3_Ctrl", "AHU/Outputs/TV1_Ctrl", "AHU/Outputs/TV2_Ctrl", "AHU/Operation/Run", "AHU/Operation/Time_Schedule",
          "AHU/FAN/Supply_Pressure_Active", "AHU/FAN/Pressure_Reset_En", "AHU/FAN/Supply_Pressure_Ext"]


PER_CLIENT = 60


def build(cfg, rooms, tr=None):
    build.groups = {}
    srv, fl = cfg["server"], cfg["floor"]
    base = f"{srv}/{fl}"
    s = ObjectSet(srv)
    iot = s.obj(None, "iot.IoTInterface", f"{fl}_IoT")
    c = s.obj(iot, "iot.StandardMQTT", "Mqtt", {
        "URL": "127.0.0.1", "EnableTLS": 0, "Enabled": 1, "ValueFormat": "@(Value)",
        "SubscriptionTopic": "confroom/cmd", "JsonPtrPointID": "/pointId", "JsonPtrValue": "/value",
        "ScaleToBaseSIUnit": 0})
    ins = [f"{base}/{r}/{p}" for r in rooms for p in ROOM_IN] + [f"{base}/{p}" for p in FLOOR_IN]
    ins += [f"{srv}/{cfg['ahu']['folder']}/{p}" for p in AHU_IN]
    for i in range(0, len(ins), 120):
        g = s.mqtt_group(c, f"In{i // 120 + 1}", ins[i:i + 120], event_driven=False)
        g.find("PI[@Name='EnableInterval']").set("Value", "0")
        ET.SubElement(g, "PI", {"Name": "AllowSubscription", "Value": "1"})
    ahu = f"{srv}/{cfg['ahu']['folder']}"
    # TRACE=<room>: that room in full, no other room (single-room tests); TRACE=floor: every room, short list
    tr = tr or os.environ.get("TRACE", "floor")
    # Every group as a whole at a fixed interval, NOT on change: the room models change in every cycle, so groups published on change
    # (the form before) put a whole group in the queue all the time and more than 2000 messages a second were dropped. An interval below
    # 10 s is refused and nothing is sent.
    # One client sends only about 90 to 105 points per round and drops the rest, always the same points: 163 points on one client left
    # a third of them without a value. So at most PER_CLIENT points per client, one group per client.
    pts = [f"{base}/{r}/{p}" for r in rooms if tr in (r, "floor") for p in (ROOM_TR if tr == r else ROOM_MIN)]
    pts += [f"{base}/{p}" for p in FLOOR_TR] + [f"{ahu}/{p}" for p in AHU_TR]
    ifs = [iot]
    for j, i in enumerate(range(0, len(pts), PER_CLIENT), 1):
        if j % 4 == 0:                                 # at most 4 clients per IoT Interface: Mqtt + 3, then 4 more
            ifs.append(s.obj(None, "iot.IoTInterface", f"{fl}_IoT{len(ifs) + 1}"))
        tc = s.obj(ifs[-1], "iot.StandardMQTT", f"Trace{j}", {
            "URL": "127.0.0.1", "EnableTLS": 0, "Enabled": 1, "ValueFormat": "@(Value)|@(TimeNowUnix)", "ScaleToBaseSIUnit": 0})
        g = s.mqtt_group(tc, f"Tr{j}", pts[i:i + PER_CLIENT], seconds=10, event_driven=False, publish_all=True)
        ET.SubElement(g, "PI", {"Name": "Prefix", "Value": f"c{j}/"})           # which group a sample belongs to; the stamp: when it was made
        build.groups[f"c{j}"] = [p[len(base) + 1:] if p.startswith(base + "/") else p[len(srv) + 1:] for p in pts[i:i + PER_CLIENT]]
    return s, ins


def group_points(cfg, rooms, tr):
    """{group: [points]} as the trace carries them for TRACE=tr (benchlib.BenchSim)."""
    build(cfg, rooms, tr)
    return build.groups


def logs(base_room):
    s = ObjectSet(base_room)
    f = s.folder("Logs")
    t = s.trend_log(f, "T", f"{base_room}/Room/Inputs/T", seconds=10)
    co2 = s.trend_log(f, "CO2", f"{base_room}/Room/Inputs/CO2", seconds=10)
    s.trend_chart(f, "Chart", [t, co2], "Room temperature and CO2")
    return s


if __name__ == "__main__":
    fj = json.load(open(os.path.join(HERE, "floor.json")))
    cfg, rooms = fj["cfg"], fj["rooms"]
    s, ins = build(cfg, rooms)
    s.save(os.path.join(HERE, f"{cfg['floor']}-iot.xml"))
    first = rooms[0]
    logs(f"{cfg['server']}/{cfg['floor']}/{first}").save(os.path.join(HERE, "RoomLogs.xml"))
    json.dump({"room_in": ROOM_IN, "floor_in": FLOOR_IN, "room_tr": ROOM_TR, "floor_tr": FLOOR_TR, "ahu_tr": AHU_TR, "groups": build.groups},
              open(os.path.join(HERE, "iot.json"), "w"), indent=1)
    print(f"{cfg['floor']}-iot.xml: {len(ins)} command points, {len(rooms)} room traces of {len(ROOM_TR)}, floor trace "
          f"{len(FLOOR_TR) + len(AHU_TR)}; RoomLogs.xml for {first}")
