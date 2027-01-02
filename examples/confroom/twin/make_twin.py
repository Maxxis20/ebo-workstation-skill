#!/usr/bin/env python3
"""make_twin.py - the valve loops of the room program on the server, side by side with a plain PI law and an older room program.

    python3 make_twin.py <older Room.aut> <out dir>
    python3 make_twin.py assemble <export of VL> <file to bind>

Writes the programs and import files of a folder <server>/VL: for a room of 300 s and one of 1800 s each
    N  the room program (../Room.aut)     O  the older one     P  the plain law (Plain.aut)
every one with its own copy of the room model, all under the same driver `Drv`: outdoor 0 degC; at 3 h ONE wrong reading of +10 K
(3 s), at 4 h one of -10 K; from 6 h to 8 h outdoor +17 degC (a real warm spell). At 5 h run.ps1 puts every heating valve on 100 % by hand for 180 s.
From 10 h to 12 h it gives every room 3000 W: heating, cooling and heating again. N (and O, if it has the value) waits 30 s between the two in the 300 s room and 120 s in the slow one
(Room/Set/Change_Wait, the time constant / 10 within 30 .. 120 s); the plain law does not wait.
Trace: MQTT client VL_IoT/Mqtt, one group every 10 s, topics "Server 1/VL/<x><tau>/...". See judge.py. To load: import the written files
with the driver, load the .aut programs, bind an export of the folder with `assemble`, import it again, start run.ps1 on the server machine.
"""
import copy, io, json, os, re, shutil, sys
import xml.etree.ElementTree as ET
HERE = os.path.dirname(os.path.abspath(__file__)); CR = os.path.join(HERE, "..")
sys.path.insert(0, CR)
from roomlib import P                                          # noqa: E402
from objects import ObjectSet                                  # noqa: E402
from clone import set_value                                    # noqa: E402

SRV, TAUS, KINDS, WAIT = "/Server 1", (300, 1800), "NOP", {300: 30, 1800: 120}


def plain():
    r = P("Plain"); C = "Ctrl"
    T = r.ri("T", "degC"); man = r.pvr("HV_Man", -1, "%")
    out = {}
    for n, expr in (("Heat", "21-A"), ("Cool", "A-24")):
        e = r.xr(expr, {"A": T}, f"{n}_E", C, "K")
        ip = r.blk("DELR", "", [0], module=C, public=False)
        i = r.xr("(B>0)&(20*B+A>=100)|m?A:A+20*B*F/300", {"A": ip, "B": e, "F": r.tcyc(C), "m": r.xb("M>=0", {"M": man}, "", C)}, "", C)
        i = r.xr("A<0?0:(A>100?100:A)", {"A": i}, f"{n}_I", C, "%"); r.p.wire(i, ip)
        u = r.xr("20*B+A", {"A": i, "B": e}, "", C)
        out[n] = r.xr("A<0?0:(A>100?100:A)", {"A": u}, "", C)
    hv = r.xr("M>=0?M:A", {"M": man, "A": out["Heat"]}, "HV_Cmd", C, "%")
    cv = r.xr("H>0.5?0:A", {"H": hv, "A": out["Cool"]}, "CV_Cmd", C, "%")
    r.ro("HV", hv, "%"); r.ro("CV", cv, "%")
    return r


def driver():
    r = P("Drv"); C = "Out"
    tp = r.blk("DELR", "", [0], module=C, public=False)
    t = r.xr("A+B", {"A": tp, "B": r.tcyc(C)}, "Time", C, "s"); r.p.wire(t, tp)
    w = r.xr("(A>=10800)&(A<10803)?10:((A>=14400)&(A<14403)?0-10:0)", {"A": t}, "Wrong", C, "K")
    r.xr("(A>=21600)&(A<28800)?17:0", {"A": t}, "OT", C, "degC")
    r.xr("A", {"A": r.blk("OpR", "", [80], module=C, public=False)}, "P_Duct", C, "Pa")
    r.xr("A", {"A": r.blk("OpR", "", [18], module=C, public=False)}, "T_Sup", C, "degC")
    r.xr("A", {"A": r.blk("OpR", "", [30], module=C, public=False)}, "RH_Base", C, "%Rh")
    r.xr("A", {"A": r.blk("OpR", "", [420], module=C, public=False)}, "CO2_Out", C, "ppm")
    r.xb("A>=0", {"A": t}, "On", C)
    for tau in TAUS:
        for k in KINDS:
            r.xr("A+B", {"A": r.ri(f"T_{k}{tau}", "degC"), "B": w}, f"Tm_{k}{tau}", C, "degC")
    return r


