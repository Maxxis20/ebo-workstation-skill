#!/usr/bin/env python3
"""make_apt.py - the APARTMENT unit: one control program for every apartment and its plant model.

    Apt.aut      control: sensor health (age from the report counter, stale / missing, range, battery), window
                 open, comfort and moisture alarms, water metering (offset on a meter swap, hour / day / month
                 litres kept over a restart), leak watch (running toilet, night flow, burst, wet sensor), monthly
                 figures, and the values the building program reads (T_Use, Any_Alarm, Leak, W_Day, W_Month).
                 The same file in every apartment; nothing in it is apartment specific.
    Sim.aut      plant model of one apartment: room heat balance, moisture balance, the wireless sensor (report
                 every 10 min, noise, battery drain, drop-out and stuck injection), the water profile with leaks.
                 Per-apartment values (area, balancing, occupants ...) are operator values written into each copy
                 by clone.py from apartments.json.
    apt_io.json  public signals of both programs.

Control description and equations: README.md.
"""
import json, os
from aptlib import P, HERE, public

SENT = -99


def apt():
    r = P("Apt")
    I, S, SE, CF, W, L, MO, A, X = "Inputs", "Set", "Sensor", "Comfort", "Water", "Leak", "Month", "Alarms", "Bldg"
    T, RHv, Seq, Batt = r.ri("T", "degC"), r.ri("RH", "%Rh"), r.ri("Seq"), r.ri("Batt", "%")
    Cold, Hot = r.ri("Cold", "l"), r.ri("Hot", "l")
    Wet = r.bi("Leak_Wet")
    Heat_On = r.bi("Heat_On")
    AH_Out = r.ri("AH_Out", "g/m3")
    Hour, Hour_Num, Day_Num, Month_Num = r.ri("Hour"), r.ri("Hour_Num"), r.ri("Day_Num"), r.ri("Month_Num")
    Warp = r.ri("Warp")
    dt = r.warp(Warp, I)
    ready = r.ready(I)
    # --- operator values (delays and limits) ------------------------------------------------------------------
    pv = lambda n, v, u="": r.pvr(n, v, u, S)
    stale_t, miss_t = pv("Stale_Time", 2700, "s"), pv("Missing_Time", 21600, "s")
    t_lo, t_hi, rh_lo, rh_hi = pv("T_Min", 5, "degC"), pv("T_Max", 40, "degC"), pv("RH_Min", 5, "%Rh"), pv("RH_Max", 100, "%Rh")
    batt_lim = pv("Batt_Limit", 20, "%")
    win_drop, win_hold = pv("Win_Drop", 1.5, "K"), pv("Win_Hold", 3600, "s")
    cold_lim, cold_d = pv("Cold_Limit", 20.0, "degC"), pv("Cold_Delay", 21600, "s")
    warm_lim, warm_d = pv("Warm_Limit", 25.0, "degC"), pv("Warm_Delay", 21600, "s")
    rhm_lim, rhp_lim, rhp_d = pv("RH_Mean_Limit", 60, "%Rh"), pv("RH_Peak_Limit", 75, "%Rh"), pv("RH_Peak_Delay", 86400, "s")
    moist_lim = pv("Moist_Limit", 4, "g/m3")
    run_d, quiet_t = pv("Run_Delay", 10800, "s"), pv("Quiet_Time", 900, "s")
    night_l, night_n = pv("Night_Litres", 5, "l"), pv("Night_Nights", 3)
    b1_lim, b1_d = pv("Burst_Limit", 12, "l/min"), pv("Burst_Delay", 1800, "s")
    b2_lim, b2_d = pv("Burst_Fast_Limit", 24, "l/min"), pv("Burst_Fast_Delay", 300, "s")
    cold_ofs, hot_ofs = pv("Cold_Offset", 0, "l"), pv("Hot_Offset", 0, "l")
    hist_reset = r.pvb("History_Reset", 0, S)           # empties the 7-day means (tests)

    # --- sensor health ------------------------------------------------------------------------------------------
    chg = r.changed(Seq, SE, ready)
    ap = r.blk("DELR", "", [0], module=SE, public=False)
    age = r.xr("s?0:(B<9999999?B+C:B)", {"s": chg, "B": ap, "C": dt}, "Age", SE, "s")
    r.p.wire(age, ap)
    stale = r.xb("A>B", {"A": age, "B": stale_t}, "Stale", SE)
    missing = r.xb("A>B", {"A": age, "B": miss_t}, "Missing", SE)
    # out of range, or not a number (a NaN fails both comparisons, so it counts as bad)
    t_rng = r.xb("!((A>=B)&(A<=C))", {"A": T, "B": t_lo, "C": t_hi}, "T_Range", SE)
    rh_rng = r.xb("!((A>=B)&(A<=C))", {"A": RHv, "B": rh_lo, "C": rh_hi}, "RH_Range", SE)
    # flat line: the value has not moved by Flat_T_Band / Flat_RH_Band for Flat_Time although reports arrive
    # (a stuck sensor that keeps sending). The reference is taken only when the value moves out of the band, so
    # it is never refreshed while the fault is on; the fault clears by itself when the value moves.
    # Only the time in which reports come counts: while the sensor is silent the timer stands still. It neither calls a sensor stuck that was
    # only silent, nor forgets a stuck one that drops out now and then (silence.py).
    flat_t, fb_t, fb_rh = pv("Flat_Time", 21600, "s"), pv("Flat_T_Band", 0.05, "K"), pv("Flat_RH_Band", 0.2, "%Rh")
    flats = []
    for q, sig, band in (("T", T, fb_t), ("RH", RHv, fb_rh)):
        refp = r.blk("DELR", "", [0], module=SE, public=False)
        moved = r.xb("ABS(A-B)>C", {"A": sig, "B": refp, "C": band}, "", SE, public=False)
        ref = r.hold(sig, moved, "", SE, public=False)
        r.p.wire(ref, refp)
        tp = r.blk("DELR", "", [0], module=SE, public=False)
        t = r.xr("s&!t?(u|(B>D)?B:B+C):0", {"s": ready, "t": moved, "u": stale, "B": tp, "C": dt, "D": flat_t}, f"{q}_Flat_T", SE, "s", public=True)
        r.p.wire(t, tp)
        flats.append(r.xb("s&!t&(A>=B)", {"s": ready, "t": moved, "A": t, "B": flat_t}, f"{q}_Flat", SE))
    t_bad = r.xb("s|t", {"s": t_rng, "t": flats[0]}, "T_Bad", SE)
    rh_bad = r.xb("s|t", {"s": rh_rng, "t": flats[1]}, "RH_Bad", SE)
    t_ok = r.xb("s&!t&!u", {"s": ready, "t": stale, "u": t_bad}, "T_Valid", SE)
    rh_ok = r.xb("s&!t&!u", {"s": ready, "t": stale, "u": rh_bad}, "RH_Valid", SE)
    s_fault = r.xb("s&!t&(u|v)", {"s": ready, "t": stale, "u": t_bad, "v": rh_bad}, "Sensor_Fault", SE)
    batt_low = r.xb("s&(A<B)", {"s": ready, "A": Batt, "B": batt_lim}, "Batt_Low", SE)
    # window open: the valid temperature fell more than Win_Drop below the highest of four samples taken every
    # 5 min (= the last 20 min); flag held Win_Hold from the moment it is seen
    tkp = r.blk("DELR", "", [0], module=SE, public=False)
    tk = r.xr("B>=300?0:B+C", {"B": tkp, "C": dt}, "", SE, public=False)
    r.p.wire(tk, tkp)
    tick5 = r.xb("A>=300", {"A": tkp}, "", SE, public=False)
    tv = r.xr(f"s?A:{SENT}", {"s": t_ok, "A": T}, "", SE, public=False)
    src, smp = tv, []
    for i in range(4):
        h = r.hold(src, tick5, "", SE, init=SENT, public=False)
        smp.append(h); src = r.prev(h, SENT, SE)
    tmax = r.xr("A", {"A": r.chain("MAX", smp, SE)}, "T_Max_20min", SE, "degC")
    drop = r.xb("s&(B>-50)&(B-A>C)", {"s": t_ok, "A": T, "B": tmax, "C": win_drop}, "Win_Drop_Seen", SE)
    window = r.pulse_hold(drop, win_hold, "Window", SE)
    use = r.xb("s&!t", {"s": t_ok, "t": window}, "T_Use_OK", X)
    r.xr(f"s?A:{SENT}", {"s": use, "A": T}, "T_Use", X, "degC")
    r.xi("s?(A<20?1:(A<23?2:(A<=25?3:4))):0", {"s": t_ok, "A": T}, "T_State", X)

    # --- comfort and moisture -----------------------------------------------------------------------------------
    cold = r.on_delay(r.xb("s&t&(A<B)", {"s": Heat_On, "t": t_ok, "A": T, "B": cold_lim}), cold_d, "Too_Cold", CF)
    warm = r.on_delay(r.xb("s&t&(A>B)", {"s": Heat_On, "t": t_ok, "A": T, "B": warm_lim}), warm_d, "Too_Warm", CF)
    new_d = r.period_change(Day_Num, ready, "New_Day", CF)
    rh_day = r.period_mean(RHv, rh_ok, new_d, "RH_Day_Mean", CF)
    rh7, rh7_full = r.shift_mean(rh_day, new_d, 7, "RH_7d", CF, reset=hist_reset)
    rh_mean_hi = r.xb("s&(A>B)", {"s": rh7_full, "A": rh7, "B": rhm_lim}, "RH_Mean_High", CF)
    rh_peak = r.on_delay(r.xb("s&(A>B)", {"s": rh_ok, "A": RHv, "B": rhp_lim}), rhp_d, "RH_Peak_High", CF)
    humid = r.xb("s|t", {"s": rh_mean_hi, "t": rh_peak}, "Humid_High", CF)
    ah = r.xr("6.112*EXP(17.67*A/(A+243.5))*B*2.1674/(273.15+A)", {"A": T, "B": RHv}, "AH_In", CF, "g/m3")
    dah = r.xr("A-B", {"A": ah, "B": AH_Out}, "AH_Excess", CF, "g/m3")
    both = r.xb("s&t", {"s": t_ok, "t": rh_ok}, "", CF, public=False)
    dah_day = r.period_mean(dah, both, new_d, "AH_Day_Mean", CF)
    # an empty slot is -99 here (an excess may be negative)
    dah7, dah7_full = r.shift_mean(dah_day, new_d, 7, "AH_7d", CF, init=-99, reset=hist_reset, empty_below=-50)
    moist = r.xb("s&(A>B)", {"s": dah7_full, "A": dah7, "B": moist_lim}, "Moist_Excess", CF)

    # --- water: meter swap offset, hour / day / month litres ----------------------------------------------------
    new_h = r.period_change(Hour_Num, ready, "New_Hour", W)
    new_m = r.period_change(Month_Num, ready, "New_Month", W)
    meters = {}
    for q, raw, man in (("Cold", Cold, cold_ofs), ("Hot", Hot, hot_ofs)):
        rp = r.prev(raw, 0, W)
        swap = r.xb("s&(B>0)&(A<B-5)", {"s": ready, "A": raw, "B": rp}, f"{q}_Swap", W)
        offp = r.blk("DELR", "", [0], module=W, public=False)
        off = r.hold(r.xr("A+B-C", {"A": offp, "B": rp, "C": raw}), swap, f"{q}_Auto_Offset", W, unit="l")
        r.p.wire(off, offp)
        # the stored offset shows one cycle after the swap: in the cycle of the swap itself the total is worked out from the last count. Without it the
        # total read 0 for one cycle and its way back counted as water drawn: the flow of that minute was the whole history of the meter
        c = r.xr("s?D+E+C:A+B+C", {"s": swap, "A": raw, "B": off, "C": man, "D": offp, "E": rp}, f"{q}_Total", W, "l")
        cp = r.prev(c, 0, W)
        out = {}
        for per, tick in (("Hour", new_h), ("Day", new_d), ("Month", new_m)):
            z = r.hold(c, tick, f"{q}_{per}_Start", W, unit="l", public=False)
            out[per] = r.xr("A-B", {"A": c, "B": z}, f"{q}_{per}", W, "l")
            r.hold(r.xr("A-B", {"A": cp, "B": r.prev(z, 0, W)}), tick, f"{q}_Last_{per}", W, unit="l")
        meters[q] = (c, out)
    wtot = r.xr("A+B", {"A": meters["Cold"][0], "B": meters["Hot"][0]}, "W_Total", W, "l")
    r.xr("A+B", {"A": meters["Cold"][1]["Day"], "B": meters["Hot"][1]["Day"]}, "W_Day", X, "l")
    r.xr("A+B", {"A": meters["Cold"][1]["Month"], "B": meters["Hot"][1]["Month"]}, "W_Month", X, "l")
    # flow (l/min) = the litres of the last full 60 s bucket (warped time). Not a lag of the pulse rate: a lag of
    # tau 60 s needs 3 min to show 24 of 25 l/min, which at real time (Warp 1) pushed the burst
    # detection to about 8 min, past the test's 4..7 min (found by test.py --live-like at warp 4; at warp 60 the lag
    # was a no-op). A bucket of 1 l pulses counts 25 l/min exactly. The bucket lags by up to one bucket: the burst delays are shortened by 60 s for it.
    wp = r.prev(wtot, 0, W)
    inc = r.xr("s&(A>=B)?A-B:0", {"s": ready, "A": wtot, "B": wp}, "", W)
    btp = r.blk("DELR", "", [0], module=W, public=False)
    bkt = r.xr("B>=60?C:B+C", {"B": btp, "C": dt}, "", W, public=False)
    r.p.wire(bkt, btp)
    tick_b = r.xb("A>=60", {"A": btp}, "", W, public=False)
    accp = r.blk("DELR", "", [0], module=W, public=False)
    acc_b = r.xr("s?A:A+B", {"s": tick_b, "A": inc, "B": accp}, "", W, public=False)
    r.p.wire(acc_b, accp)
    rate = r.hold(r.xr("B>0?A/B*60:0", {"A": accp, "B": btp}), tick_b, "Flow_Lpm", W, unit="l/min")

    # --- leak watch ----------------------------------------------------------------------------------------------
    pulse = r.xb("A>0", {"A": inc}, "", L, public=False)
    qp = r.blk("DELR", "", [0], module=L, public=False)
    qt = r.xr("s?0:(B<9999999?B+C:B)", {"s": pulse, "B": qp, "C": dt}, "No_Flow_T", L, "s")
    r.p.wire(qt, qp)
    cnp = r.blk("DELR", "", [0], module=L, public=False)
    cont = r.xr("A>=B?0:C+D", {"A": qt, "B": quiet_t, "C": cnp, "D": dt}, "Flow_Cont_T", L, "s")
    r.p.wire(cont, cnp)
    running = r.xb("A>=B", {"A": cont, "B": run_d}, "Leak_Running", L)
    hp = r.prev(Hour, 0, L)
    n_beg = r.xb("s&(A>=2)&(B<2)", {"s": ready, "A": Hour, "B": hp}, "", L, public=False)
    n_end = r.xb("s&(A>=5)&(B<5)", {"s": ready, "A": Hour, "B": hp}, "", L, public=False)
    n0 = r.hold(wtot, n_beg, "", L, public=False)
    nl = r.hold(r.xr("A-B", {"A": wtot, "B": n0}), n_end, "Night_L", L, unit="l")
    ncp = r.blk("DELR", "", [0], module=L, public=False, backup=True)
    nc = r.xr("s?(A-B>C?D+1:0):D", {"s": n_end, "A": wtot, "B": n0, "C": night_l, "D": ncp}, "Nights_Flow", L)
    r.p.wire(nc, ncp)
    night = r.xb("A>=B", {"A": nc, "B": night_n}, "Leak_Night", L)
    b1d = r.xr("A>60?A-60:0", {"A": b1_d}, "", L, public=False)    # the flow bucket already holds 60 s
    b2d = r.xr("A>60?A-60:0", {"A": b2_d}, "", L, public=False)
    b1 = r.on_delay(r.xb("A>B", {"A": rate, "B": b1_lim}), b1d, "Burst_Long", L)
    b2 = r.on_delay(r.xb("A>B", {"A": rate, "B": b2_lim}), b2d, "Burst_Fast", L)
    burst = r.xb("s|t", {"s": b1, "t": b2}, "Leak_Burst", L)
    wet = r.xb("s", {"s": Wet}, "Leak_Wet_On", L)
    ltype = r.xi("s?4:(t?3:(u?2:(v?1:0)))", {"s": wet, "t": burst, "u": running, "v": night}, "Leak_Type", L)
    leak = r.xb("A>0", {"A": ltype}, "Leak", X)
    ls = r.edge(leak, L)
    l0 = r.hold(wtot, ls, "", L, public=False)
    r.xr("s?A-B:0", {"s": leak, "A": wtot, "B": l0}, "Leak_Lost", L, "l")
    r.hold(r.xr("A*24+B", {"A": Day_Num, "B": Hour}), ls, "Leak_Since", L)

    # --- monthly figures ------------------------------------------------------------------------------------------
    tot, totp = r.acc(None, ready, new_m, MO)
    av, avp = r.acc(None, t_ok, new_m, MO)
    tsum, tsump = r.acc(T, t_ok, new_m, MO)
    rav, ravp = r.acc(None, rh_ok, new_m, MO)
    rsum, rsump = r.acc(RHv, rh_ok, new_m, MO)
    lo_c = r.xb("s&(A<20)", {"s": t_ok, "A": T}, "", MO, public=False)
    hi_c = r.xb("s&(A>25)", {"s": t_ok, "A": T}, "", MO, public=False)
    mid_c = r.xb("s&(A>=20)&(A<=25)", {"s": t_ok, "A": T}, "", MO, public=False)
    rh60_c = r.xb("s&(A>60)", {"s": rh_ok, "A": RHv}, "", MO, public=False)
    hlo, hlop = r.acc(None, lo_c, new_m, MO)
    hmid, hmidp = r.acc(None, mid_c, new_m, MO)
    hhi, hhip = r.acc(None, hi_c, new_m, MO)
    hrh, hrhp = r.acc(None, rh60_c, new_m, MO)

    def minmax(v, ok, cmp, start):
        p = r.blk("DELR", "", [start], module=MO, public=False, backup=True)
        y = r.xr(f"u?{start}:(t&(A{cmp}B)?A:B)", {"A": v, "B": p, "t": ok, "u": new_m}, "", MO)
        r.p.wire(y, p)
        return p

    tminp, tmaxp = minmax(T, t_ok, "<", 99), minmax(T, t_ok, ">", -99)
    rminp, rmaxp = minmax(RHv, rh_ok, "<", 999), minmax(RHv, rh_ok, ">", -99)
    mon = {   # month to date (from the sums of the cycle before), latched as Last_* at the month change
        "T_Mean": r.xr("B>0?A/B:-99", {"A": tsump, "B": avp}, "Mon_T_Mean", MO, "degC"),
        "T_Min": r.xr("A", {"A": tminp}, "Mon_T_Min", MO, "degC"),
        "T_Max": r.xr("A", {"A": tmaxp}, "Mon_T_Max", MO, "degC"),
        "RH_Mean": r.xr("B>0?A/B:-99", {"A": rsump, "B": ravp}, "Mon_RH_Mean", MO, "%Rh"),
        "RH_Min": r.xr("A", {"A": rminp}, "Mon_RH_Min", MO, "%Rh"),
        "RH_Max": r.xr("A", {"A": rmaxp}, "Mon_RH_Max", MO, "%Rh"),
        "H_Lo": r.xr("A/3600", {"A": hlop}, "Mon_H_Lo", MO, "h"),
        "H_Mid": r.xr("A/3600", {"A": hmidp}, "Mon_H_Mid", MO, "h"),
        "H_Hi": r.xr("A/3600", {"A": hhip}, "Mon_H_Hi", MO, "h"),
        "H_RH60": r.xr("A/3600", {"A": hrhp}, "Mon_H_RH60", MO, "h"),
        "Hours": r.xr("A/3600", {"A": totp}, "Mon_Hours", MO, "h"),
        "Avail": r.xr("B>0?A/B*100:0", {"A": avp, "B": totp}, "Mon_Avail", MO, "%"),
        "Cold_m3": r.xr("A/1000", {"A": r.prev(meters["Cold"][1]["Month"], 0, MO)}, "Mon_Cold_m3", MO, "m3"),
        "Hot_m3": r.xr("A/1000", {"A": r.prev(meters["Hot"][1]["Month"], 0, MO)}, "Mon_Hot_m3", MO, "m3"),
    }
    for k, sig in mon.items():
        r.hold(sig, new_m, f"Last_{k}", MO)

    # --- alarms ----------------------------------------------------------------------------------------------------
    alarms = (("Alm_Cold", cold, "Apartment too cold", 2), ("Alm_Warm", warm, "Apartment too warm", 3),
              ("Alm_Humid", humid, "Apartment humidity high", 3),
              ("Alm_Moist", moist, "Apartment moisture excess, too little ventilation", 3),
              ("Alm_Silent", missing, "Apartment sensor silent", 2),
              ("Alm_Sensor", s_fault, "Apartment sensor fault: out of range or flat", 3), ("Alm_Batt", batt_low, "Apartment sensor battery low", 4),
              ("Alm_Wet", wet, "Apartment leak sensor wet", 1), ("Alm_Night", night, "Apartment water flow at night", 2),
              ("Alm_Running", running, "Apartment water running continuously", 2),
              ("Alm_Burst", burst, "Apartment water burst", 1))
    for nm, src_, text, prio in alarms:
        r.p.alarm(nm, src_, text, priority=prio, module=A)
    a1 = r.xb("s|t|u|v|w|x", {"s": cold, "t": warm, "u": humid, "v": moist, "w": missing, "x": s_fault}, "", A,
              public=False)
    r.xb("p|s|t|u|v|w", {"p": a1, "s": batt_low, "t": wet, "u": night, "v": running, "w": burst}, "Any_Alarm", X)
    return r


