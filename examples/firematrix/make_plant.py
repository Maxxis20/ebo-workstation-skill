#!/usr/bin/env python3
"""make_plant.py - the plant model of everything that is not a damper, plus the fire panel's test inputs.

    Plant.aut   AHUs and fans: run feedback 5 s after start, off 10 s after stop (faults: AHU fails to stop, fan
                fails to start); AHU speed 70 % (40 % at night / during the damper test) and duct pressure
                p = 300 Pa x (speed / 100)^2 x sqrt(4 / max(n_open, 0.25)), n_open = the AHU's supply damper
                openings summed (0..4); door hold-open magnets: door closed 5 s after release (fault: wedged),
                put back by hand (test input); lifts recalled 30 s after the recall signal; access released 1 s
                after the release signal. Panel: per zone the line state (0 normal, 1 alarm, 2 open circuit,
                3 short circuit), common fault, silenced, reset, a bus heartbeat counter.
    Effects and dampers are read from effects.json / dampers.json / zones.json: one more fan or door = one entry.
"""
import json, os
from firelib import P, HERE, load, public, CAP

EFF = load("effects.json")
SITE, PL = EFF["site"], EFF["site"]["plant"]
ZONES = load("zones.json")["zones"]
DAMPERS = load("dampers.json")["dampers"]
RUN = ("ahu", "extract_fan", "stair_fan")


def plant():
    p = P("FIRE_PLANT")
    I, F = "Inputs", "Faults"
    night = p.bi("Night", I)
    spd_n, spd_t = p.pvr("Speed_Normal", PL["speed_normal"], "Set", "%"), p.pvr("Speed_Night", PL["speed_night"], "Set", "%")
    put_back = p.pvb("Put_Back", 0, F)
    for e in EFF["effects"]:
        if "plant" not in e:
            continue
        i, typ = e["id"], e["type"]
        c = p.bi(f"Cmd_{i}", I)
        if typ in RUN:
            nostop, nostart = p.pvb(f"{i}_No_Stop", 0, F), p.pvb(f"{i}_No_Start", 0, F)
            ce = p.xb("(u&!v)|w", {"u": c, "v": nostart, "w": nostop}, f"Run", i)
            ton = p.timer(ce, "", i, public=False)
            toff = p.timer(p.xb("!u", {"u": ce}, "", i), "", i, init=CAP, public=False)
            fb = p.xb(f"u?(A>={PL['run_fb_s']}):(B<{PL['stop_fb_s']})", {"u": ce, "A": ton, "B": toff}, "Running", i)
            p.xr("u?1:0", {"u": fb}, "Fb", i)
            if typ == "ahu":
                spd = p.xr("u?(v?B:A):0", {"u": fb, "v": night, "A": spd_n, "B": spd_t}, "Speed", i, "%")
                mine = [d for d in DAMPERS if d["kind"] == "supply" and d["ahu"] == i]
                pos = [p.ri(f"Pos_{d['id']}", I, "%") for d in mine]
                n = p.xr("(" + "+".join("ABCDEFGH"[:len(pos)]) + ")/100", dict(zip("ABCDEFGH", pos)), "N_Open", i)
                p.xr(f"{PL['p_design_pa']}*(A/100)**2*SQRT({len(pos)}/(B>0.25?B:0.25))", {"A": spd, "B": n},
                     "P_Duct", i, "Pa")
        elif typ == "door":
            wedged = p.pvb(f"{i}_Wedged", 0, F)
            prev = p.blk("DELB", "", [1], module=i, public=False)
            trel = p.timer(p.xb("!u", {"u": c}, "", i), "", i, public=False)
            op = p.xb(f"(p|(q&u))&!(!u&A>={PL['door_close_s']}&!w)", {"p": prev, "q": put_back, "u": c, "w": wedged,
                                                                      "A": trel}, "Open", i)
            p.p.wire(op, prev)
            p.xr("u?1:0", {"u": op}, "Fb", i)
        elif typ == "lift":
            ton = p.timer(c, "", i, public=False)
            p.xr(f"u&A>={PL['lift_recall_s']}?1:0", {"u": c, "A": ton}, "Fb", i)
        elif typ == "access":
            ton = p.timer(c, "", i, public=False)
            toff = p.timer(p.xb("!u", {"u": c}, "", i), "", i, init=CAP, public=False)
            p.xr(f"u?(A>={PL['access_s']}?1:0):(B<{PL['access_s']}?1:0)", {"u": c, "A": ton, "B": toff}, "Fb", i)
    # fire panel test inputs
    X = "Panel"
    for k, z in enumerate(ZONES, 1):
        p.pvi(f"Line_{k}", 0, X)
    for nme in ("Common_Fault", "Silenced", "Reset"):
        p.pvb(nme, 0, X)
    bus_ok = p.pvb("Bus_OK", 1, X)
    hb_prev = p.blk("DELR", "", [0], module=X, public=False)
    hb = p.xr("u?(A<1000?A+1:0):A", {"u": bus_ok, "A": hb_prev}, "HB", X)
    p.p.wire(hb, hb_prev)
    return p


def build(out=HERE):
    progs = {"Plant": plant()}
    for n, pr in progs.items():
        pr.save(os.path.join(out, n + ".aut"))
    return progs


if __name__ == "__main__":
    progs = build()
    json.dump({n: public(p) for n, p in progs.items()}, open(os.path.join(HERE, "plant_io.json"), "w"), indent=0)
    for n, p in progs.items():
        st = p.p.stats()
        print(f"{n}.aut: {st['blocks']} blocks, {st['public']} public, modules {', '.join(st['modules'])}")
