#!/usr/bin/env python3
"""make_twin.py - how long a wrong value must stand before AHU01 stops, measured on the server: this program, the older one, an undisturbed copy.

    python3 make_twin.py <older AHU01.aut> <out dir>
    python3 make_twin.py assemble <export of HT> <file to bind>

Folder <server>/HT: N (this program), O (the older one), U (this program, never disturbed), each with its own plant model SIM, and the driver Drv. Drv
puts wrong values in place of N's and O's inputs for an exact number of its own 1 s cycles and counts the cycles from the first wrong one it sent until
Critical_Alarm, the end of Run and the end of the supply fan command are back at it (First_*; 0 = never). The way there and back is part
of the count: the stop button, which latches in its first cycle, gives that part. To load: import the written files
with the driver, load the .aut programs, bind an export of the folder with `assemble`, import it again, start run.ps1 on the server machine.
"""
import copy, io, json, os, re, shutil, sys
import xml.etree.ElementTree as ET
HERE = os.path.dirname(os.path.abspath(__file__)); AH = os.path.join(HERE, "..")
sys.path[:0] = [HERE, os.path.join(AH, "..", "apartments"), os.path.join(AH, "..", "confroom")]
from aptlib import P                                           # noqa: E402
from events import RAW, RESETS, ANA, BIN                        # noqa: E402
SRV, KINDS = "/Server 1", "NOU"
WATCH = {"Crit": "Alarms/Critical_Alarm", "Run": "Operation/Run", "Fan": "Outputs/TF01_Cmd"}


def num(v):
    return str(v) if v >= 0 else f"0-{-v}"


def driver():
    r = P("Drv"); C = "Out"
    tp = r.blk("DELR", "", [0], module=C, public=False)
    t = r.xr("A+B", {"A": tp, "B": r.tcyc(C)}, "Time", C, "s"); r.p.wire(t, tp)
    r.xb("A<0", {"A": t}, "Off", C)

    def windows(ws):
        on = None
        for a, d in ws:
            w = r.xb(f"(A>={a})&(A<{a + d})", {"A": t}, "", C)
            on = w if on is None else r.xb("a|b", {"a": on, "b": w}, "", C)
        return on
    start = windows([(a, 1) for a, _d, s, _v, who, first in RAW if first])
    cp = r.blk("DELR", "", [0], module=C, public=False)         # cycles since the first wrong value of the event, that one = 1
    c = r.xr("s?1:A+1", {"s": start, "A": cp}, "Count", C); r.p.wire(c, cp)
    for k in "NO":
        for n in WATCH:
            hit = r.xb("a" if n == "Crit" else "!a", {"a": r.bi(f"{n}_{k}")}, "", C)
            fp = r.blk("DELR", "", [0], module=C, public=False)
            f = r.xr("s?0:((B<0.5)&h?A:B)", {"s": start, "h": hit, "A": c, "B": fp}, f"First_{n}_{k}", C); r.p.wire(f, fp)
    for k in KINDS:                                             # the pre-heat pulse lasts 1 s: counted here, the trace would miss it
        pp = r.blk("DELR", "", [0], module=C, public=False)
        n = r.xr("s?0:(p?A+1:A)", {"s": start, "p": r.bi(f"Pre_{k}"), "A": pp}, f"Pre_{k}", C); r.p.wire(n, pp)
    rst = windows([(a, 2) for a in RESETS])
    for sig in ANA + BIN:
        for k in KINDS:
            src = r.ri(f"{sig}_{k}") if sig in ANA else (r.bi(f"{sig}_{k}") if sig != "Time_Schedule" else r.xb("A>=0", {"A": t}, "", C))
            for a, d, s, v, who, _f in RAW:
                if s == sig and k in who:
                    w = r.xb(f"(A>={a})&(A<{a + d})", {"A": t}, "", C)
                    src = r.xr(f"w?{num(v)}:A", {"w": w, "A": src}, "", C) if sig in ANA else r.xb("a|w" if v else "a&!w", {"a": src, "w": w}, "", C)
            if sig in ANA:
                r.xr("A", {"A": src}, f"{sig}_{k}m", C)
            else:
                r.xb("a", {"a": src}, f"{sig}_{k}m", C)
    r.xb("a", {"a": rst}, "Reset", C)
    return r


