#!/usr/bin/env python3
"""keep_values.py save <special export.xml> <values.json> | restore <values.json> [--dry]

Operator values survive a redeploy. deploy.sh exports the site folder in Special mode before
it replaces anything; `save` reads every operator value (the public PVR / PVB / PVI of every program: limits,
delays, enables, manual values; parameter blocks ARE in an export, findings "Bindings") with its path below the
site folder. After the new import `restore` writes them back through the MQTT harness (benchlib.Live.set), only for
programs that still exist, and reads them back. Test values of the models (module Test) are not kept on purpose:
a redeploy starts the bench clean. Trend logs inside an apartment folder are kept by deploy.sh, which no longer
deletes existing apartment folders (it imports only the new ones), so their history stays.
"""
import json, os, sys
import xml.etree.ElementTree as ET
HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(HERE, "apartments.json")))


def writable():
    """{program kind: set of 'Module/Signal'} of operator values, from the *_io.json files."""
    out = {}
    for f in ("apt_io.json", "sub_io.json", "fan_io.json"):
        for prog, sig in json.load(open(os.path.join(HERE, f))).items():
            out[prog] = {k for k, t in sig.items() if t in ("PVR", "PVB", "PVI") and not k.startswith("Test/")}
    out["Bldg"] = {k for k, t in json.load(open(os.path.join(HERE, "bldg_io.json"))).items() if t in ("PVR", "PVB", "PVI")}
    return out


def save(xml, dst):
    keep, vals = writable(), {}
    root = ET.parse(xml).getroot().find("ExportedObjects")

    def walk(e, path):
        for o in e.findall("OI"):
            p = f"{path}/{o.get('NAME')}" if path else o.get("NAME")
            name = o.get("NAME")
            if name in keep:                                         # a program: its modules hold the values
                for m in o.findall("OI"):
                    for pi in m.findall("PI"):
                        k = f"{m.get('NAME')}/{pi.get('Name')}"
                        if k in keep[name] and pi.get("Value") is not None:
                            try:
                                vals[f"{p}/{k}"] = float(pi.get("Value"))
                            except ValueError:
                                pass
            walk(o, p)
    walk(root, "")
    site = CFG["site"] + "/"
    vals = {k[len(site):] if k.startswith(site) else k: v for k, v in vals.items()}
    json.dump(vals, open(dst, "w"), indent=0)
    print(f"{dst}: {len(vals)} operator values")


def restore(src, dry=False):
    vals = json.load(open(src))
    if dry:
        print(f"would write {len(vals)} values"); return
    from benchlib import Live
    b = Live()
    b.set(vals)
    import time; time.sleep(20)
    s = b.snap_all()
    bad = {k: (v, s.get(k)) for k, v in vals.items() if k in s and abs(s[k] - v) > 1e-6}
    print(f"restored {len(vals)} values, {len(bad)} differ on read-back" + (f": {list(bad.items())[:10]}" if bad else ""))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    if sys.argv[1] == "save":
        save(sys.argv[2], sys.argv[3])
    else:
        restore(sys.argv[2], "--dry" in sys.argv)
