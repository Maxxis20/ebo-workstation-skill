#!/usr/bin/env python3
"""make_floor.py [--only CR103] - the floor program and the floor's objects.

    Floor.aut        model environment (outdoor, RH, CO2 outside), floor aggregates over the rooms (average /
                     lowest / highest of T, CO2, RH, occupied rooms, rooms in alarm, airflow, most open damper)
                     and the AHU duct pressure reset. One RI / BI per room and quantity, bound to that room.
    Floor-objs.xml   import below <server>/<floor>: folder Schedules with the building week schedule (Mon-Fri
                     07:00-18:00) and the holiday calendar referenced by it, trend logs per room.
    floor.json       what deploy.sh needs: rooms, folder paths, the bindings of every program and graphic.

--only NAME builds a floor of that one room (the room is tested alone before it is copied).
"""
import json, os, sys
import xml.etree.ElementTree as ET
from roomlib import P, HERE
sys.path.insert(0, os.path.join(HERE, "..", "..", "scripts"))
from objects import ObjectSet                                   # noqa: E402

AGG = [("T", "degC", "T"), ("CO2", "ppm", "CO2"), ("RH", "%Rh", "RH")]      # quantity, unit, room input


def rooms_of(cfg, only):
    rs = cfg["rooms"]
    if only:
        rs = [r for r in rs if r["name"] in only]
    if len(rs) > 10:
        raise SystemExit("up to 10 rooms per floor (one expression per aggregate)")
    return rs