def binds():
    B, D, out = f"{SRV}/HT", f"{SRV}/HT/Drv/Out/", []
    for mod, pin, src in json.load(open(os.path.join(AH, "binds.json"))):
        if mod.split("/")[1] not in ("AHU", "SIM"):
            continue
        for k in KINDS:
            s = src.replace(f"{SRV}/AHU01/", f"{B}/{k}/")
            if pin in ANA + BIN and mod.startswith("AHU01/AHU"):
                if pin != "Time_Schedule":
                    out.append(["HT/Drv/Inputs", f"{pin}_{k}", s])
                s = D + f"{pin}_{k}m"
            elif pin == "Reset_DI":
                s = D + "Reset"
            elif pin == "Night_Schedule":
                s = D + "Off"
            out.append([mod.replace("AHU01/", f"HT/{k}/", 1), pin, s])
    return out + [["HT/Drv/Inputs", f"{n}_{k}", f"{B}/{k}/AHU/{p}"] for k in "NO" for n, p in WATCH.items()] + \
        [["HT/Drv/Inputs", f"Pre_{k}", f"{B}/{k}/AHU/ST/PreHeat_Pulse"] for k in KINDS]


def trace():
    B = f"{SRV}/HT/"
    return [x.replace("AHU/../", "") for x in [B + "Drv/Out/Time"] + [B + f"Drv/Out/First_{n}_{k}" for k in "NO" for n in WATCH] + [B + f"Drv/Out/Pre_{k}" for k in KINDS] + \
        [B + f"{k}/AHU/{p}" for k in KINDS for p in ("Operation/Run", "Alarms/Critical_Alarm", "Outputs/TV1_Ctrl", "Outputs/TF01_Ctrl", "../SIM/PLANT/TE2")]]


def assemble(src, dst):
    tree = ET.parse(src); top = tree.getroot().find("ExportedObjects").find("OI")
    prog = {o.get("NAME"): o for o in top.findall("OI")}
    for n, o in prog.items():
        if n != "Drv":
            top.remove(o)
    for k in KINDS:
        d = ET.SubElement(top, "OI", {"NAME": k, "TYPE": "system.base.Folder"})
        for name, f in (("AHU", "AHUO" if k == "O" else "AHUN"), ("SIM", "SIM")):
            o = copy.deepcopy(prog[f]); o.set("NAME", name); d.append(o)
    buf = io.BytesIO(); tree.write(buf, encoding="UTF-8", xml_declaration=True)
    text = re.sub(r"(<FileContents\b[^>]*>)([^<]+)(</FileContents>)", r"\1<![CDATA[\2]]>\3", buf.getvalue().decode("utf-8"))
    open(dst, "w", encoding="utf-8", newline="").write(text)


def write(old, out):
    os.makedirs(out, exist_ok=True)
    f = lambda n: os.path.join(out, n)
    shutil.copy(os.path.join(AH, "AHU01.aut"), f("AHUN.aut")); shutil.copy(old, f("AHUO.aut")); shutil.copy(os.path.join(AH, "AHU01-SIM.aut"), f("SIM.aut"))
    driver().save(f("Drv.aut"))
    json.dump(binds(), open(f("binds.json"), "w"), indent=1); json.dump(trace(), open(f("trace.json"), "w"), indent=1)
    from objects import ObjectSet
    s = ObjectSet(SRV)
    c = s.obj(s.obj(None, "iot.IoTInterface", "HT_IoT"), "iot.StandardMQTT", "Mqtt", {
        "URL": "127.0.0.1", "EnableTLS": 0, "Enabled": 1, "ValueFormat": "@(Value)", "ScaleToBaseSIUnit": 0})
    s.mqtt_group(c, "Tr", trace(), event_driven=False, publish_all=True); s.save(f("HT-iot.xml"))
    pub = {p["path"] for p in json.load(open(os.path.join(AH, "io.json")))["states"]}
    print(len(binds()), "bindings,", len(trace()), "points traced; not in io.json's states:", [x for x in trace() if "/AHU/" in x and x.split("/AHU/")[1] not in pub][:6])


if __name__ == "__main__":
    if sys.argv[1] == "assemble":
        assemble(*sys.argv[2:]); sys.exit()
    write(*sys.argv[1:3])
