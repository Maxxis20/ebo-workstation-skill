#!/usr/bin/env python3
"""make_binds.py - from the four data files: the program instances, their operator values and every binding.

    instances.json  {"programs": [[path below the server, aut file, cycle s], ...],
                     "values": {program path: {signal: value}}}: the matrix column of each Effect copy
                     (Matrix/Cell_<k>, Matrix/FF_<k>), its merge rule, normal command, feedback times,
                     prerequisites, restart step; each DAMPER copy's index, zone and commissioning times; each damper
                     model's travel times. clone.py writes these into the copies on the server; the offline bench
                     sets them the same way. Editing matrix.csv changes this file only, never a .aut.
    binds.json      [[object below the server, binding point, absolute target], ...] for `ebox.py bind`
                    (same form as ../confroom and ../apartments).

Tree below <server>/<folder> (folder "Fire"):
    Cause, Plant, DTest                         programs
    Effects/<effect id>/Effect                  one Effect copy per column of the matrix (29)
    Dampers/<damper id>/Damper, /Sim            one DAMPER copy and its model per damper (16)
    Stairs/<stair id>/Stair, /Sim               stretch: stair pressurisation and its model per stair (2)
"""
import csv, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, base=HERE):
    return json.load(open(os.path.join(base, name)))


def read_matrix(base=HERE):
    rows = list(csv.reader(open(os.path.join(base, "matrix.csv"))))
    head = [h.strip() for h in rows[0]]
    out = {}
    for r in rows[1:]:
        if r and r[0].strip():
            out[r[0].strip()] = {head[i]: r[i].strip() for i in range(1, len(head))}
    return head[1:], out


def cell_value(eff, text):
    """'C' -> code, 'R+5' -> code + 10 x 5. code 1 = the de-energised (safe) side, 2 = energise, 0 = '-'."""
    if text in ("-", ""):
        return 0
    letter, _, delay = text.partition("+")
    if letter not in eff["letters"]:
        raise SystemExit(f"matrix.csv: {eff['id']}: letter {letter!r} not one of {sorted(eff['letters'])}")
    code = 1 if eff["letters"][letter] == 0 else 2
    return code + 10 * int(delay or 0)


