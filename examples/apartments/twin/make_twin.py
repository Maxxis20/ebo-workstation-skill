#!/usr/bin/env python3
"""make_twin.py - the PI loops of the apartment block on the server: this program, an older one and a plain PI law side by side.

    python3 make_twin.py <folder with the older Sub.aut and Fan.aut> <out dir>
    python3 make_twin.py assemble <export of AT> <file to bind>

Folder <server>/AT: N, O, P with the programs Sub, SubSim, Fan, FanSim each (N = ../Sub.aut and ../Fan.aut, O = the older ones, P = the plain law
Plain.aut in place of Sub and Fan, with the set values of N), and the driver Drv, which puts the readings of events.py in place of the measured
ones, by its own cycles; run.ps1 stops and starts the fans. Every program has its own copy of the plant. Trace: client AT_IoT/Mqtt, one group every 10 s. See judge.py. To load: import the written files
with the driver, load the .aut programs, bind an export of the folder with `assemble`, import it again, start run.ps1 on the server machine.
"""
import copy, io, json, os, re, shutil, sys
import xml.etree.ElementTree as ET
HERE = os.path.dirname(os.path.abspath(__file__)); AP = os.path.join(HERE, "..")
sys.path[:0] = [AP, HERE]
from aptlib import P                                           # noqa: E402
from events import EVENTS                                      # noqa: E402
SRV, KINDS = "/Server 1", "NOP"
MEAS = {"TS": "SubSim/Model/TS", "TDHW": "SubSim/Model/TDHW", "P": "FanSim/Model/P"}
REST = "TR TRP Main_M DHW_M R_AN R_AS R_BN R_BS R_CN R_CS".split()
CONST = dict(OT=-5, Hour=12, WDay=2, Day_Num=1, Month_Num=1, Hour_Num=1, Warp=1)


def plain():
    r = P("Plain"); C = "Ctrl"
    for mv, sp, g, ti, lo, rng, out in (("TS", "TS_SP", 2, 60, 0, (0, 120), "TV1"), ("TDHW", "DHW_SP", 3, 30, 0, (0, 120), "TV2"),
                                        ("P", "P_SP", 0.2, 20, 20, (-50, 1000), "Speed")):
        a, b = r.ri(mv), r.ri(sp)
        gp = r.blk("DELR", "", [0], module=C, public=False)     # last good reading
        good = r.xr(f"(A>={rng[0]})&(A<={rng[1]})?A:B" if rng[0] >= 0 else f"(A+{-rng[0]}>=0)&(A<={rng[1]})?A:B", {"A": a, "B": gp}, f"{mv}_Good", C)
        r.p.wire(good, gp)
        e = r.xr("A-B", {"A": b, "B": good}, f"{out}_E", C)
        ip = r.blk("DELR", "", [0], module=C, public=False)
        i = r.xr(f"((B>0)&({g}*B+A>=100))|((B<0)&({g}*B+A<={lo}))?A:A+{g}*B*F/{ti}", {"A": ip, "B": e, "F": r.tcyc(C)}, "", C)
        if out == "Speed":                                      # its fan stops with N's and starts from the output there is, at least the minimum
            run = r.bi("Run"); was = r.blk("DELB", "", [0], module=C, public=False); r.p.wire(run, was)
            up = r.blk("DELR", "", [0], module=C, public=False)
            i = r.xr(f"w?A:((U<{lo}?{lo}:U)-{g}*B)", {"w": was, "A": i, "U": up, "B": e}, f"{out}_I", C); r.p.wire(i, ip)
        else:
            i = r.xr("A<0?0:(A>100?100:A)", {"A": i}, f"{out}_I", C); r.p.wire(i, ip)
        u = r.xr(f"{g}*B+A", {"A": i, "B": e}, "", C)
        if out == "Speed":
            u = r.xr(f"s?(A<{lo}?{lo}:(A>100?100:A)):0", {"s": run, "A": u}, out, C, "%"); r.p.wire(u, up)
        else:
            r.xr(f"A<{lo}?{lo}:(A>100?100:A)", {"A": u}, out, C, "%")
    r.xb("A>=0", {"A": r.tcyc(C)}, "On", C)
    return r