def floor_program(rooms):
    f = P("Floor")
    R, G, X, SC = "Rooms", "Agg", "Reset", "Sched"
    for n, v, u in (("OT", 0, "degC"), ("RH_Base", 35, "%Rh"), ("CO2_Out", 420, "ppm")):
        f.pvr(n, v, u, "Env")
    # building schedule, operator override (0 auto, 1 in use, 2 closed); AHU request with run-on for late rooms
    sch, ovr = f.bi("Building", SC), f.pvr("Sched_Ovr", 0, "", SC)
    seff = f.xb("(A>1.5)?0:((A>0.5)|s)", {"A": ovr, "s": sch}, "Sched_Eff", SC)
    run_on = f.pvr("Run_On", 900, "s", SC)
    n = len(rooms)
    L = "ABCDEFGHIJ"[:n]
    val = {q: [f.ri(f"{r['name']}_{q}", u, R) for r in rooms] for q, u, _ in AGG}
    ok = {q: [f.bi(f"{r['name']}_{q}_OK", R) for r in rooms] for q, _, _ in AGG}
    for q in ("Flow", "VAV_SP", "Damper"):
        val[q] = [f.ri(f"{r['name']}_{q}", "%" if q == "Damper" else "", R) for r in rooms]
    occ = [f.bi(f"{r['name']}_Occ", R) for r in rooms]
    alm = [f.bi(f"{r['name']}_Alarm", R) for r in rooms]
    rogue = [f.bi(f"{r['name']}_Rogue", R) for r in rooms]

    def total(srcs, name="", unit=""):
        parts = [srcs[i:i + 8] for i in range(0, len(srcs), 8)]
        sums = [f.xr("+".join(L[:len(p)]), dict(zip(L, p)), "", G) for p in parts]
        return sums[0] if len(sums) == 1 and not name else \
            f.xr("A+B" if len(sums) == 2 else "A", dict(zip("AB", sums)), name, G, unit)

    def chain(kind, srcs):
        acc = srcs[0]
        for s in srcs[1:]:
            acc = f.blk(kind, "", [], [(0, acc), (1, s)], module=G, public=False)
        return acc

    ones = lambda bs: [f.xr("t?1:0", {"t": b}, "", G) for b in bs]
    # aggregates over the rooms whose value is good only; N_<q> = how many rooms count
    for q, u, _ in AGG:
        cnt = total(ones(ok[q]), f"N_{q}")
        f.xr("A", {"A": f.blk("OpR", "", [n], module=G, public=False)}, f"N_Rooms", G) if q == "T" else None
        s = total([f.xr("t?A:0", {"t": k, "A": v}, "", G) for k, v in zip(ok[q], val[q])])
        f.xr("B>0.5?A/B:0", {"A": s, "B": cnt}, f"{q}_Avg", G, u)
        mn = chain("MIN", [f.xr("t?A:99999", {"t": k, "A": v}, "", G) for k, v in zip(ok[q], val[q])])
        mx = chain("MAX", [f.xr("t?A:-99999", {"t": k, "A": v}, "", G) for k, v in zip(ok[q], val[q])])
        f.xr("B>0.5?A:0", {"A": mn, "B": cnt}, f"{q}_Min", G, u)
        f.xr("B>0.5?A:0", {"A": mx, "B": cnt}, f"{q}_Max", G, u)
    total(val["Flow"], "Flow_Total")
    total(val["VAV_SP"], "Flow_SP_Total")
    f.xr("A", {"A": chain("MAX", val["Damper"])}, "Damper_Max", G, "%")
    f.xr(f"A/{n}", {"A": total(val["Damper"])}, "Damper_Avg", G, "%")         # to the AHU model's duct
    dmax = f.xr("A", {"A": chain("MAX", [f.xr("t?0:A", {"t": g, "A": d}, "", G) for g, d in zip(rogue, val["Damper"])])},
                "Damper_Max_Used", G, "%")
    nocc = total(ones(occ), "Occupied")
    total(ones(alm), "In_Alarm")
    nrogue = total(ones(rogue), "Rogue_Zones")
    any_occ = f.xb("A>0.5", {"A": nocc}, "Any_Occupied", SC)
    held = f.off_delay(any_occ, run_on, "Occ_RunOn", SC, start_off=True)
    req = f.xb("s|t", {"s": seff, "t": held}, "AHU_Request", SC)
    f.xb("s&!t", {"s": req, "t": seff}, "After_Hours", SC)
    # --- duct pressure reset, trim and respond: every Step_T most open damper > Band_Hi: +Respond, < Band_Lo:
    #     -Trim, else hold; 50 ... 150 Pa; never more than 4 Pa a step; held while the AHU is stopped and for
    #     Settle_T after its start; rogue zones are left out of the most open damper
    run, en = f.bi("AHU_Run", X), f.pvb("Reset_Enable", 1, X)
    lo, hi = f.pvr("Band_Lo", 70, "%", X), f.pvr("Band_Hi", 90, "%", X)
    resp, trim = f.pvr("Respond", 4, "Pa", X), f.pvr("Trim", 2, "Pa", X)
    step_t, settle_t = f.pvr("Step_T", 120, "s", X), f.pvr("Settle_T", 300, "s", X)
    pmin, pmax = f.pvr("P_Min", 50, "Pa", X), f.pvr("P_Max", 150, "Pa", X)
    settled = f.on_delay(run, settle_t, "AHU_Settled", X)
    tprev = f.blk("DELR", "", [0], module=X, public=False)
    t = f.xr("s?(B>=D?0:B+C):0", {"s": settled, "B": tprev, "C": f.tcyc(X), "D": step_t}, "Step_Timer", X, "s")
    f.p.wire(t, tprev)
    tick = f.xb("s&(B>=D)", {"s": settled, "B": tprev, "D": step_t}, "Step_Now", X)
    allr = f.xb(f"A>{n - 0.5}", {"A": nrogue}, "All_Rogue", X)              # every zone left out: hold
    d = f.xr("s?0:(A>B?(D<4?D:4):(A<C?0-(E<4?E:4):0))", {"s": allr, "A": dmax, "B": hi, "C": lo, "D": resp, "E": trim},
             "Step", X, "Pa")
    pprev = f.blk("DELR", "", [80], module=X, public=False)
    pn = f.xr("s?(A+B<C?C:(A+B>D?D:A+B)):A", {"s": tick, "A": pprev, "B": d, "C": pmin, "D": pmax}, "P_Reset_SP", X, "Pa")
    f.p.wire(pn, pprev)
    f.xb("s", {"s": en}, "Reset_Active", X)
    f.xb("!s", {"s": settled}, "Reset_Hold", X)
    return f


