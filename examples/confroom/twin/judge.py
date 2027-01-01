#!/usr/bin/env python3
"""judge.py - reads the trace of the twin run on the server and judges the valve loops against the plain law beside them.

    python3 judge.py trace.txt                    the server run
    python3 judge.py --offline <older Room.aut>   the same 14 hours in ../../heatpump/autsim.py, to compare (NOT EBO)

Every difference has its sign: + = the program's room is warmer, or its valve further open, than under the plain law. Lowest and highest
are both shown. A row is one publish round (10 s). A round with a missing point is dropped and counted.
"""
import os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, ".."))
XS = [k + str(t) for t in (300, 1800) for k in "NOP"]
# window, from s, to s (plant time)
WIN = (("settled, 2.5 to 3 h", 9000, 10790), ("one reading +10 K at 3 h", 10800, 14390), ("one reading -10 K at 4 h", 14400, 17990),
       ("100 % by hand for 180 s at 5 h", 18000, 21590), ("outdoor +17 degC, 6 to 8 h", 21600, 28790), ("back to cold, 8 to 10 h", 28800, 35900), ("3000 W on, 10 to 12 h", 36010, 43190),
       ("3000 W off, 12 to 14 h", 43210, 50390))


def hole(times, a, b, limit=25):
    """The first stretch longer than limit s of the program's own clock without a row that touches a..b, or None. A row comes every 10 s: one lost
    row is allowed, two are not. A hole can hide a fault as well as make one, so such a window is not judged. A late row is no hole here."""
    t = sorted(times)
    return next(((x, y) for x, y in zip([a] + t, t + [b]) if y - x > limit and y > a and x < b), None)


def server(path):
    rows, cur = [], {}
    enc = "utf-16" if open(path, "rb").read(2) == b"\xff\xfe" else "utf-8"
    for line in open(path, encoding=enc, errors="replace"):
        m = re.match(r"Server 1/VL/(\S+) (\S+)\s*$", line)
        if not m:
            continue
        if m[1] in cur:                                      # the next round has begun
            rows.append(cur); cur = {}
        cur[m[1]] = float(m[2])
    need = {"Drv/Out/Time"} | {f"{x}/{n}" for x in XS for n in ("Sim/Model/T_Room", "Room/Ctrl/HV_Cmd", "Room/Ctrl/CV_Cmd")}
    good = [r for r in rows if need <= set(r)]
    if len(good) < 2:
        sys.exit(f"{len(rows)} rounds, {len(good)} complete: nothing to judge")
    print(f"{len(rows)} rounds, {len(rows) - len(good)} incomplete and dropped, "
          f"plant time {good[0]['Drv/Out/Time']:.0f} to {good[-1]['Drv/Out/Time']:.0f} s")
    print(f"longest gap between two rows {max(b['Drv/Out/Time'] - a['Drv/Out/Time'] for a, b in zip(good, good[1:])):.0f} s")
    return {int(r["Drv/Out/Time"]): {x: (r[f"{x}/Sim/Model/T_Room"], r[f"{x}/Room/Ctrl/HV_Cmd"], r[f"{x}/Room/Ctrl/CV_Cmd"])
                                     for x in XS} for r in good}


def offline(old):
    import slow_room as S
    new, old, out = S.Code(os.path.join(HERE, "..", "Room.aut")), S.Code(old), {}
    for tau in (300, 1800):
        sim = S.model(tau); ps = S.pins(sim)
        for kind in "NOP":
            code = old if kind == "O" else new
            c, m, q = S.Instance(code, "Room"), S.Instance(sim, "Sim"), S.pins(code)
            for k, v in dict(PIR=1, Sched=1, AHU_Run=1, T_Sup=18, P_Duct=80).items():
                c.ext[q[k]] = float(v)
            for k, v in dict(T_Sup=18, P_Duct=80, RH_Base=30, CO2_Out=420).items():
                m.ext[ps[k]] = float(v)
            ih = ic = 0.0
            if kind == "N":
                c.set("Set/Change_Wait", {300: 30.0, 1800: 120.0}[tau])
            for k in range(50400):
                wrong = 10 if 10800 <= k < 10803 else -10 if 14400 <= k < 14403 else 0
                hand = 18000 <= k < 18180
                m.ext[ps["OT"]] = 17.0 if 21600 <= k < 28800 else 0.0
                for n in ("RH", "CO2", "Flow", "Damper"):
                    c.ext[q[n]] = m.get("Model/" + n)
                m.set("Test/Gain_W", 3000.0 if 36000 <= k < 43200 else 0.0)
                t = m.get("Model/T") + wrong; c.ext[q["T"]] = t
                c.set("Set/HV_Man", 100.0 if hand else -1.0)
                code.step(c.v, c.st, c.ext, S.CLK)
                hv, cv = c.get("Ctrl/HV_Cmd"), c.get("Ctrl/CV_Cmd")
                if kind == "P":
                    eh, ec = 21 - t, t - 24
                    if not hand:
                        ih = ih if eh > 0 and 20 * eh + ih >= 100 else min(max(ih + eh / 15, 0), 100)
                        ic = ic if ec > 0 and 20 * ec + ic >= 100 else min(max(ic + ec / 15, 0), 100)
                    hv = 100.0 if hand else min(max(20 * eh + ih, 0), 100)
                    cv = 0.0 if hv > 0.5 else min(max(20 * ec + ic, 0), 100)
                m.ext[ps["HV"]], m.ext[ps["CV"]], m.ext[ps["VAV_SP"]] = hv, cv, c.get(S.VAV)
                sim.step(m.v, m.st, m.ext, S.CLK)
                if k % 10 == 0:
                    out.setdefault(k, {})[f"{kind}{tau}"] = (m.get("Model/T_Room"), hv, cv)
    return out


if __name__ == "__main__":
    data = offline(sys.argv[2]) if sys.argv[1] == "--offline" else server(sys.argv[1])
    print("N = this program, O = the older one, P = the plain law. K and % are differences to P, lowest .. highest.")
    print("room s  window                            N room K          N heating valve %   O room K          O heating valve %   "
          "valve % N / O / P, last 30 min")
    for tau in (300, 1800):
        for name, a, b in WIN:
            rows = [r for t, r in sorted(data.items()) if a <= t <= b]
            last = [r for t, r in sorted(data.items()) if b - 1800 <= t <= b]
            if not rows or not last:
                print(f"{tau:6d}  {name:32s}  no rows"); continue
            h = hole(data, a, b)
            if h:
                print(f"{tau:6d}  {name:32s}  NOT JUDGED: hole in the trace from {h[0]} to {h[1]} s"); continue
            cell = []
            for k in "NO":
                for i in (0, 1):
                    d = [r[f"{k}{tau}"][i] - r[f"P{tau}"][i] for r in rows]
                    cell.append(f"{min(d):+6.2f} .. {max(d):+5.2f}" if i == 0 else f"{min(d):+6.1f} .. {max(d):+6.1f}")
            sw = " / ".join(f"{min(r[f'{k}{tau}'][1] for r in last):.0f}-{max(r[f'{k}{tau}'][1] for r in last):.0f}" for k in "NOP")
            print(f"{tau:6d}  {name:32s}  {cell[0]:16s}  {cell[1]:18s}  {cell[2]:16s}  {cell[3]:18s}  {sw}")
    print("rows with both valves open:", {x: sum(r[x][1] > 0.5 and r[x][2] > 0.5 for r in data.values()) for x in XS})
