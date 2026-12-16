#!/usr/bin/env python3
"""make_building.py [--stage S1] [--only A11,...] - the building program over all apartments of apartments.json: aggregates and the room
compensation of the heating curve.

    Bldg.aut     per apartment five inputs (T_Use, Any_Alarm, Leak, W_Day, W_Month; T_Use carries -99 when the
                 apartment is not valid: stale, out of range or window open). Valid count, median (a tracker, see
                 README, "Building"), the mean of the apartments within 2.5 K of the median taken as
                 the building temperature every 10 min, coldest / warmest with their index, apartments below 20,
                 apartments in alarm and with a leak, water today / this month, billing check against the main
                 meter, and the curve shift: 3 K/K x (21.5 - building), tau 2 h, -6..+6 K, 1 K/h, held against a
                 fall while 3 or more apartments are below 20 (the coldest-apartment guard), solar term from the
                 south / north difference, optional night setback with morning boost.
    bldg_io.json public signals; bldg_index.json: index -> apartment id (the coldest / warmest index).
"""
import json, os
from aptlib import P, HERE, public

import sys
from make_binds import apartments
CFG = json.load(open(os.path.join(HERE, "apartments.json")))
ONLY = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else None
STAGE = sys.argv[sys.argv.index("--stage") + 1] if "--stage" in sys.argv else None
APTS = apartments(ONLY, STAGE)