def build(base=HERE):
    E, Z, D = load("effects.json", base), load("zones.json", base)["zones"], load("dampers.json", base)["dampers"]
    site = E["site"]; srv, F = site["server"], site["folder"]
    cols, mx = read_matrix(base)
    effs = E["effects"]; ids = [e["id"] for e in effs]
    if sorted(cols) != sorted(ids):
        raise SystemExit(f"matrix.csv columns {cols} != effects.json ids {ids}")
    if sorted(mx) != sorted(z["id"] for z in Z):
        raise SystemExit("matrix.csv rows != zones.json")
    dam = {d["id"]: d for d in D}
    for e in effs:                                          # the safe action must be the de-energised one
        if e["safe"] != "-" and e["letters"].get(e["safe"]) != 0:
            raise SystemExit(f"effects.json {e['id']}: safe action {e['safe']} is not the de-energised command")
    lim = lambda t: min(site["damper_limit"]["factor"] * t, site["damper_limit"]["max_s"])
    progs, vals, binds = [], {}, []
    B = f"{srv}/{F}"
    rel = lambda p: p[len(srv) + 1:]
    add = lambda obj, pt, tgt: binds.append([rel(obj), pt, tgt])
    progs += [[f"{F}/Cause", "Cause.aut", 1.0], [f"{F}/Plant", "Plant.aut", 1.0], [f"{F}/DTest", "DTest.aut", site["damper_cycle_ms"] / 1000.0]]
    dcyc = site["damper_cycle_ms"] / 1000.0
    for e in effs:
        P = f"{F}/Effects/{e['id']}/Effect"
        progs.append([P, "Effect.aut", site["engine_cycle_ms"] / 1000.0])
        v = {}
        for k, z in enumerate(Z, 1):
            v[f"Matrix/Cell_{k}"] = cell_value(e, mx[z["id"]][e["id"]])
            ff = 0
            if e["id"] in (z["ahu"], z["supply"]):
                ff = 1                                           # "AHU off": its AHU stops, its supply damper closes
            elif e["id"] == z["extract"] or e["id"] == z["extract_fan"]:
                ff = 2                                           # "extract on": its damper opens, the fan runs
            elif e["type"] == "extract_damper" and dam[e["damper"]]["riser"] == z["riser"]:
                ff = 3                                           # ... the others on the riser close
            v[f"Matrix/FF_{k}"] = ff
        v["Set/Merge_First"] = 1 if e["merge"] == "first" else 0
        v["Set/Normal"] = e["letters"][e["normal"]] if e["normal"] in e["letters"] else 0
        v["Set/Drill_Live"] = 1 if e["drill_live"] else 0
        fb = e["feedback"]
        if "damper" in e:
            c = dam[e["damper"]]["commissioning"]
            v["Set/Fb_On_T"], v["Set/Fb_Off_T"] = lim(c["t_open"]), lim(c["t_close"])
        else:
            v["Set/Fb_On_T"], v["Set/Fb_Off_T"] = fb["on_s"], fb["off_s"]
        pre = e.get("prereq", {})
        v["Set/Rundown_T"] = pre["max_s"] if "rundown" in pre else 0
        v["Set/Path_Use"] = 1 if "path" in pre else 0
        v["Set/Path_T"] = pre.get("max_s", 60) if "path" in pre else 60
        v["Set/Group"] = e["restart_step"]
        vals[P] = v
        obj = f"{srv}/{P}/Inputs"
        for k in range(1, len(Z) + 1):
            add(obj, f"S{k}", f"{B}/Cause/Zones/S{k}")
        add(obj, "FF", f"{B}/Cause/FF/FF")
        add(obj, "Drill", f"{B}/Cause/Drill/Drill_St")
        add(obj, "Rst", f"{B}/Cause/Restart/Step")
        if "damper" in e:
            add(obj, "Fb", f"{B}/Dampers/{e['damper']}/Damper/State/Fb")
        else:
            add(obj, "Fb", f"{B}/Plant/{e['plant']}/Fb")
        if "rundown" in pre:
            add(obj, "Pre_Fb", f"{B}/Plant/{pre['rundown']}/Fb")
        for j, x in enumerate(pre.get("path", []), 1):
            add(obj, f"P{j}", f"{B}/Effects/{x}/Effect/Out/Path_State")
        if "plant" in e:
            add(f"{B}/Plant/Inputs", f"Cmd_{e['id']}", f"{srv}/{P}/Out/Cmd")
    zslot = {z["id"]: k for k, z in enumerate(Z, 1)}
    for d in D:
        Dp, Sp = f"{F}/Dampers/{d['id']}/Damper", f"{F}/Dampers/{d['id']}/Sim"
        progs += [[Dp, "Damper.aut", dcyc], [Sp, "DamperSim.aut", dcyc]]
        c, m = d["commissioning"], d["model"]
        vals[Dp] = {"Set/Index": d["index"], "Set/Zone": zslot[d["zone"]], "Set/T_Open_C": c["t_open"],
                    "Set/T_Close_C": c["t_close"]}
        vals[Sp] = {"Set/T_Open": m["t_open"], "Set/T_Close": m["t_close"]}
        obj = f"{srv}/{Dp}/Inputs"
        ex = f"{B}/Effects/{d['id']}/Effect/Out"
        add(obj, "Ovr", f"{ex}/Ovr_Out"); add(obj, "Mx", f"{ex}/Mx_Out"); add(obj, "Dr", f"{ex}/Dr_Out")
        for n in ("Test_Idx", "Test_Zone", "Test_Run", "Test_Abort"):
            add(obj, n, f"{B}/DTest/Seq/{n}")
        for n, key in (("Open_LS", "open_ls"), ("Closed_LS", "closed_ls"), ("Power_OK", "power_ok")):
            src = d["io"].get(key, "sim")
            add(obj, n, f"{srv}/{Sp}/Model/{n}" if src == "sim" else src)
        if d["io"].get("cmd", "sim") == "sim":
            add(f"{srv}/{Sp}/Inputs", "Cmd", f"{srv}/{Dp}/Arb/Cmd_Out")
        add(f"{B}/DTest/Inputs", f"Done_{d['index']}", f"{srv}/{Dp}/Test/Test_Done")
        if d["kind"] == "supply":
            add(f"{B}/Plant/Inputs", f"Pos_{d['id']}", f"{srv}/{Sp}/Model/Pos")
    for a in sorted({d["ahu"] for d in D}):
        add(f"{B}/DTest/Inputs", f"P_{a}", f"{B}/Plant/{a}/P_Duct")
    add(f"{B}/DTest/Inputs", "Any_Row", f"{B}/Cause/Zones/Any_Row")
    add(f"{B}/DTest/Inputs", "Inhibit", f"{B}/Cause/Panel/Inhibit")
    add(f"{B}/Plant/Inputs", "Night", f"{B}/DTest/Seq/Night")
    for k in range(1, len(Z) + 1):
        add(f"{B}/Cause/Inputs", f"Line_{k}", f"{B}/Plant/Panel/Line_{k}")
    for n in ("Common_Fault", "Silenced", "Reset", "HB"):
        add(f"{B}/Cause/Inputs", n, f"{B}/Plant/Panel/{n}")
    for j, e in enumerate(effs, 1):
        add(f"{B}/Cause/Inputs", f"Pend_{j}", f"{B}/Effects/{e['id']}/Effect/Out/Rst_Pend")
    # stretch: stair pressurisation, one Stair + Sim per entry of stairs.json (make_stair.py)
    if os.path.exists(os.path.join(base, "stairs.json")):
        ST = load("stairs.json", base)
        for st in ST["stairs"]:
            Sp, Mp = f"{F}/Stairs/{st['id']}/Stair", f"{F}/Stairs/{st['id']}/Sim"
            cyc = site["engine_cycle_ms"] / 1000.0
            progs += [[Sp, "Stair.aut", cyc], [Mp, "StairSim.aut", cyc]]
            vals[Sp] = {"Set/SP": ST["set"]["sp_pa"], "Set/P_Max": ST["set"]["max_pa"]}
            vals[Mp] = {"Set/P_Full": ST["model"]["p_full_pa"], "Set/Door_Div": ST["model"]["door_div"],
                        "Set/Tau": ST["model"]["tau_s"]}
            add(f"{srv}/{Sp}/Inputs", "Run", f"{B}/Effects/{st['fan']}/Effect/Out/Cmd")
            add(f"{srv}/{Sp}/Inputs", "DP", f"{srv}/{Mp}/Model/DP")
            add(f"{srv}/{Sp}/Inputs", "Door", f"{srv}/{Mp}/Model/Door")
            add(f"{srv}/{Mp}/Inputs", "Speed", f"{srv}/{Sp}/Ctrl/Speed")
            add(f"{srv}/{Mp}/Inputs", "Fan_Fb", f"{B}/Plant/{st['fan']}/Fb")
    return {"programs": progs, "values": vals}, binds


if __name__ == "__main__":
    base = sys.argv[sys.argv.index("--base") + 1] if "--base" in sys.argv else HERE
    inst, binds = build(base)
    json.dump(inst, open(os.path.join(base, "instances.json"), "w"), indent=0)
    json.dump(binds, open(os.path.join(base, "binds.json"), "w"), indent=0)
    print(f"instances.json: {len(inst['programs'])} programs, {sum(len(v) for v in inst['values'].values())} "
          f"instance values; binds.json: {len(binds)} bindings")
