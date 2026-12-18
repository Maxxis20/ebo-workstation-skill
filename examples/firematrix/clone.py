#!/usr/bin/env python3
"""clone.py - make the copies of the two templates and check a read-back (same idea as ../confroom/clone.py).

    python3 clone.py fire.xml out.xml        copy the templates in a Special export of <server>/Fire
    python3 clone.py --check fire.xml        compare a Special export of the deployed folder with the data files

The export holds Cause, Plant, DTest, the pages, and ONE copy of each repeated thing made the normal way (deploy.sh
steps 4 and 5): `Effects/<first effect>` (program Effect) and `Dampers/<first damper>` (programs Damper and Sim,
graphic Popup). Per entry of effects.json the effect folder is copied, per entry of dampers.json the damper folder;
per entry of stairs.json (stretch) the stair folder (programs Stair and Sim);
every copy gets its operator values from instances.json (the matrix column `Matrix/Cell_<k>`, `Matrix/FF_<k>`, the
merge rule, feedback times ...; the damper's index, zone, commissioning and model travel times). The template itself
is replaced by its own entry. Bindings are NOT written here: `ebox.py bind` writes binds.json and hmi_binds.json
into the result (deploy.sh step 8), and any binding the template had (stage 1: the damper bound to Fire/Stim) is
replaced there, since binds.json covers every input of every copy. Program and graphic types (udt.*) are written
once in the file and shared by the copies.

--check prints programs, bindings, alarm objects and every operator value that differs from instances.json.
"""
import base64, copy, gzip, io, json, os, re, sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "scripts"))
import ebox                                                                          # noqa: E402 (skill driver)
load = lambda n: json.load(open(os.path.join(HERE, n)))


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


PAGES = ("Matrix", "Overview", "Tests", "Firefighter")      # <folder>/<page> from <page>.tgml; Popup per damper


def fill_graphics(root, F, first_damper):
    """Every page's drawing from its .tgml into the import file (skill: ebox.py fill_graphics), so no page needs
    the Graphics Editor: it came up blank for every page after the first on the bench. Its binding points (values
    and links) are declared from the drawing's own Bind / Link names."""
    pages = {f"{F}/{p}": open(os.path.join(HERE, p + ".tgml"), "rb").read() for p in PAGES}
    pages[f"{F}/Dampers/{first_damper}/Popup"] = open(os.path.join(HERE, "Popup.tgml"), "rb").read()
    return ebox.fill_graphics(root, pages)


def clone(src, dst):
    E, D = load("effects.json"), load("dampers.json")["dampers"]
    F = E["site"]["folder"]
    vals = load("instances.json")["values"]
    tree = ET.parse(src); root = tree.getroot()
    idx = index(root)
    made = {"graphics": fill_graphics(root, F, D[0]["id"])}
    kinds = [("Effects", [e["id"] for e in E["effects"]], ["Effect"]), ("Dampers", [d["id"] for d in D], ["Damper", "Sim"])]
    if os.path.exists(os.path.join(HERE, "stairs.json")):                     # stretch: stair pressurisation
        kinds.append(("Stairs", [st["id"] for st in load("stairs.json")["stairs"]], ["Stair", "Sim"]))
    for kind, ids, progs in kinds:
        holder = idx.get(f"/{F}/{kind}")
        if holder is None:
            raise SystemExit(f"{src}: no folder /{F}/{kind}")
        tpls = holder.findall("OI")
        if len(tpls) != 1:
            raise SystemExit(f"{src}: /{F}/{kind} holds {len(tpls)} objects; deploy.sh leaves ONE template there")
        tpl = tpls[0]
        holder.remove(tpl)
        for i in ids:
            c = copy.deepcopy(tpl)
            c.set("NAME", i)
            for p in progs:
                prog = next((o for o in c.findall("OI") if o.get("NAME") == p), None)
                if prog is None:
                    raise SystemExit(f"template {kind}/{tpl.get('NAME')}: no {p}")
                for key, v in vals[f"{F}/{kind}/{i}/{p}"].items():
                    set_value(prog, key, v)
            holder.append(c)
        made[kind] = len(ids)
    write(tree, dst)
    print(f"{dst}: " + ", ".join(f"{n} {k} folders" for k, n in made.items()) + " (each from its first entry)")


def check(src):
    inst, binds = load("instances.json"), load("binds.json")
    hb = load("hmi_binds.json") if os.path.exists(os.path.join(HERE, "hmi_binds.json")) else []
    root = ET.parse(src).getroot()
    idx = index(root)
    progs = [p for p, o in idx.items() if any(pi.get("Name") == "Task" for pi in o.findall("PI"))]
    refs = sum(1 for o in idx.values() for pi in o.findall("PI") if pi.find("Reference") is not None)
    alarms = sum(1 for o in idx.values() if (o.get("TYPE") or "").startswith("alarm."))
    folder = lambda p: (idx.get(p.rsplit("/", 1)[0]) is not None and
                        idx[p.rsplit("/", 1)[0]].get("TYPE") == "system.base.Folder")
    graphics = [p for p, o in idx.items() if p.rsplit("/", 1)[-1] in ("Popup", "Matrix", "Overview", "Tests",
                                                                      "Firefighter") and folder(p)]
    want = {"/" + p for p, _a, _c in inst["programs"]}
    E, Z, D = load("effects.json")["effects"], load("zones.json")["zones"], load("dampers.json")["dampers"]
    n_st = len(load("stairs.json")["stairs"]) if os.path.exists(os.path.join(HERE, "stairs.json")) else 0
    print(f"programs {len(progs)} (want {len(want)}), missing {sorted(want - set(progs))[:5]}")
    print(f"references {refs} (bindings in binds.json {len(binds)}, graphics {len(hb)}; plus each program's Task and "
          f"each alarm's monitored variable)")
    print(f"alarm objects {alarms} (want {2 * len(Z) + 3 + 2 * len(E) + 5 * len(D) + 2 * n_st}), graphics {len(graphics)} (want 4 pages + one pop-up per damper)")
    bad = []
    for path, vs in inst["values"].items():
        o = idx.get("/" + path)
        if o is None:
            bad.append(f"{path}: missing"); continue
        for k, v in vs.items():
            got = get_value(o, k)
            if got is None or abs(float(got) - float(v)) > 1e-6:
                bad.append(f"{path}/{k}: {got} (want {v})")
    print(f"operator values: {sum(len(v) for v in inst['values'].values())} checked, {len(bad)} differ")
    for b in bad[:20]:
        print("  " + b)
    return not bad and set(progs) >= want


if __name__ == "__main__":
    if sys.argv[1] == "--check":
        sys.exit(0 if check(sys.argv[2]) else 1)
    clone(sys.argv[1], sys.argv[2])
