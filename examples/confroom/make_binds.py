#!/usr/bin/env python3
"""make_binds.py - every binding of the floor, as [object below the server, binding point, absolute target] for
`ebox.py bind` (printed as JSON). Sources: floor.json (programs: rooms' inputs, the models, the floor program),
plan_binds.json (the floor plan page), popup_binds.json (the room pop-up, relative to the room folder; the same
names in every room). A target 'link:<path>' is an object (a graphic's Link): written as '<path>/'."""
import json, os
HERE = os.path.dirname(os.path.abspath(__file__))
fj = json.load(open(os.path.join(HERE, "floor.json")))
cfg, rooms, b = fj["cfg"], fj["rooms"], fj["binds"]
srv, fl = cfg["server"], cfg["floor"]
out = [list(x) for x in b["Floor"]]
for r in rooms:
    out += [list(x) for x in b["rooms"][r]]


def tgt(t, base):
    link = t.startswith("link:")
    t = t[5:] if link else t
    if not t.startswith("/"):
        t = f"{base}/{t}"
    return t + "/" if link else t


p = os.path.join(HERE, "plan_binds.json")
if os.path.exists(p):
    for name, t in json.load(open(p)).items():
        room = next((r for r in rooms if f"/{fl}/{r}/" in t[5:] + "/" or f"/{fl}/{r}/" in t + "/"), None)
        if any(f"/{fl}/{x}/" in t for x in [r["name"] for r in cfg["rooms"] if r["name"] not in rooms]):
            continue                                          # a room not on this (--only) floor
        out.append([f"{fl}/Plan", name, tgt(t, f"{srv}/{fl}")])
p = os.path.join(HERE, "popup_binds.json")
if os.path.exists(p):
    pb = json.load(open(p))
    for r in rooms:
        for name, t in pb.items():
            out.append([f"{fl}/{r}/Popup", name, tgt(t, f"{srv}/{fl}/{r}")])
print(json.dumps(out, indent=0))