def holidays(s, where, name, items):
    """Calendar (schedule.NSPCalendar) with one entry per holiday, every year (year 255 = any)."""
    T = "system.schedulecommon.propertytypes.calentry."
    c = s.obj(where, "schedule.NSPCalendar", name)
    for i, h in enumerate(items, 1):
        if "date" in h:
            m, d = h["date"]
            e = ET.SubElement(c, "OI", {"NAME": f"CE{i:05d}", "TYPE": T + "DateCalendarEntry", "hidden": "1"})
            for k, v in (("EntryName", h["name"]), ("Year", 255), ("Month", m), ("DayOfMonth", d), ("DayOfWeek", 255)):
                ET.SubElement(e, "PI", {"Name": k, "Value": str(v)})
        else:
            (m1, d1), (m2, d2) = h["range"]
            e = ET.SubElement(c, "OI", {"NAME": f"CE{i:05d}", "TYPE": T + "DateRangeCalendarEntry", "hidden": "1"})
            for k, v in (("EntryName", h["name"]), ("StartYear", 255), ("StartMonth", m1), ("StartDayOfMonth", d1),
                         ("StartDayOfWeek", 255), ("EndYear", 255), ("EndMonth", m2), ("EndDayOfMonth", d2),
                         ("EndDayOfWeek", 255)):
                ET.SubElement(e, "PI", {"Name": k, "Value": str(v)})
    return c


def closed_on(s, sched, cal_path, sched_path):
    """Exception of the week schedule: on the calendar's days, off all day (priority 10)."""
    T = "system.schedulecommon.propertytypes."
    ev = ET.SubElement(sched, "OI", {"NAME": "SE00001", "TYPE": T + "SpecialEvent", "hidden": "1"})
    for k, v in (("EventName", "Holidays closed"), ("EventPriority", 10), ("EventIndex", 0)):
        ET.SubElement(ev, "PI", {"Name": k, "Value": str(v)})
    per = ET.SubElement(ev, "OI", {"NAME": "SP00001", "TYPE": T + "CalendarReferencePeriod", "hidden": "1"})
    rel = os.path.relpath(cal_path, sched_path + "/SE00001/SP00001")
    ET.SubElement(ET.SubElement(per, "PI", {"Name": "Value"}), "Reference", {"Object": rel})
    tv = ET.SubElement(ev, "OI", {"NAME": "TVP00001", "TYPE": T + "tvp.OnOffTimeValuePair", "hidden": "1"})
    ET.SubElement(tv, "PI", {"Name": "Hour", "Value": "0"})
    ET.SubElement(tv, "PI", {"Name": "Value", "Value": "0"})


def objects(cfg, rooms, base):
    s = ObjectSet(base)
    sc = s.folder("Schedules")
    holidays(s, sc, "Holidays", cfg["schedule"]["holidays"])
    week = {k: [tuple(x) for x in v] for k, v in cfg["schedule"]["week"].items()}
    b = s.schedule(sc, "Building", week, "Conference floor in use")
    closed_on(s, b, f"{base}/Schedules/Holidays", f"{base}/Schedules/Building")
    return s


