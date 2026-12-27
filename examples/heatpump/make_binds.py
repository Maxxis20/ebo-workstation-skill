#!/usr/bin/env python3
"""make_binds.py - from heatpumps.json: the program instances, their operator values and every binding.

    instances.json  {"programs": [[path below the server, aut file, cycle s, copy], ...],
                     "values": {program path: {signal: value}}}: per heat pump its Q_nom, pump range and model fit;
                     per tank its layers, layer mass and full temperature; in the baseline copy Price_En, PV_En and
                     Guard_En = 0. The offline bench sets them the same way the server copies get them.
    binds.json      [[object below the server, binding point, absolute target], ...] for `ebox.py bind`
                    (same form as ../firematrix, ../confroom and ../apartments).

Tree below <server>/HPP:
    Site, Price                                    shared: plant clock, weather, PV, base load, draws; prices
    <copy>/Ctl, <copy>/Model, <copy>/Energy        copy = Main (controlled) or Base (parallel baseline)
    <copy>/Units/<hp id>/HP, .../Sim               one HEATPUMP copy and its model per entry of heatpumps.json
    <copy>/Tanks/<tank id>/Tank                    one TANK copy per tank
Adding a heat pump: an entry in heatpumps.json and a regenerate (the Ctl lead / lag is written for two: see README).
"""
import json, os
from hplib import HERE, load

CFG = load("heatpumps.json")
SITE, HPS, TANKS = CFG["site"], CFG["heatpumps"], CFG["tanks"]
SRV, F = SITE["server"], SITE["folder"]


