#!/usr/bin/env python3
"""clone.py - make the copies of the templates and check a read-back (same idea as ../firematrix/clone.py).

    python3 clone.py hpp.xml out.xml        copy the templates in a Special export of <server>/HPP
    python3 clone.py --check hpp.xml        compare a Special export of the deployed folder with the data files

The export holds Site, Price, the pages, and ONE copy (the first entry of heatpumps.json "copies", normally Main)
made the normal way (deploy.sh steps 4-7): <copy>/Ctl, Model, Energy, ONE unit folder `Units/<first heat pump>`
(programs HP and Sim, graphic Popup loaded with Gfx-Load) and ONE tank folder `Tanks/<first tank>` (program Tank);
the pages Overview and Prices are EMPTY graphics (Ws-New). First every drawing goes into the file: the pages and
the template pop-up from their .tgml, with their binding points (values and links) declared from the drawing (the
skill's `ebox.fill_graphics`). No Graphics Editor per page: on the ../firematrix bench it came up blank for every
page after the first; the Gfx-Loaded pop-up is the filled graphic type the empty ones are copied from. Then the unit
folder is copied per entry of heatpumps.json "heatpumps", the tank folder per entry of "tanks", and then the whole
copy folder per further entry of "copies" (Base, the baseline). Every program gets its operator values from
instances.json (unit number, Q_nom, pump range and model fit; tank layers, layer mass, full temperature; the
baseline's Price_En, PV_En, Guard_En = 0); a template is replaced by its own entry. Bindings are NOT written here:
`ebox.py bind` writes binds.json and hmi_binds.json into the result (deploy.sh step 8). Program and graphic types
(udt.*) are written once in the file and shared by the copies.

--check prints programs, bindings, alarm objects, graphics (and any without a drawing) and every operator value that
differs from instances.json; exit 1 on a difference.
"""
import copy, io, json, os, re, sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "scripts"))
import ebox                                                                          # noqa: E402 (skill driver)
load = lambda n: json.load(open(os.path.join(HERE, n)))
CFG = load("heatpumps.json")
F, COPIES = CFG["site"]["folder"], CFG["site"]["copies"]
PAGES = ("Overview", "Prices")                     # make_hmi.py, below <server>/HPP
ALARMS = {"HP": 8, "Tank": 4, "Ctl": 6, "Energy": 1}            # ALARM blocks per program (make_hp, make_tank, make_plant)


def index(root):
    idx = {}

    def walk(e, path):
        for c in e.findall("OI"):
            p = path + "/" + c.get("NAME"); idx[p] = c; walk(c, p)
    walk(root.find("ExportedObjects"), "")
    return idx


def module(prog, name):
    m = next((c for c in prog.findall("OI") if c.get("NAME") == name), None)
    if m is None:
        raise KeyError(f"{prog.get('NAME')}: no module {name}")
    return m


def set_value(prog, key, value):
    mod, name = key.split("/", 1)
    m = module(prog, mod)
    pi = next((p for p in m.findall("PI") if p.get("Name") == name), None)
    if pi is None:
        pi = ET.SubElement(m, "PI", {"Name": name})
    for r in pi.findall("Reference"):                       # an operator value is never bound
        pi.remove(r)
    pi.set("Value", str(int(value)) if float(value) == int(value) else repr(float(value)))


def get_value(prog, key):
    mod, name = key.split("/", 1)
    pi = next((p for p in module(prog, mod).findall("PI") if p.get("Name") == name), None)
    return None if pi is None else pi.get("Value")


def write(tree, dst):
    buf = io.BytesIO(); tree.write(buf, encoding="UTF-8", xml_declaration=True)
    text = re.sub(r"(<FileContents\b[^>]*>)([^<]+)(</FileContents>)", r"\1<![CDATA[\2]]>\3", buf.getvalue().decode("utf-8"))
    text = re.sub(r"(<Script\b[^>]*>)([^<]*?)(</Script>)", r"\1<![CDATA[\2]]>\3", text)
    open(dst, "w", encoding="utf-8", newline="").write(text)


def one_template(idx, path, src):
    holder = idx.get(path)
    if holder is None:
        raise SystemExit(f"{src}: no folder {path}")
    tpls = holder.findall("OI")
    if len(tpls) != 1:
        raise SystemExit(f"{src}: {path} holds {len(tpls)} objects; deploy.sh leaves ONE template there")
    return holder, tpls[0]


def fill_graphics(root):
    """Every page's drawing and the template pop-up's from their .tgml into the file (before the unit folder is
    copied: the copies share the pop-up's graphic type). Returns the number of graphics written."""
    rd = lambda p: open(os.path.join(HERE, p + ".tgml"), "rb").read()
    pages = {f"{F}/{p}": rd(p) for p in PAGES}
    pages[f"{F}/{COPIES[0]}/Units/{CFG['heatpumps'][0]['id']}/Popup"] = rd("Popup")
    return ebox.fill_graphics(root, pages)


