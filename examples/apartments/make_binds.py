#!/usr/bin/env python3
"""make_binds.py [--stage S1|S2|...] [--only A11,B32] [--under Block/Apts] [--objects Block/Bldg,...] - every binding of the block, printed as JSON
[object below the server, binding point, absolute target] for `ebox.py bind` (same form as confroom).

The tree (below <server>/<site>, site = "Block" in apartments.json):
    Site                    program: clock, warp, outdoor test values
    Bldg                    program: aggregates over the apartments, curve shift
    Substation/Sub, /SubSim control and model of the substation
    FanA|FanB|FanC/Fan, /FanSim   extract fan per stairwell and its model
    Apts/<id>/Apt, /Sim, /Logs, /Popup   one folder per apartment (template copy)
    Pages/...               graphics (make_hmi.py)
An RI / BI binding point is named by its block name on the program's module object (`.../Apt/Inputs`, `T`);
a target is program / module / signal. Bindings inside an apartment folder are kept by the template copy
(relative); they are listed here anyway so that one Special export of the whole site can be bound in one go.

Sensor and meter sources per apartment (apartments.json "bindings"): "sim" = the apartment's model program;
"mqtt" = server values in <apartment>/Sensor (clone.py adds them, make_iot.py the MQTT clients), the real path.
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(HERE, "apartments.json")))
RN = [r.replace("-", "") for r in CFG["risers"]]


def apartments(only=None, stage=None):
    apts = CFG["apartments"]
    if only:
        apts = [a for a in apts if a["id"] in only]
    elif stage == "S1":
        apts = apts[:1]
    return apts


def binds(apts, stairs=("A", "B", "C"), with_fans=True):
    srv, site = CFG["server"], CFG["site"]
    B = f"{srv}/{site}"
    rel = lambda p: p[len(srv) + 1:]                       # object path below the server
    out = []
    add = lambda obj, pt, tgt: out.append([rel(obj), pt, tgt])
    clk = lambda n: f"{B}/Site/Clock/{n}"
    for a in apts:
        A = f"{B}/{CFG['apartments_folder']}/{a['id']}"
        how = a.get("bindings", {})
        sens = {"T": "T", "RH": "RH", "Seq": "fcnt", "Batt": "battery"}
        for pt, sim_sig in (("T", "T_Sensor"), ("RH", "RH_Sensor"), ("Seq", "Seq"), ("Batt", "Batt_Sensor")):
            add(f"{A}/Apt/Inputs", pt, f"{A}/Sim/Sensor/{sim_sig}" if how.get("sensor", "sim") == "sim"
                else f"{A}/Sensor/{sens[pt]}/Value")
        for pt, sim_sig in (("Cold", "Cold_M"), ("Hot", "Hot_M")):
            add(f"{A}/Apt/Inputs", pt, f"{A}/Sim/Water/{sim_sig}" if how.get("meters", "sim") == "sim"
                else f"{A}/Sensor/{pt.lower()}/Value")
        add(f"{A}/Apt/Inputs", "Leak_Wet", f"{A}/Sim/Sensor/Wet_Sensor" if how.get("leak", "sim") == "sim"
            else f"{A}/Sensor/leak/Value")
        add(f"{A}/Apt/Inputs", "Heat_On", f"{B}/Substation/Sub/TV1/Heat_On")
        add(f"{A}/Apt/Inputs", "AH_Out", f"{B}/Site/Env/AH_Out")
        for n in ("Hour", "Hour_Num", "Day_Num", "Month_Num", "Warp"):
            add(f"{A}/Apt/Inputs", n, clk(n))
        add(f"{A}/Sim/Inputs", "TS", f"{B}/Substation/SubSim/Model/TS_True")
        add(f"{A}/Sim/Inputs", "OT", f"{B}/Site/Env/OT")
        add(f"{A}/Sim/Inputs", "Sun", f"{B}/Site/Env/Sun")
        add(f"{A}/Sim/Inputs", "AH_Out", f"{B}/Site/Env/AH_Out")
        add(f"{A}/Sim/Inputs", "Hour", clk("Hour"))
        add(f"{A}/Sim/Inputs", "Warp", clk("Warp"))
        if with_fans and a["stair"] in stairs:
            add(f"{A}/Sim/Inputs", "Duct_P", f"{B}/Fan{a['stair']}/FanSim/Model/P")
        # building program
        for pt, sig in (("T", "T_Use"), ("Alm", "Any_Alarm"), ("Leak", "Leak"), ("WD", "W_Day"), ("WM", "W_Month")):
            add(f"{B}/Bldg/Apts", f"{a['id']}_{pt}", f"{A}/Apt/Bldg/{sig}")
        # substation model
        for pt, sig in (("T", "Model/T"), ("F", "Water/F"), ("H", "Water/H")):
            add(f"{B}/Substation/SubSim/Inputs", f"{pt}_{a['id']}", f"{A}/Sim/{sig}")
    S = f"{B}/Substation"
    for n, sig in (("OT", f"{B}/Site/Env/OT"), ("TS", f"{S}/SubSim/Model/TS"), ("TR", f"{S}/SubSim/Model/TR"),
                   ("TRP", f"{S}/SubSim/Model/TRP"), ("TDHW", f"{S}/SubSim/Model/TDHW"),
                   ("Main_M", f"{S}/SubSim/Model/Main_M"), ("DHW_M", f"{S}/SubSim/Model/DHW_M"),
                   ("Shift", f"{B}/Bldg/Comp/Shift")):
        add(f"{S}/Sub/Inputs", n, sig)
    for r in RN:
        add(f"{S}/Sub/Inputs", f"R_{r}", f"{S}/SubSim/Model/R_{r}")
    for n in ("Hour", "WDay", "Day_Num", "Month_Num", "Hour_Num", "Warp"):
        add(f"{S}/Sub/Inputs", n, clk(n))
    for n, sig in (("TV1", "TV1/TV1_Cmd"), ("TV2", "DHW/TV2_Cmd"), ("P1", "TV1/P1_Cmd"), ("P2", "DHW/P2_Cmd")):
        add(f"{S}/SubSim/Inputs", n, f"{S}/Sub/{sig}")
    add(f"{S}/SubSim/Inputs", "Warp", clk("Warp"))
    add(f"{B}/Bldg/Inputs", "OT_F", f"{S}/Sub/Outdoor/OT_F")
    add(f"{B}/Bldg/Inputs", "Main_Month", f"{S}/Sub/Water/Main_Month")
    add(f"{B}/Bldg/Inputs", "Hour", clk("Hour"))
    add(f"{B}/Bldg/Inputs", "Warp", clk("Warp"))
    if with_fans:
        for st in stairs:
            F = f"{B}/Fan{st}"
            add(f"{F}/Fan/Inputs", "P", f"{F}/FanSim/Model/P")
            add(f"{F}/Fan/Inputs", "VFD_Fault", f"{F}/FanSim/Model/VFD_Fault_Out")
            add(f"{F}/Fan/Inputs", "OT", f"{B}/Site/Env/OT")
            add(f"{F}/Fan/Inputs", "Hour", clk("Hour"))
            add(f"{F}/Fan/Inputs", "Warp", clk("Warp"))
            add(f"{F}/FanSim/Inputs", "Speed", f"{F}/Fan/Ctrl/Speed_Cmd")
            add(f"{F}/FanSim/Inputs", "Run", f"{F}/Fan/Ctrl/Run_Cmd")
    return out


def graphics(apts):
    """Bindings of the pages (make_hmi.py writes hmi_binds.json: page -> {bind name: target}); the pop-up's
    targets are relative to the apartment folder and repeated for each apartment."""
    p = os.path.join(HERE, "hmi_binds.json")
    if not os.path.exists(p):
        return []
    hb = json.load(open(p)); srv, site = CFG["server"], CFG["site"]
    out = []
    for page, pts in hb.get("pages", {}).items():
        for name, tgt in pts.items():
            if any(f"/{x['id']}/" in tgt for x in CFG["apartments"] if x not in apts):
                continue
            out.append([f"{site}/Pages/{page}", name, tgt if tgt.startswith("/") else f"{srv}/{site}/{tgt}"])
    for a in apts:
        base = f"{srv}/{site}/{CFG['apartments_folder']}/{a['id']}"
        for name, tgt in hb.get("popup", {}).items():
            out.append([f"{site}/{CFG['apartments_folder']}/{a['id']}/Popup", name,
                        (tgt[:-1] if tgt.endswith("/") else tgt).replace("@", base) + ("/" if tgt.endswith("/") else "")])
    return out


if __name__ == "__main__":
    only = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else None
    stage = sys.argv[sys.argv.index("--stage") + 1] if "--stage" in sys.argv else None
    apts = apartments(only, stage)
    fans = stage not in ("S1", "S2", "S3")
    b = binds(apts, with_fans=fans) + graphics(apts)
    if "--under" in sys.argv:                  # only the objects below one folder, paths relative to it (a part import)
        u = sys.argv[sys.argv.index("--under") + 1].strip("/") + "/"
        b = [[o[len(u):], pt, t] for o, pt, t in b if o.startswith(u)]
    if "--objects" in sys.argv:                # only bindings held by these objects (comma list, below the server)
        keep = tuple(x.strip("/") for x in sys.argv[sys.argv.index("--objects") + 1].split(","))
        b = [x for x in b if any(x[0] == k or x[0].startswith(k + "/") for k in keep)]
    print(json.dumps(b, indent=0))