def driver():
    r = P("Drv"); C = "Out"
    tp = r.blk("DELR", "", [0], module=C, public=False)
    t = r.xr("A+B", {"A": tp, "B": r.tcyc(C)}, "Time", C, "s"); r.p.wire(t, tp)
    for n, v in CONST.items():
        r.xr("A", {"A": r.blk("OpR", "", [v], module=C, public=False)}, n, C)
    r.xb("A<0", {"A": t}, "Off", C)
    # the reading of a signal: On_<sig> while an event runs, Val_<sig> its value
    for sig in ("TS", "TDHW", "P", "Shift"):
        on = val = None
        for a, d, s, v, _ in EVENTS:
            if s != sig:
                continue
            w = r.xb(f"(A>={a})&(A<{a + d})", {"A": t}, "", C)
            on = w if on is None else r.xb("a|b", {"a": on, "b": w}, "", C)
            val = r.xr(f"w?{v if v >= 0 else f'0-{-v}'}:0", {"w": w}, "", C) if val is None else r.xr(f"w?{v if v >= 0 else f'0-{-v}'}:A", {"w": w, "A": val}, "", C)
        if sig == "Shift":
            r.xr("A", {"A": val}, "Shift", C); continue
        o, v = r.xb("a", {"a": on}, f"On_{sig}", C), r.xr("A", {"A": val}, f"Val_{sig}", C)
        for k in KINDS:
            r.xr("w?B:A", {"w": o, "B": v, "A": r.ri(f"{sig}_{k}")}, f"{sig}_{k}m", C)
    return r


def binds():
    B, D, out = f"{SRV}/AT", f"{SRV}/AT/Drv/Out/", []
    for k in KINDS:
        K = f"{B}/{k}/"
        out += [["AT/Drv/Inputs", f"{s}_{k}", K + p] for s, p in MEAS.items()]
        if k == "P":
            c = [["TS", D + "TS_Pm"], ["TDHW", D + "TDHW_Pm"], ["P", D + "P_Pm"], ["TS_SP", f"{B}/N/Sub/TV1/TS_SP"],
                 ["DHW_SP", f"{B}/N/Sub/DHW/DHW_SP_Act"], ["P_SP", f"{B}/N/Fan/Ctrl/SP_Act"], ["Run", f"{B}/N/Fan/Ctrl/Run_Cmd"]]
            out += [["AT/P/Plain/Inputs", *x] for x in c]
            s, f = K + "Plain/Ctrl/", K + "Plain/Ctrl/"
            act = [["TV1", s + "TV1"], ["TV2", s + "TV2"], ["P1", s + "On"], ["P2", s + "On"]]; fan = [["Speed", f + "Speed"], ["Run", f"{B}/N/Fan/Ctrl/Run_Cmd"]]
        else:
            c = [["TS", D + f"TS_{k}m"], ["TDHW", D + f"TDHW_{k}m"], ["Shift", D + "Shift"]] + [[n, D + n] for n in CONST]
            out += [[f"AT/{k}/Sub/Inputs", *x] for x in c + [[n, f"{K}SubSim/Model/{n}"] for n in REST]]
            out += [[f"AT/{k}/Fan/Inputs", *x] for x in (["P", D + f"P_{k}m"], ["OT", D + "OT"], ["Hour", D + "Hour"], ["Warp", D + "Warp"], ["VFD_Fault", D + "Off"])]
            act = [["TV1", K + "Sub/TV1/TV1_Cmd"], ["TV2", K + "Sub/DHW/TV2_Cmd"], ["P1", K + "Sub/TV1/P1_Cmd"], ["P2", K + "Sub/DHW/P2_Cmd"]]
            fan = [["Speed", K + "Fan/Ctrl/Speed_Cmd"], ["Run", K + "Fan/Ctrl/Run_Cmd"]]
        out += [[f"AT/{k}/SubSim/Inputs", *x] for x in act + [["Warp", D + "Warp"]]] + [[f"AT/{k}/FanSim/Inputs", *x] for x in fan]
        out += [[f"AT/{k}/SubSim/Inputs", n, D + v] for n, v in (("T_A11", "RT"), ("F_A11", "FL"), ("H_A11", "HO"))]
    return out