def clone(src, dst):
    vals = load("instances.json")["values"]
    tree = ET.parse(src); root = tree.getroot()
    idx = index(root)
    first = COPIES[0]
    made = {"graphics": fill_graphics(root)}
    for kind, ids, progs in (("Units", [h["id"] for h in CFG["heatpumps"]], ["HP", "Sim"]),
                             ("Tanks", [t["id"] for t in CFG["tanks"]], ["Tank"])):
        holder, tpl = one_template(idx, f"/{F}/{first}/{kind}", src)
        for p in progs:
            if next((o for o in tpl.findall("OI") if o.get("NAME") == p), None) is None:
                raise SystemExit(f"template {kind}/{tpl.get('NAME')}: no {p}")
        holder.remove(tpl)
        for i in ids:
            c = copy.deepcopy(tpl); c.set("NAME", i); holder.append(c)
        made[kind] = len(ids)
    main = idx.get(f"/{F}/{first}")
    parent = idx[f"/{F}"]
    for cp in COPIES[1:]:                                         # the baseline: a copy of the finished first copy
        old = next((o for o in parent.findall("OI") if o.get("NAME") == cp), None)
        if old is not None:
            parent.remove(old)
        c = copy.deepcopy(main); c.set("NAME", cp); parent.append(c)
    idx = index(root)
    n = 0
    for path, vs in vals.items():
        prog = idx.get("/" + path)
        if prog is None:
            raise SystemExit(f"{dst}: no program /{path} after cloning")
        for key, v in vs.items():
            set_value(prog, key, v); n += 1
    write(tree, dst)
    print(f"{dst}: {made['graphics']} drawings written; copies {', '.join(COPIES)}; per copy {made['Units']} unit "
          f"folders, {made['Tanks']} tank folders (each from its first entry); {n} operator values")


def check(src):
    inst, binds = load("instances.json"), load("binds.json")
    hb = load("hmi_binds.json") if os.path.exists(os.path.join(HERE, "hmi_binds.json")) else []
    root = ET.parse(src).getroot()
    idx = index(root)
    progs = {p for p, o in idx.items() if any(pi.get("Name") == "Task" for pi in o.findall("PI"))}
    refs = sum(1 for o in idx.values() for pi in o.findall("PI") if pi.find("Reference") is not None)
    alarms = sum(1 for o in idx.values() if (o.get("TYPE") or "").startswith("alarm."))
    graphics = [p for p, o in idx.items() if p.rsplit("/", 1)[-1] in PAGES + ("Popup",)
                and (o.get("TYPE") or "").startswith("udt.") and p not in progs]
    tt = root.find("Types")
    types = {t.get("Name"): t for t in (list(tt) if tt is not None else [])}
    drawn = lambda t: t is not None and any(par.get("Name") == "FILE" and (par.findtext("InitValue/FileContents") or
                                                                         "").strip() for par in t.iter("Parameter"))
    empty = [p for p in graphics if not drawn(types.get(idx[p].get("TYPE")))]
    want = {"/" + p for p, _a, _c, _cp in inst["programs"]}
    nh, nt, nc = len(CFG["heatpumps"]), len(CFG["tanks"]), len(COPIES)
    want_al = nc * (ALARMS["HP"] * nh + ALARMS["Tank"] * nt + ALARMS["Ctl"] + ALARMS["Energy"])
    print(f"programs {len(progs)} (want {len(want)}), missing {sorted(want - progs)[:5]}")
    print(f"references {refs} (bindings in binds.json {len(binds)}, graphics {len(hb)}; plus each program's Task and "
          f"each alarm's monitored variable)")
    print(f"alarm objects {alarms} (want {want_al}), graphics {len(graphics)} (want {len(PAGES)} pages + "
          f"{nc * nh} pop-ups), graphics without a drawing {len(empty)}" + (f" {empty[:4]}" if empty else ""))
    bad = []
    for path, vs in inst["values"].items():
        o = idx.get("/" + path)
        if o is None:
            bad.append(f"{path}: missing"); continue
        for k, v in vs.items():
            try:
                got = get_value(o, k)
            except KeyError as e:
                got = None; bad.append(f"{path}/{k}: {e}"); continue
            if got is None or abs(float(got) - float(v)) > 1e-6:
                bad.append(f"{path}/{k}: {got} (want {v})")
    unbound = []
    for obj, pt, _tgt in binds + hb:
        o = idx.get("/" + obj)
        pi = None if o is None else next((p for p in o.findall("PI") if p.get("Name") == pt), None)
        if pi is None or pi.find("Reference") is None:
            unbound.append(f"{obj}/{pt}")
    print(f"operator values: {sum(len(v) for v in inst['values'].values())} checked, {len(bad)} differ")
    for b in bad[:20]:
        print("  " + b)
    print(f"binding points without a reference: {len(unbound)}" + (f" (first: {unbound[:5]})" if unbound else ""))
    return (not bad and not unbound and not empty and progs >= want and alarms >= want_al
            and len(graphics) >= len(PAGES) + nc * nh)


if __name__ == "__main__":
    if sys.argv[1] == "--check":
        sys.exit(0 if check(sys.argv[2]) else 1)
    clone(sys.argv[1], sys.argv[2])
