#!/usr/bin/env python3
"""make_site.py - the shared environment of both plant copies (Main and Base): plant clock, weather, PV, base load,
hot water draws (Site.aut) and the hourly price array with its ranking (Price.aut, stage 3).

    Site.aut    Clock: dt = TCYC x Warp, plant time since the last sync, absolute plant seconds since day 0 00:00
                (day 0 = a Monday), time of day, hour, day, weekday 1 Mon .. 7 Sun, day of year, 5 min and hour
                counters. The wall clock blocks (HOUR, WDAY) are NOT used: plant time is the only clock.
                Weather: outdoor sine (min 05:00, max 15:00) or an override with a ramp rate (K/h, 0 = step).
                PV: 30 kWp x 0.8 x sin(pi (h - 6) / 14) x cloud (0.4 at 11-12), 06-20. Base load 8 kW, 12 at 17-21.
                Hot water draw profile (2400 l/day: 35 % 06-09, 40 % 17-22, rest spread) plus a test pulse.
    Price.aut   48 hourly prices written from outside (Set/P00 .. P47, c/kWh, energy + transfer), the hour number
                of P00 (Set/Start, plant hour counter of the Site clock) and the count (24..48); or the built-in test
                profile of test 13 (Set/Test = 1: today's and tomorrow's hours from 00:00, day 2 = day 1 + 2).
                Rank of the current hour among the known hours from now, mean, class with hysteresis:
                Class 1 cheap, 2 expensive, 0 normal (also when fewer than 12 hours are known).
    site_io.json  public signals.
"""
import json, os
from hplib import P, HERE, public, num

TEST13 = [3, 2, 2, 2, 3, 5, 12, 18, 20, 15, 8, 6, 5, 5, 6, 9, 16, 25, 30, 22, 14, 8, 5, 4]


def site():
    s = P("HPP_SITE")
    I, C, W, V, D = "Inputs", "Clock", "Weather", "PV", "Draw"
    warp = s.pvr("Warp", 10, C)                                   # plant seconds per wall second
    s.use_warp(warp, C)
    # clock outputs are XPR with INT(): an XPI saturates at 32767 (Min5 after 113 plant days) and its rounding of a
    # real is not proven on the server; INT() of a real is (skill findings, "Fire matrix on the bench")
    s.xr("A<1?1:A", {"A": warp}, "Warp_Eff", C)                    # bound into every other program
    base = s.pvr("Base", 0, C, "s")                               # plant seconds since day 0 00:00 at the sync
    sync = s.pvb("Sync", 0, C)                                    # command: any change restarts plant time at Base
    doy0 = s.pvi("Doy0", 335, C)                                  # day of year of day 0 (335 = 1 December)
    tp = s.since(s.changed(sync, C, binary=True), "Tp", C, init=0)   # plant seconds since the sync
    ab = s.xr("A+B", {"A": base, "B": tp}, "Abs", C, "s")
    day = s.xr("INT(A/86400)", {"A": ab}, "Day", C)
    tod = s.xr("A-B*86400", {"A": ab, "B": day}, "Tod", C, "s")
    hf = s.xr("A/3600", {"A": tod}, "Hf", C, "h")
    s.xr("INT(A)", {"A": hf}, "Hour", C)
    s.xr("A-INT(A/7)*7+1", {"A": day}, "Wday", C)                 # day 0 is a Monday: 1 Mon .. 7 Sun
    s.xr("A+B-INT((A+B)/365)*365", {"A": day, "B": doy0}, "Doy", C)
    s.xr("INT(A/300)", {"A": ab}, "Min5", C)
    s.xr("INT(A/3600)", {"A": ab}, "HourN", C)

    mean, amp = s.pvr("Tout_Mean", -8, W, "degC"), s.pvr("Tout_Amp", 4, W, "K")
    on, ovr, rate = s.pvb("Ovr_On", 0, W), s.pvr("Ovr", -18, W, "degC"), s.pvr("Ovr_Rate", 0, W, "K")
    ph = s.xr("A>=5&A<15?(A-5)/10:(A<5?A+9:A-15)/14+1", {"A": hf}, "", W, public=False)
    sine = s.xr("B-C*COS(3.14159*A)", {"A": ph, "B": mean, "C": amp}, "T_Sine", W, "degC")
    tprev = s.blk("DELR", "", [-8], module=W, public=False)
    stp = s.xr("A*B/3600", {"A": rate, "B": s.dt}, "", W, public=False)           # K per cycle, 0 = step
    ramp = s.xr("C<=0?A:(A>B+C?B+C:(A<B-C?B-C:A))", {"A": ovr, "B": tprev, "C": stp}, "", W, public=False)
    tout = s.xr("s?A:B", {"A": ramp, "B": sine, "s": on}, "T_Out", W, "degC")
    s.p.wire(tout, tprev)
    # the outdoor SENSOR the controllers read: 0 degC is a real value, so a range cannot see a binding that is gone. The status
    # is 1 = good for that reason: without its source it reads 0 = bad. Test: Tout_Fail
    tf = s.pvb("Tout_Fail", 0, W)
    s.xr("s?150:A", {"A": tout, "s": tf}, "T_Out_Sens", W, "degC")
    s.xb("!s", {"s": tf}, "Ok_Out", W)

    pv_on, kwp, cloud = s.pvb("PV_On", 1, V), s.pvr("kWp", 30, V, "kW"), s.pvb("Cloud_On", 1, V)
    raw = s.xr("A>=6&A<20?B*0.8*SIN(3.14159*(A-6)/14):0", {"A": hf, "B": kwp}, "", V, public=False)
    s.xr("t?(s&A>=11&A<12?B*0.4:B):0", {"A": hf, "B": raw, "s": cloud, "t": pv_on}, "P_PV", V, "kW")
    bl, ble = s.pvr("Base_kW", 8, V, "kW"), s.pvr("Base_Eve", 12, V, "kW")
    s.xr("A>=17&A<21?C:B", {"A": hf, "B": bl, "C": ble}, "P_Base", V, "kW")

    hw_on, daily = s.pvb("HW_On", 1, D), s.pvr("Daily", 2400, D, "l")
    pls, pmin, pgo = s.pvr("Pulse_Ls", 0.5, D, "l/s"), s.pvr("Pulse_Min", 20, D, "min"), s.pvb("Pulse_Go", 0, D)
    fac = s.xr("A>=6&A<9?2.8:(A>=17&A<22?1.92:0.375)", {"A": hf}, "", D, public=False)   # 35 % / 3 h, 40 % / 5 h
    pt = s.since(s.changed(pgo, D, binary=True), "Pulse_T", D)
    s.xr("(s?A*B/86400:0)+(C<D*60?E:0)", {"A": daily, "B": fac, "C": pt, "D": pmin, "E": pls, "s": hw_on},
         "Draw", D, "l/s")
    return s