def binds(cfg, rooms):
    """[object (relative to the server), binding point, absolute target] for ebox.py bind, per program."""
    srv, fl, ahu = cfg["server"], cfg["floor"], cfg["ahu"]
    A = f"{srv}/{ahu['folder']}/{ahu['program']}"
    out = {"Floor": [], "AHU": [], "rooms": {}}
    for r in rooms:
        nm = r["name"]; base = f"{srv}/{fl}/{nm}"
        b = dict(cfg["defaults"]["bindings"]); b.update(r.get("bindings", {}))
        sim = {"T": "Model/T", "RH": "Model/RH", "CO2": "Model/CO2", "PIR": "Model/PIR", "Flow": "Model/Flow",
               "Damper": "Model/Damper", "T_St": "Model/T_St", "RH_St": "Model/RH_St", "CO2_St": "Model/CO2_St"}
        room = []
        for pt, how in b.items():
            if how == "none":
                continue
            tgt = {"sim": f"{base}/Sim/{sim.get(pt, '')}", "floor": f"{srv}/{fl}/Floor/Sched/Sched_Eff",
                   "ahu:t_sup": f"{A}/{ahu['t_sup']}", "ahu:p_duct": f"{A}/{ahu['p_duct']}",
                   "ahu:run": f"{A}/{ahu['run']}"}.get(how, how)
            room.append([f"{fl}/{nm}/Room/Inputs", pt, tgt])
        simb = [[f"{fl}/{nm}/Sim/Inputs", "VAV_SP", f"{base}/Room/Air/VAV_Cmd"],
                [f"{fl}/{nm}/Sim/Inputs", "HV", f"{base}/Room/Ctrl/HV_Cmd"],
                [f"{fl}/{nm}/Sim/Inputs", "CV", f"{base}/Room/Ctrl/CV_Cmd"],
                [f"{fl}/{nm}/Sim/Inputs", "T_Sup", f"{A}/{ahu['t_sup']}"],
                [f"{fl}/{nm}/Sim/Inputs", "P_Duct", f"{A}/{ahu['p_duct']}"]]
        simb += [[f"{fl}/{nm}/Sim/Inputs", e, f"{srv}/{fl}/Floor/Env/{e}"] for e in ("OT", "RH_Base", "CO2_Out")]
        out["rooms"][nm] = room + simb
        for q, src in (("T", "Meas/T"), ("CO2", "Meas/CO2"), ("RH", "Meas/RH"), ("Flow", "Meas/Flow"),
                       ("VAV_SP", "Air/VAV_Cmd"), ("Damper", "Meas/Damper"), ("Occ", "Ctrl/Mode_Occ"),
                       ("Alarm", "Alarms/Any_Alarm"), ("Rogue", "Alarms/Rogue"), ("T_OK", "Ctrl/T_OK"),
                       ("CO2_OK", "Ctrl/CO2_OK"), ("RH_OK", "Ctrl/RH_OK")):
            out["Floor"].append([f"{fl}/Floor/Rooms", f"{nm}_{q}", f"{base}/Room/{src}"])
    out["Floor"].append([f"{fl}/Floor/Reset", "AHU_Run", f"{A}/{ahu['run']}"])
    out["Floor"].append([f"{fl}/Floor/Sched", "Building", f"{srv}/{fl}/Schedules/Building/Value"])
    out["AHU"] = [[ahu["schedule_input"], f"{srv}/{fl}/Floor/Sched/AHU_Request"],
                  [ahu["pressure_ext"], f"{srv}/{fl}/Floor/Reset/P_Reset_SP"],
                  [ahu["reset_enable"], f"{srv}/{fl}/Floor/Reset/Reset_Active"]]
    out["AHU_SIM"] = [["Floor_Damper", f"{srv}/{fl}/Floor/Agg/Damper_Avg"]]
    return out


if __name__ == "__main__":
    only = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else None
    cfg = json.load(open(os.path.join(HERE, "rooms.json")))
    rooms = rooms_of(cfg, only)
    base = f"{cfg['server']}/{cfg['floor']}"
    f = floor_program(rooms)
    f.save(os.path.join(HERE, "Floor.aut"))
    json.dump({b.full_name.replace("\\", "/"): b.typ for b in f.p.all_blocks() if b.public and b.name},
              open(os.path.join(HERE, "floor_io.json"), "w"), indent=1)
    objects(cfg, rooms, base).save(os.path.join(HERE, "Floor-objs.xml"))
    json.dump({"cfg": cfg, "rooms": [r["name"] for r in rooms], "binds": binds(cfg, rooms)},
              open(os.path.join(HERE, "floor.json"), "w"), indent=1, ensure_ascii=False)
    print(f"Floor.aut {len(list(f.p.all_blocks()))} blocks for {len(rooms)} rooms; Floor-objs.xml; floor.json")