def building(apts=APTS):
    b = P("Bldg")
    I, AG, C, A = "Inputs", "Agg", "Comp", "Alarms"
    R = "Apts"
    n = len(apts)
    T = [b.ri(f"{a['id']}_T", "degC", R) for a in apts]
    ALM = [b.bi(f"{a['id']}_Alm", R) for a in apts]
    LK = [b.bi(f"{a['id']}_Leak", R) for a in apts]
    WD = [b.ri(f"{a['id']}_WD", "l", R) for a in apts]
    WM = [b.ri(f"{a['id']}_WM", "l", R) for a in apts]
    OT, Hour, Warp = b.ri("OT_F", "degC"), b.ri("Hour"), b.ri("Warp")
    Main_Month = b.ri("Main_Month", "l")
    b.warp(Warp, I)
    ready = b.ready(I)
    out_k = b.pvr("Outlier_K", 2.5, "K", AG)
    g_lim, g_n = b.pvr("Guard_Limit", 20.0, "degC", AG), b.pvr("Guard_Count", 3, "", AG)
    # --- valid count, median tracker --------------------------------------------------------------------------
    v = [b.xr("A>-50?1:0", {"A": t}, "", AG, public=False) for t in T]
    nv = b.tree_sum(v, AG, "N_Valid")
    b.xr(f"A*{100 / n:.6g}", {"A": nv}, "Valid_Pct", AG, "%")
    mp = b.blk("DELR", "", [21], module=AG, public=False)
    sg = [b.xr("A>-50?(A>B?1:(A<B?-1:0)):0", {"A": t, "B": mp}, "", AG, public=False) for t in T]
    ssum = b.tree_sum(sg, AG, "Median_Balance")
    med = b.xr("B>0.5?C+0.2*A/B:C", {"A": ssum, "B": nv, "C": mp}, "Median", AG, "degC")
    b.p.wire(med, mp)
    # --- trimmed mean: the valid apartments within Outlier_K of the median -----------------------------------
    kt = [b.xr("(A>-50)&(ABS(A-B)<=C)?A:0", {"A": t, "B": med, "C": out_k}, "", AG, public=False) for t in T]
    kn = [b.xr("(A>-50)&(ABS(A-B)<=C)?1:0", {"A": t, "B": med, "C": out_k}, "", AG, public=False) for t in T]
    nk = b.tree_sum(kn, AG, "N_Kept")
    kmean = b.xr("B>0.5?A/B:-99", {"A": b.tree_sum(kt, AG), "B": nk}, "Kept_Mean", AG, "degC")
    tkp = b.blk("DELR", "", [0], module=AG, public=False)
    tk = b.xr("B>=600?0:B+C", {"B": tkp, "C": b.dt}, "", AG, public=False)
    b.p.wire(tk, tkp)
    take = b.xb("s&(A>=600)&(B>0.5)", {"s": ready, "A": tkp, "B": nk}, "", AG, public=False)
    tb = b.hold(kmean, take, "T_Bldg", AG, init=21, unit="degC")
    # --- coldest / warmest with their index (1 = first apartment of apartments.json) -------------------------
    lo = [b.xr("A>-50?A:99", {"A": t}, "", AG, public=False) for t in T]
    hi = [b.xr("A>-50?A:-99", {"A": t}, "", AG, public=False) for t in T]
    vmin, imin, vmax, imax = lo[0], b.k(1, AG), hi[0], b.k(1, AG)
    for i in range(1, n):
        imin = b.xr(f"A<B?{i + 1}:C", {"A": lo[i], "B": vmin, "C": imin}, "", AG, public=False)
        vmin = b.blk("MIN", "", [], [(0, vmin), (1, lo[i])], module=AG, public=False)
        imax = b.xr(f"A>B?{i + 1}:C", {"A": hi[i], "B": vmax, "C": imax}, "", AG, public=False)
        vmax = b.blk("MAX", "", [], [(0, vmax), (1, hi[i])], module=AG, public=False)
    b.xr("B>0.5?A:-99", {"A": vmin, "B": nv}, "T_Coldest", AG, "degC")
    b.xr("B>0.5?A:0", {"A": imin, "B": nv}, "Coldest_Idx", AG)
    b.xr("B>0.5?A:-99", {"A": vmax, "B": nv}, "T_Warmest", AG, "degC")
    b.xr("B>0.5?A:0", {"A": imax, "B": nv}, "Warmest_Idx", AG)
    below = [b.xr("(A>-50)&(A<B)?1:0", {"A": t, "B": g_lim}, "", AG, public=False) for t in T]
    nbelow = b.tree_sum(below, AG, "N_Below")
    guard = b.xb("A>=B", {"A": nbelow, "B": g_n}, "Guard", AG)
    # --- side means (solar term) -------------------------------------------------------------------------------
    tv = [b.xr("A>-50?A:0", {"A": t}, "", AG, public=False) for t in T]
    side = {}
    for sd in ("N", "S"):
        idx = [i for i, a in enumerate(apts) if a["side"] == sd]
        if not idx:
            side[sd] = b.k(-99, AG); continue
        cnt = b.tree_sum([v[i] for i in idx], AG, f"N_Valid_{sd}")
        side[sd] = b.xr("B>0.5?A/B:-99", {"A": b.tree_sum([tv[i] for i in idx], AG), "B": cnt}, f"T_Mean_{sd}", AG, "degC")
    # --- counts and water --------------------------------------------------------------------------------------
    b.tree_sum([b.xr("s?1:0", {"s": x}, "", AG, public=False) for x in ALM], AG, "N_Alarm")
    b.tree_sum([b.xr("s?1:0", {"s": x}, "", AG, public=False) for x in LK], AG, "N_Leak")
    b.tree_sum(WD, AG, "W_Day_Apts", "l")
    wm = b.tree_sum(WM, AG, "W_Month_Apts", "l")
    b.xr("A>0?(A-B)/A*100:0", {"A": Main_Month, "B": wm}, "Billing_Diff", AG, "%")
    # --- room compensation ---------------------------------------------------------------------------------------
    t_tgt, gain = b.pvr("T_Target", 21.5, "degC", C), b.pvr("Comp_Gain", 3, "", C)
    v_min = b.pvr("Valid_Min", 60, "%", C)
    s_lo, s_hi, s_rate = b.pvr("Shift_Min", -6, "K", C), b.pvr("Shift_Max", 6, "K", C), b.pvr("Shift_Rate", 1, "K/h", C)
    comp_en = b.pvb("Comp_Enable", 1, C)
    ok = b.xb(f"s&t&(A>=B*{n}/100)", {"s": comp_en, "t": ready, "A": nv, "B": v_min}, "Comp_OK", C)
    tgt = b.xr("s?C*(B-A):0", {"A": tb, "B": t_tgt, "C": gain, "s": ok}, "Shift_Target", C, "K")
    filt = b.lag(tgt, 7200, 0, "Shift_Filt", C, "K")
    lim = b.xr("A<B?B:(A>C?C:A)", {"A": filt, "B": s_lo, "C": s_hi}, "Shift_Lim", C, "K")
    comp = b.rate_limit(lim, s_rate, 0, "Shift_Comp", C, "K", hold_down=guard)
    # solar: south warmer than north by more than Solar_Diff between 10 and 17 h for 30 min, north >= 21
    sol_en, sol_d, sol_max = b.pvb("Solar_Enable", 1, C), b.pvr("Solar_Diff", 1.0, "K", C), b.pvr("Solar_Max", 3, "K", C)
    n_min = b.pvr("Solar_North_Min", 21.0, "degC", C)
    dS = b.xr("(A>-50)&(B>-50)?B-A:0", {"A": side["N"], "B": side["S"]}, "Solar_dT", C, "K")
    cond = b.xb("s&(A>=10)&(A<17)&(B>C)&(D>=E)", {"s": sol_en, "A": Hour, "B": dS, "C": sol_d, "D": side["N"], "E": n_min})
    held = b.on_delay(cond, 1800, "Solar_Hold", C)
    s_tgt = b.xr("s?0-C*(A-B>1?1:(A-B<0?0:A-B)):0", {"s": held, "A": dS, "B": sol_d, "C": sol_max}, "Solar_Target", C, "K")
    solar = b.rate_limit(s_tgt, s_rate, 0, "Shift_Solar", C, "K", hold_down=guard)
    # night setback (option, off by default) and morning boost after it
    sb_en = b.pvb("Setback_Enable", 0, C)
    sb = b.xb("s&!t&((A>=23)|(A<5))&(B>=-15)", {"s": sb_en, "t": guard, "A": Hour, "B": OT}, "Setback_On", C)
    bo = b.xb("s&(A>=5)&(A<7)&(B>=-15)", {"s": sb_en, "A": Hour, "B": OT}, "Boost_On", C)
    night = b.xr("s?-4:(t?(0.3*(15-A)<8?0.3*(15-A):8):0)", {"s": sb, "t": bo, "A": OT}, "Shift_Night", C, "K")
    b.xr("A+B+C", {"A": comp, "B": solar, "C": night}, "Shift", C, "K")
    few = b.xb("s&t&!u", {"s": comp_en, "t": ready, "u": ok}, "Few_Valid", A)
    b.p.alarm("Alm_Few_Valid", few, "Too few valid apartment sensors, no room compensation", priority=3, module=A)
    return b


if __name__ == "__main__":
    b = building()
    b.save(os.path.join(HERE, "Bldg.aut"))
    json.dump(public(b), open(os.path.join(HERE, "bldg_io.json"), "w"), indent=1)
    json.dump({i + 1: a["id"] for i, a in enumerate(APTS)}, open(os.path.join(HERE, "bldg_index.json"), "w"), indent=1)
    print(f"Bldg.aut {len(list(b.p.all_blocks()))} blocks for {len(APTS)} apartments")