def trace():
    B, t = f"{SRV}/AT", [f"{SRV}/AT/Drv/Out/{n}" for n in ("Time", "Shift")]
    for k in KINDS:
        s = f"{B}/{k}/Plain/Ctrl/" if k == "P" else None
        t += [s + n for n in ("TV1", "TV2", "Speed")] if s else [f"{B}/{k}/Sub/TV1/TV1_Cmd", f"{B}/{k}/Sub/DHW/TV2_Cmd", f"{B}/{k}/Fan/Ctrl/Speed_Cmd", f"{B}/{k}/Sub/TV1/HL_Trip"]
        t += [f"{B}/{k}/SubSim/Model/TS_True", f"{B}/{k}/SubSim/Model/TDHW", f"{B}/{k}/FanSim/Model/P"]
    return t


def assemble(src, dst):
    """Special export of the folder AT with the programs side by side -> the folder with N, O and P"""
    tree = ET.parse(src); at = tree.getroot().find("ExportedObjects").find("OI")
    prog = {o.get("NAME"): o for o in at.findall("OI")}
    for n, o in prog.items():
        if n != "Drv":
            at.remove(o)
    for k in KINDS:
        d = ET.SubElement(at, "OI", {"NAME": k, "TYPE": "system.base.Folder"})
        for name, f in ([("Plain", "Plain")] if k == "P" else [("Sub", f"Sub{k}"), ("Fan", f"Fan{k}")]) + [("SubSim", "SubSim"), ("FanSim", "FanSim")]:
            o = copy.deepcopy(prog[f]); o.set("NAME", name); d.append(o)
    buf = io.BytesIO(); tree.write(buf, encoding="UTF-8", xml_declaration=True)
    text = re.sub(r"(<FileContents\b[^>]*>)([^<]+)(</FileContents>)", r"\1<![CDATA[\2]]>\3", buf.getvalue().decode("utf-8"))
    open(dst, "w", encoding="utf-8", newline="").write(text)


CONST.update(RT=21, FL=2, HO=1)                                 # room, water flow and hot water flow of the one flat that is fed; the others 0

if __name__ == "__main__":
    if sys.argv[1] == "assemble":
        assemble(*sys.argv[2:]); sys.exit()
    old, out = sys.argv[1:3]; os.makedirs(out, exist_ok=True)
    f = lambda n: os.path.join(out, n)
    for k, d in (("N", AP), ("O", old)):
        for n in ("Sub", "Fan"):
            shutil.copy(os.path.join(d, n + ".aut"), f(f"{n}{k}.aut"))
    for n in ("SubSim", "FanSim"):
        shutil.copy(os.path.join(AP, n + ".aut"), f(n + ".aut"))
    plain().save(f("Plain.aut")); driver().save(f("Drv.aut"))
    b = [x for x in binds() if not (x[0].split("/")[-2] in ("Sub", "Fan") and x[1] in ("RT", "FL", "HO"))]
    json.dump(b, open(f("binds.json"), "w"), indent=1); json.dump(trace(), open(f("trace.json"), "w"), indent=1)
    sys.path.insert(0, os.path.join(AP, "..", "confroom"))
    from objects import ObjectSet
    s = ObjectSet(SRV)
    c = s.obj(s.obj(None, "iot.IoTInterface", "AT_IoT"), "iot.StandardMQTT", "Mqtt", {
        "URL": "127.0.0.1", "EnableTLS": 0, "Enabled": 1, "ValueFormat": "@(Value)", "SubscriptionTopic": "at/cmd",
        "JsonPtrPointID": "/pointId", "JsonPtrValue": "/value", "ScaleToBaseSIUnit": 0})
    g = s.mqtt_group(c, "In", [f"{SRV}/AT/{k}/Fan/Set/Mode_Ovr" for k in "NO"], event_driven=False)
    g.find("PI[@Name='EnableInterval']").set("Value", "0"); ET.SubElement(g, "PI", {"Name": "AllowSubscription", "Value": "1"})
    s.mqtt_group(c, "Tr", trace(), event_driven=False, publish_all=True)
    s.save(f("AT-iot.xml")); print(len(b), "bindings,", len(trace()), "points traced")