def sim():
    s = P("Sim")
    I, AP, M, SN, WA, T = "Inputs", "Apt", "Model", "Sensor", "Water", "Test"
    TS, OT, Sun, Hour = s.ri("TS", "degC"), s.ri("OT", "degC"), s.ri("Sun"), s.ri("Hour")
    AH_Out, Duct_P, Warp = s.ri("AH_Out", "g/m3"), s.ri("Duct_P", "Pa"), s.ri("Warp")
    dt = s.warp(Warp, I)
    # per apartment (written into each copy by clone.py from apartments.json)
    s.pvr("Index", 0, "", AP)                                 # position in apartments.json (1..): the pop-up shows the id
    area, topend, bal = s.pvr("Area", 50, "", AP), s.pvr("Top_End", 1, "", AP), s.pvr("Balance", 1, "", AP)
    occ, occ_w, south = s.pvr("Occupants", 2, "", AP), s.pvr("Occ_W", 0, "W", AP), s.pvb("South", 0, AP)
    shift_h, batt0, seed = s.pvr("Use_Shift", 0, "h", AP), s.pvr("Batt_Start", 100, "%", AP), s.pvr("Seed", 0.37, "", AP)
    # test inputs
    win, down = s.pvb("Window", 0, T), s.pvb("Turned_Down", 0, T)
    t_force, rh_force = s.pvr("T_Force", -99, "degC", T), s.pvr("RH_Force", -1, "%Rh", T)
    drop, stuck, b_force = s.pvb("Drop", 0, T), s.pvb("Stuck", 0, T), s.pvr("Batt_Force", -1, "%", T)
    leak, wet = s.pvr("Leak", 0, "", T), s.pvb("Wet", 0, T)    # leak 1 drip 3 l/h, 2 toilet 6 l/h, 3 burst 25 l/min
    use_off, use_lpm = s.pvb("Use_Off", 0, T), s.pvr("Use_Lpm", 0, "l/min", T)
    swap = s.pvb("Meter_Swap", 0, T)                           # both meters replaced: they count from 0 again
    # --- room heat balance ------------------------------------------------------------------------------------------
    ua_env = s.xr("0.67*A*B", {"A": area, "B": topend}, "UA_Env", M, "W")
    # radiators sized to the apartment's losses (x1.3 at top / end too), then the balancing error 0.8..1.2
    ua_rad = s.xr("0.73*A*B*C*(s?0.3:1)", {"A": area, "B": bal, "C": topend, "s": down}, "UA_Rad", M, "W")
    q_gain = s.xr("3*A+B+C*(s?10:2)*A", {"A": area, "B": occ_w, "C": Sun, "s": south}, "Q_Gain", M, "W")
    tp = s.blk("DELR", "", [21], module=M, public=False)
    q = s.xr("A*(B-C)-(D+(t?100:0))*(C-E)+F", {"A": ua_rad, "B": TS, "C": tp, "D": ua_env, "E": OT, "F": q_gain,
                                                "t": win}, "Q_Net", M, "W")
    t_true = s.xr("B+A*C/(200000*D)", {"A": q, "B": tp, "C": dt, "D": area}, "T", M, "degC")
    s.p.wire(t_true, tp)
    # --- water profile: litres in this cycle = overlap of [hour - dt, hour] with each use window x its rate ----------
    h = s.xr("A+B<0?A+B+24:(A+B>=24?A+B-24:A+B)", {"A": Hour, "B": shift_h}, "Use_Hour", WA)
    h0 = s.xr("A-B/3600", {"A": h, "B": dt}, "", WA)
    morning = s.xr("6.5+0.2*INT((A+1)/2)", {"A": occ}, "", WA)       # one 12 min shower per person,
    evening = s.xr("20+0.2*INT(A/2)", {"A": occ}, "", WA)            # half in the morning, half in the evening
    six = s.k(6.5, WA); twenty = s.k(20, WA)

    def window(a, b, lpm):
        """litres of a use window [a, b] hours at lpm in this cycle; a, b numbers or signals"""
        if isinstance(a, (int, float)):
            ov = s.xr(f"(A<{b}?A:{b})-(B>{a}?B:{a})", {"A": h, "B": h0}, "", WA)
        else:
            ov = s.xr("(A<C?A:C)-(B>D?B:D)", {"A": h, "B": h0, "C": b, "D": a}, "", WA)
        return s.xr(f"A>0?A*{60 * lpm:g}:0", {"A": ov}, "", WA)

    shower = [window(six, morning, 10), window(twenty, evening, 10)]
    flush_l = [window(t, round(t + 1 / 60, 4), 6) for t in (7.3, 9.6, 12.4, 16.1, 18.7, 22.4)]
    taps = [window(t, round(t + 4 / 60, 4), 3) for t in (7.0, 12.0, 17.5, 21.0)]
    other = [window(18.9, 19.1, 1.2), window(10.0, 10.25, 3)]          # dishwasher, laundry
    sh_l = s.tree_sum(shower, WA)
    fl_l = s.xr("A*B", {"A": s.tree_sum(flush_l, WA), "B": occ}, "", WA)
    tap_l = s.tree_sum(taps, WA)
    ot_l = s.tree_sum(other, WA)
    # litres -> l/min over the cycle; hot share: showers 60 %, taps 50 %, the rest cold
    hot = s.xr("s|(D<=0)?0:(0.6*A+0.5*B)/D*60", {"s": use_off, "A": sh_l, "B": tap_l, "D": dt}, "", WA)
    cold = s.xr("s|(D<=0)?0:(0.4*A+0.5*B+C+E)/D*60", {"s": use_off, "A": sh_l, "B": tap_l, "C": fl_l, "D": dt,
                                                     "E": ot_l}, "", WA)
    leak_lpm = s.xr("A>2.5?25:(A>1.5?0.1:(A>0.5?0.05:0))", {"A": leak}, "Leak_Lpm", WA, "l/min")
    c_lpm = s.xr("A+B+0.6*C", {"A": cold, "B": leak_lpm, "C": use_lpm}, "Cold_Lpm", WA, "l/min")
    h_lpm = s.xr("A+0.4*B", {"A": hot, "B": use_lpm}, "H", WA, "l/min")
    s.xr("A+B", {"A": c_lpm, "B": h_lpm}, "F", WA, "l/min")
    s.meter(c_lpm, "Cold_M", WA, swap=swap)
    s.meter(h_lpm, "Hot_M", WA, swap=swap)
    showering = s.xb("A>0", {"A": sh_l}, "Showering", WA)
    # --- moisture balance: AH (g/m3), people 50 g/h each, a shower 1500 g/h, air change 0.5 1/h x fan factor --------
    vent = s.xr("A<1?1:SQRT(A/120)", {"A": Duct_P}, "Vent_Factor", M)
    ahp = s.blk("DELR", "", [7], module=M, public=False)
    g = s.xr("50*A+(s?1500:0)", {"A": occ, "s": showering}, "", M)
    ah = s.xr("B+C/3600*(A/(2.5*D)-0.5*E*(B-F))", {"A": g, "B": ahp, "C": dt, "D": area, "E": vent, "F": AH_Out},
              "AH", M, "g/m3")
    ah_c = s.xr("A<0.5?0.5:A", {"A": ah}, "", M)
    s.p.wire(ah_c, ahp)
    rh = s.xr("A*(273.15+B)/(1324.7*EXP(17.67*B/(B+243.5)))*100", {"A": ah_c, "B": t_true}, "", M)
    rh_t = s.xr("A<5?5:(A>100?100:A)", {"A": rh}, "RH", M, "%Rh")
    # --- the wireless sensor: a report every 10 min (warped), noise +-0.1 K ----------------------------------------
    tkp = s.blk("DELR", "", [0], module=SN, public=False)
    tk = s.xr("B>=600?0:B+C", {"B": tkp, "C": dt}, "", SN, public=False)
    s.p.wire(tk, tkp)
    rep = s.xb("!s&(A>=600)", {"s": drop, "A": tkp}, "Report", SN)
    take = s.xb("s&!t", {"s": rep, "t": stuck}, "", SN, public=False)
    zp = s.blk("DELR", "", [0], module=SN, public=False)
    z = s.xr("(B<0.001)|(B>0.999)?A:3.99*B*(1-B)", {"A": seed, "B": zp}, "", SN, public=False)
    s.p.wire(z, zp)
    # a forced value gets the same noise as the model's (a live sensor is never flat)
    t_m = s.xr("(A>-50?A:B)+(C-0.5)*0.2", {"A": t_force, "B": t_true, "C": z}, "", SN)
    rh_m = s.xr("(A>=0?A:B)+(C-0.5)*1", {"A": rh_force, "B": rh_t, "C": z}, "", SN)
    s.hold(t_m, take, "T_Sensor", SN, init=21, unit="degC")
    s.hold(rh_m, take, "RH_Sensor", SN, init=40, unit="%Rh")
    usedp = s.blk("DELR", "", [0], module=SN, public=False, backup=True)
    used = s.xr("B+C/86400*0.05", {"B": usedp, "C": dt}, "", SN)          # 0.05 % a day: about 5 years
    s.p.wire(used, usedp)
    bat = s.xr("A>=0?A:(B-C<0?0:B-C)", {"A": b_force, "B": batt0, "C": used}, "", SN)
    s.hold(bat, take, "Batt_Sensor", SN, init=100, unit="%")
    sqp = s.blk("DELR", "", [0], module=SN, public=False)
    sq = s.xr("s?A+1:A", {"s": rep, "A": sqp}, "Seq", SN)
    s.p.wire(sq, sqp)
    s.xb("s", {"s": wet}, "Wet_Sensor", SN)
    return s


if __name__ == "__main__":
    a, m = apt(), sim()
    a.save(os.path.join(HERE, "Apt.aut")); m.save(os.path.join(HERE, "Sim.aut"))
    json.dump({"Apt": public(a), "Sim": public(m)}, open(os.path.join(HERE, "apt_io.json"), "w"), indent=1)
    print(f"Apt.aut {len(list(a.p.all_blocks()))} blocks, Sim.aut {len(list(m.p.all_blocks()))} blocks")