def price():
    s = P("HPP_PRICE")
    I, S, R = "Inputs", "Set", "Rank"
    hn, day = s.ri("HourN", I), s.ri("Day", I)
    test = s.pvb("Test", 0, S)
    start, cnt = s.pvr("Start", 0, S, "h"), s.pvi("Count", 0, S)
    mrg, nmin = s.pvr("Margin", 3, S, "c/kWh"), s.pvi("N_Min", 12, S)
    st = s.xr("s?B*24:A", {"A": start, "B": day, "s": test}, "Start_Eff", R, "h")
    c = s.xr("s?48:A", {"A": cnt, "s": test}, "Count_Eff", R)
    h = s.xi("A-B", {"A": hn, "B": st}, "Slot", R)                # index of the current hour in the array
    n = s.xr("A-B<0?0:A-B", {"A": c, "B": h}, "N_Known", R)
    q = []
    for j in range(48):
        pj = s.pvr(f"P{j:02d}", 10, S, "c/kWh")
        prof = TEST13[j % 24] + (2 if j >= 24 else 0)
        q.append(s.xr(f"s?{prof}:A", {"A": pj, "s": test}, f"Q{j:02d}", "Arr", "c/kWh"))
    pn = s.tree([s.xr(f"A={j}?B:0", {"A": h, "B": q[j]}, "", "Now", public=False) for j in range(48)], "+", "Now",
                "P_Now", "c/kWh")
    rk = s.tree([s.xr(f"A<={j}&{j}<B?(C<D?1:(C>D?1000:0)):0", {"A": h, "B": c, "C": q[j], "D": pn}, "", R, public=False)
                 for j in range(48)], "+", R)
    sm = s.tree([s.xr(f"A<={j}&{j}<B?C:0", {"A": h, "B": c, "C": q[j]}, "", R, public=False) for j in range(48)],
                "+", R)
    lt = s.xr("A-INT(A/1000)*1000", {"A": rk}, "N_Cheaper", R)
    gt = s.xi("INT(A/1000)", {"A": rk}, "N_Dearer", R)
    mean = s.xr("B>0?A/B:0", {"A": sm, "B": n}, "Mean", R, "c/kWh")
    known = s.xb("A>=B", {"A": n, "B": nmin}, "Known", R)
    ce = s.xb("k&A<B/4&C<=D-E", {"A": lt, "B": n, "C": pn, "D": mean, "E": mrg, "k": known}, "Cheap_In", R)
    cl = s.xb("!k|A>=B/3", {"A": lt, "B": n, "k": known}, "", R, public=False)
    cheap = s.latch(ce, cl, "Cheap", R)
    ee = s.xb("k&A<B/4&C>=D+E", {"A": gt, "B": n, "C": pn, "D": mean, "E": mrg, "k": known}, "Exp_In", R)
    el = s.xb("!k|A>=B/3", {"A": gt, "B": n, "k": known}, "", R, public=False)
    exp_ = s.latch(ee, el, "Expensive", R)
    s.xi("s?1:(t?2:0)", {"s": cheap, "t": exp_}, "Class", R)
    return s


def build(out=HERE):
    progs = {"Site": site(), "Price": price()}
    for nme, p in progs.items():
        p.save(os.path.join(out, nme + ".aut"))
    return progs


if __name__ == "__main__":
    progs = build()
    json.dump({n: public(p) for n, p in progs.items()}, open(os.path.join(HERE, "site_io.json"), "w"), indent=0)
    for n, p in progs.items():
        st = p.p.stats()
        print(f"{n}.aut: {st['blocks']} blocks, {st['public']} public, modules {', '.join(st['modules'])}")
