#!/usr/bin/env python3
"""clone.py template.xml rooms.xml - copy the template room (a Special export of one room folder: programs Room
and Sim, graphic Popup, trend logs) once per room of floor.json, as one import file for the floor folder.

Per copy: the folder name, the room's airflow limits (Room/Set/Q_Max, Q_Occ, Q_Stby, Q_Unocc), its wait between
heating and cooling (Room/Set/Change_Wait, s; "change_wait" in rooms.json, 120 when missing) and the model's
area and maximum airflow (Sim/Room/Area, Q_Max). Everything inside a room is bound relative to its folder, so the
copies keep their own wiring; the bindings to the outside (AHU, schedule, floor) are written later
(make_binds.py, ebox.py bind). Program and graphic types (udt.*) are written once and shared by the copies."""
import copy, json, os, re, sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))


def set_value(oi, module, name, value):
    m = next((c for c in oi.iter("OI") if c.get("NAME") == module), None)
    if m is None:
        raise KeyError(f"{oi.get('NAME')}: no module {module}")
    pi = next((p for p in m.findall("PI") if p.get("Name") == name), None)
    if pi is None:
        pi = ET.SubElement(m, "PI", {"Name": name})
    pi.set("Value", str(value))


def main(src, dst, only=None):
    fj = json.load(open(os.path.join(HERE, "floor.json")))
    if only:
        fj["rooms"] = [r for r in fj["rooms"] if r in only]
    rooms = {r["name"]: r for r in fj["cfg"]["rooms"]}
    tree = ET.parse(src); root = tree.getroot()
    objs = root.find("ExportedObjects")
    tpl = objs.find("OI")
    objs.remove(tpl)
    for name in fj["rooms"]:
        r = rooms[name]
        c = copy.deepcopy(tpl)
        c.set("NAME", name)
        c.set("DESCR", f"{r['label']}, {r['people']} seats, {r['area']} m2")
        prog = {o.get("NAME"): o for o in c.findall("OI")}
        for k, v in (("Q_Max", r["q_max"]), ("Q_Occ", r["q_occ"]), ("Q_Stby", r["q_stby"]), ("Q_Unocc", r["q_unocc"]),
                     ("Change_Wait", r.get("change_wait", 120))):
            set_value(prog["Room"], "Set", k, v)
        set_value(prog["Sim"], "Room", "Area", r["area"])
        set_value(prog["Sim"], "Room", "Q_Max", r["q_max"])
        objs.append(c)
    import io
    buf = io.BytesIO(); tree.write(buf, encoding="UTF-8", xml_declaration=True)
    text = re.sub(r"(<FileContents\b[^>]*>)([^<]+)(</FileContents>)", r"\1<![CDATA[\2]]>\3",
                  buf.getvalue().decode("utf-8"))
    text = re.sub(r"(<Script\b[^>]*>)([^<]*?)(</Script>)", r"\1<![CDATA[\2]]>\3", text)
    open(dst, "w", encoding="utf-8", newline="").write(text)
    print(f"{dst}: {len(fj['rooms'])} rooms")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3].split(",") if len(sys.argv) > 3 else None)
