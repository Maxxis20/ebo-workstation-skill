#!/usr/bin/env python3
"""make_stage.py - the stage controllers of AHU01 on the server: one wrong supply air reading, a start, and the swing with little heat asked for.

    python3 make_stage.py <older AHU01.aut> <out dir>
    python3 make_stage.py assemble <export of HT> <file to bind>

Folder <server>/HT as make_twin.py makes it, with the copies and the time table of stage_events.py.
"""
import copy, io, os, re, sys
import xml.etree.ElementTree as ET
import make_twin as M
import stage_events as E
from clone import set_value                                    # noqa: E402  (of ../../confroom, path set by make_twin)
M.KINDS, M.RAW, M.RESETS = "".join(E.COPIES), E.RAW, E.RESETS


def trace():
    B = "/Server 1/HT/"
    return [B + "Drv/Out/Time"] + [B + f"Drv/Out/First_{n}_{k}" for k in "NO" for n in M.WATCH] + \
        [f"{B}{k}/{p}" for k in E.COPIES for p in ("AHU/Operation/Run", "AHU/ST/TV1_Seq", "AHU/ST/SC3_Seq", "AHU/Outputs/TV1_Ctrl", "AHU/ST/HC_Act", "SIM/PLANT/TE2")]


def assemble(src, dst):
    tree = ET.parse(src); top = tree.getroot().find("ExportedObjects").find("OI")
    prog = {o.get("NAME"): o for o in top.findall("OI")}
    for n, o in prog.items():
        if n != "Drv":
            top.remove(o)
    for k, (kind, _dist, sets) in E.COPIES.items():
        d = ET.SubElement(top, "OI", {"NAME": k, "TYPE": "system.base.Folder"})
        for name, f in (("AHU", "AHU" + kind), ("SIM", "SIM")):
            o = copy.deepcopy(prog[f]); o.set("NAME", name); d.append(o)
            if name == "AHU":
                for s, v in sets.items():
                    set_value(o, "ST", s, v)
    buf = io.BytesIO(); tree.write(buf, encoding="UTF-8", xml_declaration=True)
    text = re.sub(r"(<FileContents\b[^>]*>)([^<]+)(</FileContents>)", r"\1<![CDATA[\2]]>\3", buf.getvalue().decode("utf-8"))
    open(dst, "w", encoding="utf-8", newline="").write(text)


if __name__ == "__main__":
    if sys.argv[1] == "assemble":
        assemble(*sys.argv[2:]); sys.exit()
    M.trace = trace
    M.write(*sys.argv[1:3])