def assemble(src, dst):
    """Special export of the folder VL with the six programs side by side -> the folder with one pair of programs per loop"""
    tree = ET.parse(src); vl = tree.getroot().find("ExportedObjects").find("OI")
    prog = {o.get("NAME"): o for o in vl.findall("OI")}
    for n, o in prog.items():
        if n != "Drv":
            vl.remove(o)
    for tau in TAUS:
        for k in KINDS:
            d = ET.SubElement(vl, "OI", {"NAME": f"{k}{tau}", "TYPE": "system.base.Folder"})
            for name, o in (("Room", prog[k]), ("Sim", prog[f"Sim{tau}"])):
                o = copy.deepcopy(o); o.set("NAME", name); d.append(o)
                if k in "NO" and name == "Room" and (k == "N" or b"Change_Wait" in ET.tostring(o)):      # older programs without the value: fixed wait
                    set_value(o, "Set", "Change_Wait", WAIT[tau])
    buf = io.BytesIO(); tree.write(buf, encoding="UTF-8", xml_declaration=True)
    text = re.sub(r"(<FileContents\b[^>]*>)([^<]+)(</FileContents>)", r"\1<![CDATA[\2]]>\3", buf.getvalue().decode("utf-8"))
    open(dst, "w", encoding="utf-8", newline="").write(text)                    # program texts as CDATA, as the server writes them


if __name__ == "__main__":
    if sys.argv[1] == "assemble":
        assemble(*sys.argv[2:]); sys.exit()
    old, out = sys.argv[1], sys.argv[2]; os.makedirs(out, exist_ok=True)
    f = lambda n: os.path.join(out, n)
    shutil.copy(os.path.join(CR, "Room.aut"), f("N.aut")); shutil.copy(old, f("O.aut"))
    plain().save(f("P.aut")); driver().save(f("Drv.aut"))
    text = open(os.path.join(CR, "RoomSim.aut"), encoding="latin-1", newline="").read()
    for tau in TAUS:
        t, n = re.subn(r'(\(A-B\)\*C/)300(\}\r?\n#\d+ "Model\\T_Room")', lambda m: f"{m[1]}{tau}{m[2]}", text); assert n == 1
        open(f(f"Sim{tau}.aut"), "w", encoding="latin-1", newline="").write(t)
    B, binds = f"{SRV}/VL", []
    D = f"{B}/Drv/Out/"
    for tau in TAUS:
        for k in KINDS:
            x = f"{k}{tau}"; room, sim = f"{B}/{x}/Room", f"{B}/{x}/Sim"
            binds.append(["VL/Drv/Inputs", f"T_{x}", f"{sim}/Model/T"])
            b = [["T", D + f"Tm_{x}"]]
            if k != "P":
                b += [[n, f"{sim}/Model/{n}"] for n in ("RH", "CO2", "Flow", "Damper")] + [["PIR", D + "On"], ["Sched", D + "On"], ["AHU_Run", D + "On"],
                                                                                         ["T_Sup", D + "T_Sup"], ["P_Duct", D + "P_Duct"]]
            binds += [[f"VL/{x}/Room/Inputs", *y] for y in b]
            b = [["HV", f"{room}/Ctrl/HV_Cmd"], ["CV", f"{room}/Ctrl/CV_Cmd"], ["OT", D + "OT"], ["T_Sup", D + "T_Sup"],
                                 ["VAV_SP", f"{B}/{'N' if k == 'P' else k}{tau}/Room/Air/VAV_Cmd"], ["P_Duct", D + "P_Duct"],
                                 ["RH_Base", D + "RH_Base"], ["CO2_Out", D + "CO2_Out"]]
            binds += [[f"VL/{x}/Sim/Inputs", *y] for y in b]
    json.dump(binds, open(f("binds.json"), "w"), indent=1)
    s = ObjectSet(SRV)
    c = s.obj(s.obj(None, "iot.IoTInterface", "VL_IoT"), "iot.StandardMQTT", "Mqtt", {
        "URL": "127.0.0.1", "EnableTLS": 0, "Enabled": 1, "ValueFormat": "@(Value)", "SubscriptionTopic": "vl/cmd",
        "JsonPtrPointID": "/pointId", "JsonPtrValue": "/value", "ScaleToBaseSIUnit": 0})
    xs = [f"{k}{tau}" for tau in TAUS for k in KINDS]
    man = lambda x: f"{B}/{x}/Room/Set/HV_Man"
    g = s.mqtt_group(c, "In", [man(x) for x in xs] + [f"{B}/{x}/Sim/Test/Gain_W" for x in xs], event_driven=False)
    g.find("PI[@Name='EnableInterval']").set("Value", "0"); ET.SubElement(g, "PI", {"Name": "AllowSubscription", "Value": "1"})
    s.mqtt_group(c, "Tr", [D + n for n in ("Time", "Wrong", "OT")] +
                 [f"{B}/{x}/{n}" for x in xs for n in ("Sim/Model/T_Room", "Room/Ctrl/HV_Cmd", "Room/Ctrl/CV_Cmd", "Room/Set/HV_Man")] +
                 [f"{B}/{x}/Room/Ctrl/Heat_I" for x in xs if x[0] != "O"] + [f"{B}/{x}/Sim/Test/Gain_W" for x in xs] +
                 [f"{B}/N{tau}/Room/Ctrl/Wait_Used" for tau in TAUS], event_driven=False, publish_all=True)
    s.save(f("VL-iot.xml"))
    print(len(binds), "bindings")