def build():
    progs = [[f"{F}/Site", "Site.aut", 1.0, ""], [f"{F}/Price", "Price.aut", 1.0, ""]]
    vals, binds = {}, []
    A = lambda p: f"{SRV}/{F}/{p}"                                   # absolute target
    ST = lambda s: A(f"Site/{s}")
    vals[f"{F}/Site"] = {"PV/PV_On": 0}
    for cp in SITE["copies"]:
        C = f"{F}/{cp}"
        T = lambda p: A(f"{cp}/{p}")
        add = lambda obj, pt, tgt: binds.append([f"{C}/{obj}", pt, tgt])
        progs += [[f"{C}/Ctl", "Ctl.aut", 1.0, cp], [f"{C}/Model", "Model.aut", 1.0, cp],
                  [f"{C}/Energy", "Energy.aut", 1.0, cp]]
        if cp == "Base":
            vals[f"{C}/Energy"] = {"Set/Price_En": 0, "Set/PV_En": 0, "Set/Guard_En": 0}
        for h in HPS:
            U = f"Units/{h['id']}"
            progs += [[f"{C}/{U}/HP", "HP.aut", 1.0, cp], [f"{C}/{U}/Sim", "HPSim.aut", 1.0, cp]]
            vals[f"{C}/{U}/HP"] = {"Set/Unit_No": HPS.index(h) + 1, "Set/Q_Nom": h["kw"], "Set/M_Min": h["pump"]["m_min"],
                                   "Set/M_Max": h["pump"]["m_max"], "Set/M_Design": h["pump"]["m_design"]}
            f = h["fit"]
            vals[f"{C}/{U}/Sim"] = {"Set/Q_Nom": h["kw"], "Set/Q_Bi": f["q_bi"], "Set/Q_Co": f["q_co"],
                                    "Set/COP0": f["cop0"], "Set/COP_Bi": f["cop_bi"], "Set/COP_Co": f["cop_co"]}
            hp, sim = f"{U}/HP/Inputs", f"{U}/Sim/Inputs"
            for pt, tgt in (("Warp", ST("Clock/Warp_Eff")), ("Tp", ST("Clock/Tp")), ("Day", ST("Clock/Day")),
                            ("Doy", ST("Clock/Doy")), ("Min5", ST("Clock/Min5")),
                            ("Demand", T(f"Ctl/Stage/Dem_{h['id']}")), ("HW", T("Ctl/Out/Div")),
                            ("Tco_Req", T("Ctl/Out/Tco_Req")), *((o + n, T(f"{U}/Sim/Sens/{o}{n}")) for n in ("T_Bi", "T_Bo", "T_Ci", "T_Co") for o in ("", "Ok_")),
                            ("Run_Fb", T(f"{U}/Sim/Model/Run_Fb")),
                            ("Fault", T(f"{U}/Sim/Model/Fault_Out")), ("BFlow", T(f"{U}/Sim/Model/BFlow")),
                            ("CFlow", T(f"{U}/Sim/Model/CFlow")), ("P_El", T(f"{U}/Sim/Model/P_El")),
                            ("M_C", T(f"{U}/Sim/Model/M"))):
                add(hp, pt, tgt)
            for pt, tgt in (("Warp", ST("Clock/Warp_Eff")), ("Comp", T(f"{U}/HP/Seq/Comp")),
                            ("CP", T(f"{U}/HP/Seq/CP_Cmd")), ("Brine_Pump", T("Ctl/Out/Brine_Pump")),
                            ("M_Cmd", T(f"{U}/HP/Pump/M_Cmd")), ("T_Ci_Plant", T("Model/Sensors/T_Ci")),
                            ("T_Bi", T("Model/Bore/T_Bi"))):
                add(sim, pt, tgt)
            for k, src in (("Avail", "HP/State/Avail"), ("Lost", "HP/Seq/Lost"), ("Comp", "HP/Seq/Comp"),
                           ("CND", "HP/Prot/CND"), ("BReq", "HP/Seq/Brine_Req"), ("RunT", "HP/Seq/Run_T"),
                           ("Score", "HP/Count/Score"), ("TCi", "Sim/Sens/T_Ci")):
                add("Ctl/Inputs", f"{h['id']}_{k}", T(f"{U}/{src}"))
            for k, src in (("M", "Sim/Model/M"), ("T_Co", "Sim/Model/T_Co"), ("Q_Evap", "Sim/Model/Q_Evap")):
                add("Model/Inputs", f"{h['id']}_{k}", T(f"{U}/{src}"))
            add("Energy/Inputs", f"{h['id']}_P_El", T(f"{U}/Sim/Model/P_El"))
            add("Energy/Inputs", f"{h['id']}_Comp", T(f"{U}/HP/Seq/Comp"))
            add("Energy/Inputs", f"{h['id']}_Q_Heat", T(f"{U}/HP/Count/Q_Heat"))
        for tk in TANKS:
            P = f"Tanks/{tk['id']}/Tank"
            progs.append([f"{C}/{P}", "Tank.aut", 1.0, cp])
            vals[f"{C}/{P}"] = {"Set/N": tk["layers"], "Set/M_Layer": tk["layer_kg"], "Set/T_Full": tk["t_full"]}
            add(f"{P}/Inputs", "Warp", ST("Clock/Warp_Eff"))
            for i, sn in enumerate(tk["sensors"], 1):
                add(f"{P}/Inputs", f"T{i}", T(f"Model/Sensors/{sn}"))
                add(f"{P}/Inputs", f"St{i}", T(f"Model/Sensors/St_{sn}"))
                add("Ctl/Inputs", f"Ok_{sn}", T(f"{P}/Layers/Ok{i}"))
                add("Ctl/Inputs", sn, T(f"Model/Sensors/{sn}"))
        for pt, tgt in (("Warp", ST("Clock/Warp_Eff")), ("Hf", ST("Clock/Hf")), ("Wday", ST("Clock/Wday")),
                        ("T_Out", ST("Weather/T_Out_Sens")), ("Ok_Out", ST("Weather/Ok_Out")), ("T_Sup", T("Model/Bldg/T_Sup")),
                        ("Mode", T("Energy/Mode/Mode")), ("PV_Run", T("Energy/PV/PV_Run")),
                        ("PV_Run2", T("Energy/PV/PV_Run2")),
                        ("Blk_Lag", T("Energy/Guard/Blk_Lag")), ("Blk_Peak", T("Energy/Guard/Blk_Peak")),
                        ("Blk_Imm", T("Energy/Guard/Blk_Imm")), ("Shed", T("Energy/Guard/Shed"))):
            add("Ctl/Inputs", pt, tgt)
        for pt, tgt in (("Warp", ST("Clock/Warp_Eff")), ("Hf", ST("Clock/Hf")), ("T_Out", ST("Weather/T_Out")),
                        ("Draw", ST("Draw/Draw")), ("Div", T("Ctl/Out/Div")), ("Recirc", T("Ctl/Out/Recirc")),
                        ("Mix_Y", T("Ctl/Mix/Mix_Y")), ("Peak_N", T("Ctl/Peak/Peak_N")), ("Imm", T("Ctl/HW/Imm"))):
            add("Model/Inputs", pt, tgt)
        for pt, tgt in (("Warp", ST("Clock/Warp_Eff")), ("Tod", ST("Clock/Tod")), ("Hf", ST("Clock/Hf")),
                        ("HourN", ST("Clock/HourN")), ("Day", ST("Clock/Day")), ("Class", A("Price/Rank/Class")),
                        ("P_Now", A("Price/Now/P_Now")), ("P_PV", ST("PV/P_PV")), ("P_Base", ST("PV/P_Base")),
                        ("Q_Peak", T("Model/TankA/Q_Peak")), ("Peak_N", T("Ctl/Peak/Peak_N")), ("Imm", T("Ctl/HW/Imm")),
                        ("Ok_D1", T("Tanks/TankB/Tank/Layers/Ok1")), ("P_Imm", T("Model/TankB/P_Imm")),
                        ("T_In", T("Model/Bldg/T_In")), ("T_Bi", T("Model/Bore/T_Bi")),
                        ("Sup_Low", T("Ctl/Mix/Sup_Low")), ("Sup_Cold", T("Ctl/Mix/Sup_Cold")),
                        ("Takeover", T("Ctl/Peak/Takeover")), ("Cap", T("Ctl/Charge/Cap_Reached"))):
            add("Energy/Inputs", pt, tgt)
        if cp == "Main" and "Base" in SITE["copies"]:
            add("Energy/Inputs", "Base_Cost", A("Base/Energy/KPI/Cost_Day"))
    binds.append([f"{F}/Price/Inputs", "HourN", ST("Clock/HourN")])
    binds.append([f"{F}/Price/Inputs", "Day", ST("Clock/Day")])
    return {"programs": progs, "values": vals}, binds


if __name__ == "__main__":
    inst, binds = build()
    json.dump(inst, open(os.path.join(HERE, "instances.json"), "w"), indent=1)
    json.dump(binds, open(os.path.join(HERE, "binds.json"), "w"), indent=1)
    print(f"instances.json: {len(inst['programs'])} programs; binds.json: {len(binds)} bindings")
