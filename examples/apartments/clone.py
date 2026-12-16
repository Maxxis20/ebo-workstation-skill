#!/usr/bin/env python3
"""clone.py template.xml apts.xml [--stage S2] [--only A11,...] - copy the template apartment (a Special export of
ONE apartment folder: programs Apt and Sim, graphic Popup, trend logs Logs) once per apartment of apartments.json,
as one import file for the Apts folder.

Per copy: the folder name and description (id, stair, floor, side, area: no names), and the model's values of that
apartment (Sim/Apt/Area, Top_End, Balance, Occupants, Occ_W, South, Use_Shift, Batt_Start, Seed; the same function
the offline bench uses, benchlib.sim_params). The control program Apt is the same in every copy: nothing in it is
apartment specific. An apartment whose sensor comes over MQTT ("bindings": {"sensor": "mqtt"}) gets its folder
Sensor of values with its device EUI as foreign address (make_iot.sensors). Everything inside a folder is bound
relative to it, so the copies keep their own wiring; the bindings to the outside are written afterwards for all of them (make_binds.py, ebox.py bind). Program and graphic
types (udt.*) are written once in the file and shared by every copy."""
import copy, io, os, re, sys
import xml.etree.ElementTree as ET
from benchlib import CFG, sim_params
from make_binds import apartments
from make_iot import sensors


def set_value(prog, module, name, value):
    m = next((c for c in prog.iter("OI") if c.get("NAME") == module), None)
    if m is None:
        raise KeyError(f"{prog.get('NAME')}: no module {module}")
    pi = next((p for p in m.findall("PI") if p.get("Name") == name), None)
    if pi is None:
        pi = ET.SubElement(m, "PI", {"Name": name})
    pi.set("Value", str(value))


def main(src, dst, apts):
    tree = ET.parse(src); root = tree.getroot()
    objs = root.find("ExportedObjects")
    tpl = objs.find("OI")
    objs.remove(tpl)
    for a in apts:
        c = copy.deepcopy(tpl)
        c.set("NAME", a["id"])
        c.set("DESCR", f"Apartment {a['id']}: stair {a['stair']}, floor {a['floor']}, {a['side']} side, "
                       f"{a['area_m2']} m2, riser {a['riser']}")
        prog = {o.get("NAME"): o for o in c.findall("OI")}
        for k, v in sim_params(a).items():
            mod, name = k.split("/")
            set_value(prog["Sim"], mod, name, v)
        # the real sensor path: a Sensor folder of values (MQTT) only where apartments.json says so; a template
        # that has one brings the template's device id, so it is always taken out first
        for o in [o for o in c.findall("OI") if o.get("NAME") == "Sensor"]:
            c.remove(o)
        vs, _clients = sensors([a])
        if vs:
            for o in vs[a["id"]].top.findall("OI"):
                c.append(o)
        objs.append(c)
    buf = io.BytesIO(); tree.write(buf, encoding="UTF-8", xml_declaration=True)
    text = re.sub(r"(<FileContents\b[^>]*>)([^<]+)(</FileContents>)", r"\1<![CDATA[\2]]>\3",
                  buf.getvalue().decode("utf-8"))
    text = re.sub(r"(<Script\b[^>]*>)([^<]*?)(</Script>)", r"\1<![CDATA[\2]]>\3", text)
    open(dst, "w", encoding="utf-8", newline="").write(text)
    print(f"{dst}: {len(apts)} apartments ({', '.join(a['id'] for a in apts)})")


if __name__ == "__main__":
    only = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else None
    stage = sys.argv[sys.argv.index("--stage") + 1] if "--stage" in sys.argv else None
    main(sys.argv[1], sys.argv[2], apartments(only, stage))
