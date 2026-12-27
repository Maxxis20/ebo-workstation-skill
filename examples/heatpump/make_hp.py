#!/usr/bin/env python3
"""make_hp.py - the HEATPUMP type (one Function Block program, one copy per entry of heatpumps.json) and its
plant model (one HPSim copy per unit).

    HP.aut      start sequence (step chain), minimum run / off, starts in any 60 min, condenser margin ("cannot
                deliver"), brine low with recovery wait, flow proof, fault trips and lock-out, charge pump speed PI
                (velocity form, tracks its final command), counters (run hours, starts total / 60 min / today, heat
                and electricity kWh, COP now as 5 min block mean, COP today, SPF since 1 September), wear score for
                lead / lag, state, alarms. Plant time throughout (dt = TCYC x Warp).
    HPSim.aut   the unit's model: Q = Q_nom (1 + a T_bi - b (T_co - 35)), COP = c0 + c1 T_bi - c2 (T_co - 35)
                clamped 1.5..7, P_el = Q / COP, Q_evap = Q - P_el, Q lags a start by 2 min, T_co = T_ci + Q / (m cp)
                with the condenser flow the controller's pump command gives, T_bo = T_bi - Q_evap / (2.5 x 3.9);
                flow switches (5 s), fault and test injections.
    hp_io.json  public signals.

Step: 0 OFF, 1 STARTING (brine + charge pump, waiting for both flow proofs), 2 RUNNING (compressor), 3 POST-RUN
(charge pump 120 s). State (HMI): 0 off, 1 starting, 2 running, 3 hot water, 4 cannot deliver, 5 fault, 6 locked,
7 post-run, 8 brine low (recovery wait).
"""
import json, os
from hplib import P, HERE, public, num, load

NEG = -9999999                                                    # "never" time stamp


def hp():
    d = P("HEATPUMP")
    I, S = "Inputs", "Set"
    warp = d.ri("Warp", I)
    d.use_warp(warp, I)
    tp, day, doy, m5 = d.ri("Tp", I, "s"), d.ri("Day", I), d.ri("Doy", I), d.ri("Min5", I)
    dem_in, hw = d.bi("Demand", I), d.bi("HW", I)
    req = d.ri("Tco_Req", I, "degC")
    tbi, tbo, tci, tco = (d.ri(n, I, "degC") for n in ("T_Bi", "T_Bo", "T_Ci", "T_Co"))
    rfb, flt, bfl, cfl = d.bi("Run_Fb", I), d.bi("Fault", I), d.bi("BFlow", I), d.bi("CFlow", I)
    pel, mc = d.ri("P_El", I, "kW"), d.ri("M_C", I, "kg/s")
    okin = {n: d.bi("Ok_" + n, I) for n in ("T_Bi", "T_Bo", "T_Ci", "T_Co")}      # status, 1 = good (no source: 0 = bad)

    en, mode = d.pvb("Enable", 1, S), d.pvi("Dem_Mode", 0, S)       # 0 auto, 1 forced off, 2 forced on (tests)
    qnom = d.pvr("Q_Nom", 40, S, "kW")
    d.pvi("Unit_No", 1, S)                                          # 1, 2 ... (heatpumps.json order): the shared pop-up shows the id and lead / lag by it
    sofs = d.pvr("Score_Ofs", 0, S, "h")                            # wear of a used unit at commissioning
    min_run, min_off = d.pvr("Min_Run", 1200, S, "s"), d.pvr("Min_Off", 900, S, "s")
    max_st, st_win = d.pvr("Max_Starts", 3, S), d.pvr("Start_Win", 3600, S, "s")
    flow_t, post_t = d.pvr("Flow_T", 30, S, "s"), d.pvr("Post_T", 120, S, "s")
    cap, margin, cnd_t = d.pvr("Tco_Cap", 55, S, "degC"), d.pvr("Tco_Margin", 57, S, "degC"), d.pvr("CND_T", 120, S, "s")
    bl_lim, bl_t = d.pvr("BL_Lim", -5, S, "degC"), d.pvr("BL_T", 60, S, "s")
    bl_wait_t, bl_rst = d.pvr("BL_Wait", 1800, S, "s"), d.pvr("BL_Restart", 0, S, "degC")
    trip_win = d.pvr("Trip_Win", 86400, S, "s")
    reset = d.pvb("Reset", 0, S)                                    # command: acts on any change
    kp, ti = d.pvr("Kp", 0.05, S, "kg/s"), d.pvr("Ti", 20, S, "s")
    mmin, mmax, mdes = d.pvr("M_Min", 0.8, S, "kg/s"), d.pvr("M_Max", 2.4, S, "kg/s"), d.pvr("M_Design", 1.9, S, "kg/s")

    # --- sensors ----------------------------------------------------------------------------------------------
    # good = status good and inside the range, written so that a value that is not a number fails it. While bad the last good
    # value stands in for it (the pump speed loop and the counters never see the bad one). Brine out and condenser out carry
    # the frost and the pressure limit: without one of them for 30 s the unit stops and counts as lost, like on a fault but
    # no trip, and may start again when the reading is back
    V = "Sensors"
    good, val = {}, {}
    for n, x, rng, ini in (("T_Bi", tbi, "A>=0-40&A<=60", 0), ("T_Bo", tbo, "A>=0-40&A<=60", 0),
                           ("T_Ci", tci, "A>=2&A<=110", 30), ("T_Co", tco, "A>=2&A<=110", 30)):
        good[n] = d.xb("s&" + rng, {"A": x, "s": okin[n]}, "", V, public=False)
        val[n] = d.keep(x, good[n], "", V, init=ini, unit="degC")
    tbi, tbo, tci, tco = (val[n] for n in ("T_Bi", "T_Bo", "T_Ci", "T_Co"))
    sns = d.on_delay(d.xb("!(s&t)", {"s": good["T_Bo"], "t": good["T_Co"]}, "", V, public=False), 30, "Lost_Prot", V)
    snsa = d.on_delay(d.xb("!(s&t&u&v)", dict(zip("stuv", good.values())), "", V, public=False), 30, "Bad", V)
    okm = d.xb("s&t&A>=0&A<=200&B>=0&B<=20", {"A": pel, "B": mc, "s": good["T_Ci"], "t": good["T_Co"]}, "Meas_Ok", V)
    pel = d.xr("A>=0&A<=200?A:0", {"A": pel}, "", V, public=False)
    mc = d.xr("A>=0&A<=20?A:0", {"A": mc}, "", V, public=False)

    # --- protections -----------------------------------------------------------------------------------------
    R = "Prot"
    sp_prev = d.blk("DELI", "", [0], module=R, public=False)        # step of the cycle before
    comp_prev = d.xb("A=2", {"A": sp_prev}, "", R, public=False)
    rst = d.changed(reset, R, binary=True)
    dem = d.xb("A=2|(A=0&s)", {"A": mode, "s": dem_in}, "Dem", R)
    # brine low: brine out below the limit for 60 s while running -> stop, wait 30 min AND brine in above 0
    bl_trip = d.on_delay(d.xb("s&A<B", {"A": tbo, "B": bl_lim, "s": comp_prev}, "", R, public=False), bl_t, "BL_Trip", R)
    bl_since = d.since(d.edge(bl_trip, R), "BL_Since", R)
    bl_wait = d.latch(bl_trip, d.xb("s&A>=B&C>D", {"A": bl_since, "B": bl_wait_t, "C": tbi, "D": bl_rst, "s": good["T_Bi"]},
                                    "", R, public=False), "BL_Wait", R)
    # condenser: above the margin for 2 min, or at the maximum, while running -> "cannot deliver", no lock-out
    cnd_c = d.on_delay(d.xb("s&A>B", {"A": tco, "B": margin, "s": comp_prev}, "", R, public=False), cnd_t, "CND_Over", R)
    cnd_trip = d.xb("s", {"s": cnd_c}, "CND_Trip", R)
    off_prev = d.blk("DELR", "", [9999999], module=R, public=False)
    cnd = d.latch(cnd_trip, d.xb("!s&t&A>=B&C<D-3", {"A": off_prev, "B": min_off, "C": tci, "D": cap, "s": comp_prev, "t": good["T_Ci"]},
                                 "", R, public=False), "CND", R)
    # flow proof: both flows within Flow_T of the start, and kept while running (10 s)
    sT_prev = d.blk("DELR", "", [0], module=R, public=False)
    nf_start = d.xb("A=1&B>=C&!(s&t)", {"A": sp_prev, "B": sT_prev, "C": flow_t, "s": bfl, "t": cfl}, "", R,
                    public=False)
    nf_run = d.on_delay(d.xb("u&!(s&t)", {"s": bfl, "t": cfl, "u": comp_prev}, "", R, public=False), 10, "NF_Run", R)
    nf = d.xb("s|t", {"s": nf_start, "t": nf_run}, "NF_Trip", R)
    nf_b = d.latch(d.xb("s&!t", {"s": nf, "t": bfl}, "", R, public=False),
                   d.xb("u|(s&t&A=2)", {"A": sp_prev, "s": bfl, "t": cfl, "u": rst}, "", R, public=False), "NF_Brine", R)
    nf_c = d.latch(d.xb("s&!t", {"s": nf, "t": cfl}, "", R, public=False),
                   d.xb("u|(s&t&A=2)", {"A": sp_prev, "s": bfl, "t": cfl, "u": rst}, "", R, public=False), "NF_Cond", R)
    # trips (fault, no flow) -> 3 within 24 h = lock-out until reset
    trip = d.xb("s|t", {"s": d.edge(flt, R), "t": d.edge(nf, R)}, "Trip", R)
    take = d.xb("s|t", {"s": trip, "t": rst}, "", R, public=False)
    t1p = d.blk("DELR", "", [NEG], module=R, public=False)
    t2p = d.blk("DELR", "", [NEG], module=R, public=False)
    t1 = d.hold(d.xr(f"s?(0-{-NEG}):A", {"A": tp, "s": rst}, "", R, public=False), take, "Trip1", R, init=NEG, unit="s")
    t2 = d.hold(d.xr(f"s?(0-{-NEG}):A", {"A": t1p, "s": rst}, "", R, public=False), take, "Trip2", R, init=NEG, unit="s")
    d.p.wire(t1, t1p); d.p.wire(t2, t2p)
    # a stamp later than the plant time is from before a clock sync (Tp restarts at 0): it does not count
    lock = d.latch(d.xb("s&A-B<=C&A>=B", {"A": tp, "B": t2p, "C": trip_win, "s": trip}, "", R, public=False), rst,
                   "Lock", R)
    prot = d.xb("!p|q|r|s|t|u|v|w", {"p": en, "q": flt, "r": lock, "s": bl_trip, "t": cnd_trip, "u": nf_run, "v": cnd, "w": sns},
                "Prot", R)

    # --- starts in any 60 min (the last three start times) ----------------------------------------------------
    C = "Count"
    st_edge = d.blk("DELB", "", [0], module=C, public=False)          # start of the cycle before (set below)
    s1p = d.blk("DELR", "", [NEG], module=C, public=False)
    s2p = d.blk("DELR", "", [NEG], module=C, public=False)
    s1 = d.hold(tp, st_edge, "Start1", C, init=NEG, unit="s")
    s2 = d.hold(s1p, st_edge, "Start2", C, init=NEG, unit="s")
    s3 = d.hold(s2p, st_edge, "Start3", C, init=NEG, unit="s")
    d.p.wire(s1, s1p); d.p.wire(s2, s2p)
    n60 = d.xi("(A-B<E)*(A>=B)+(A-C<E)*(A>=C)+(A-D<E)*(A>=D)", {"A": tp, "B": s1, "C": s2, "D": s3, "E": st_win},
               "Starts_60", C)                                   # (A>=B): not a stamp from before a clock sync

    # --- step chain -------------------------------------------------------------------------------------------
    Q = "Seq"
    lost = d.xb("q|r|s|t|u", {"q": flt, "r": lock, "s": cnd, "t": bl_wait, "u": sns}, "Lost", Q)
    blocked = d.xb("!p|q|A<B|C>=D", {"A": off_prev, "B": min_off, "C": n60, "D": max_st, "p": en, "q": lost},
                   "Blocked", Q)
    go = d.xb("s&!t", {"s": dem, "t": blocked}, "Go", Q)
    rT_prev = d.blk("DELR", "", [0], module=Q, public=False)
    stop1 = d.xb("q|!s", {"q": prot, "s": dem}, "", Q, public=False)
    stop2 = d.xb("q|(!s&A>=B)", {"A": rT_prev, "B": min_run, "q": prot, "s": dem}, "", Q, public=False)
    ok = d.xb("s&t", {"s": bfl, "t": cfl}, "Flows_OK", Q)
    n1 = d.xi("A=0&p?1:(A=1&q?0:(A=1&r?2:(A=1&B>=C?0:A)))",
              {"A": sp_prev, "B": sT_prev, "C": flow_t, "p": go, "q": stop1, "r": ok}, "", Q, public=False)
    step = d.xi("A=2&s?3:(A=3&B>=C?0:D)", {"A": sp_prev, "B": sT_prev, "C": post_t, "D": n1, "s": stop2}, "Step", Q)
    d.p.wire(step, sp_prev)
    st_t = d.since(d.changed(step, Q), "Step_T", Q)
    d.p.wire(st_t, sT_prev)
    comp = d.xb("A=2&!q", {"A": step, "q": prot}, "Comp", Q)
    d.xb("A=1|A=2", {"A": step}, "Brine_Req", Q)
    cp = d.xb("A>=1", {"A": step}, "CP_Cmd", Q)
    run_t = d.timer(comp, "Run_T", Q)
    d.p.wire(run_t, rT_prev)
    off_t = d.since(d.xb("s|t", {"s": d.edge(comp, Q, falling=True), "t": nf}, "", Q, public=False), "Off_T", Q)
    d.p.wire(off_t, off_prev)
    d.p.wire(d.edge(comp, Q), st_edge)
    d.xr("s?(A<B?B-A:0):0", {"A": run_t, "B": min_run, "s": comp}, "Run_Left", Q, "s")
    d.xr("!s&A<B?B-A:0", {"A": off_t, "B": min_off, "s": comp}, "Off_Left", Q, "s")
    d.xr("s&A<B?B-A:0", {"A": bl_since, "B": bl_wait_t, "s": bl_wait}, "BL_Left", Q, "s")

    # --- condenser out set value, charge pump speed (velocity PI, more flow when too hot) ------------------------
    M = "Pump"
    tsp = d.xr("A<B?A:B", {"A": req, "B": cap}, "Tco_Sp", M, "degC")
    d.pi(tsp, tco, kp, ti, mmin, mmax, comp, mdes, "M_Cmd", M, reverse=True, unit="kg/s")

    # --- counters ---------------------------------------------------------------------------------------------
    one = d.k(1, C)
    run_h = d.acc(one, comp, None, "Run_H", C, scale=1 / 3600, unit="h")
    sedge = d.edge(comp, C)
    st_tot = d.blk("DELR", "", [0], module=C, public=False, backup=True)
    starts = d.xr("s?A+1:A", {"A": st_tot, "s": sedge}, "Starts", C)
    d.p.wire(starts, st_tot)
    day_ch = d.changed(day, C)
    st_day = d.blk("DELR", "", [0], module=C, public=False, backup=True)
    sd = d.xr("t?(s?1:0):(s?A+1:A)", {"A": st_day, "s": sedge, "t": day_ch}, "Starts_Day", C)
    d.p.wire(sd, st_day)
    # COP and SPF divide two sums: while one of their four readings is bad neither sum grows, or the ratio is wrong for a year
    meas = d.xb("s&t", {"s": cfl, "t": okm}, "", C, public=False)
    pelm = d.xr("s?A:0", {"A": pel, "s": okm}, "", C, public=False)
    q = d.xr("s&B>0.05&C>D?B*4.19*(C-D):0", {"B": mc, "C": tco, "D": tci, "s": meas}, "Q_Heat", C, "kW")
    d.acc(q, None, None, "E_Heat", C, scale=1 / 3600, unit="kWh")
    d.acc(pel, None, None, "E_El", C, scale=1 / 3600, unit="kWh")
    m5ch = d.changed(m5, C)
    q5 = d.acc(q, None, m5ch, "", C, backup=False)
    p5 = d.acc(pelm, None, m5ch, "", C, backup=False)
    q5p, p5p = d.prev(q5, 0, C), d.prev(p5, 0, C)
    d.hold(d.xr("B>0.001?A/B:0", {"A": q5p, "B": p5p}, "", C, public=False), m5ch, "COP_Now", C)
    qd, pd = d.acc(q, None, day_ch, "Q_Day", C, 1 / 3600, "kWh"), d.acc(pelm, None, day_ch, "P_Day", C, 1 / 3600, "kWh")
    d.xr("B>0.01?A/B:0", {"A": qd, "B": pd}, "COP_Day", C)
    spf_rst = d.xb("s&A=244", {"A": doy, "s": d.changed(doy, C)}, "", C, public=False)      # 1 September
    qs, ps = d.acc(q, None, spf_rst, "Q_SPF", C, 1 / 3600, "kWh"), d.acc(pelm, None, spf_rst, "P_SPF", C, 1 / 3600, "kWh")
    d.xr("B>0.01?A/B:0", {"A": qs, "B": ps}, "SPF", C)
    d.xr("A+0.5*B+C", {"A": run_h, "B": starts, "C": sofs}, "Score", C, "h")

    # --- state and availability ---------------------------------------------------------------------------------
    St = "State"
    d.xi("l?6:(f?5:(c?4:(w?8:(A=2?(h?3:2):(A=1?1:(A=3?7:0))))))",
         {"A": step, "c": cnd, "f": d.xb("s|t", {"s": flt, "t": sns}, "", St, public=False), "h": hw, "l": lock, "w": bl_wait}, "State", St)
    d.xb("p&!(q|r|s|t|u)", {"p": en, "q": flt, "r": lock, "s": cnd, "t": bl_wait, "u": sns}, "Avail", St)
    d.xb("s&!t", {"s": comp, "t": rfb}, "Fb_Missing", St)
    lim = d.xb("s&A=0&B>=C", {"A": step, "B": n60, "C": max_st, "s": dem}, "Start_Limit", St)

    Al = "Alarms"
    d.p.alarm("Fault", flt, "Heat pump fault: unit stopped", priority=2, module=Al)
    d.p.alarm("Lockout", lock, "Heat pump locked out: 3 trips in 24 h, manual reset", priority=1, module=Al)
    d.p.alarm("Cannot_Deliver", cnd, "Heat pump cannot deliver: condenser out above 57 degC, peak takes over",
              priority=2, module=Al)
    d.p.alarm("Brine_Low", bl_wait, "Brine out below -5 degC for 60 s: unit stopped, 30 min recovery", priority=1,
              module=Al)
    d.p.alarm("No_Brine_Flow", nf_b, "No brine flow proof: unit not started", priority=2, module=Al)
    d.p.alarm("No_Cond_Flow", nf_c, "No condenser flow proof: unit not started", priority=2, module=Al)
    d.p.alarm("Sensor", snsa, "Heat pump sensor bad (brine or condenser); without brine out or condenser out the unit stops",
              priority=2, module=Al)
    d.p.alarm("Start_Limit", lim, "Start limit reached: 3 starts in 60 min, start delayed", priority=3, module=Al)
    return d


def sim():
    s = P("HEATPUMP_SIM")
    I, S, M = "Inputs", "Set", "Model"
    warp = s.ri("Warp", I)
    s.use_warp(warp, I)
    comp, cp, bp = s.bi("Comp", I), s.bi("CP", I), s.bi("Brine_Pump", I)
    mcmd, tci_pl, tbi = s.ri("M_Cmd", I, "kg/s"), s.ri("T_Ci_Plant", I, "degC"), s.ri("T_Bi", I, "degC")
    qn = s.pvr("Q_Nom", 40, S, "kW")
    a, b = s.pvr("Q_Bi", 0.025, S), s.pvr("Q_Co", 0.006, S)
    c0, c1, c2 = s.pvr("COP0", 4.6, S), s.pvr("COP_Bi", 0.09, S), s.pvr("COP_Co", 0.075, S)
    flt, bff, cff = s.pvb("Fault", 0, S), s.pvb("BF_Fail", 0, S), s.pvb("CF_Fail", 0, S)
    tci_on, tci_v = s.pvb("Tci_On", 0, S), s.pvr("Tci_Val", 56, S, "degC")

    run = s.xb("s&!t", {"s": comp, "t": flt}, "Run_Fb", M)
    tci = s.xr("s?A:B", {"A": tci_v, "B": tci_pl, "s": tci_on}, "T_Ci", M, "degC")
    tco_p = s.blk("DELR", "", [30], module=M, public=False)
    qss = s.xr("A*(1+B*C-D*(E-35))", {"A": qn, "B": a, "C": tbi, "D": b, "E": tco_p}, "Q_SS", M, "kW")
    qp = s.blk("DELR", "", [0], module=M, public=False)
    q = s.xr("s?B+(A-B)*(C<120?C/120:1):0", {"A": qss, "B": qp, "C": s.dt, "s": run}, "Q", M, "kW")
    s.p.wire(q, qp)
    cop_r = s.xr("A+B*C-D*(E-35)", {"A": c0, "B": c1, "C": tbi, "D": c2, "E": tco_p}, "", M, public=False)
    cop = s.xr("A<1.5?1.5:(A>7?7:A)", {"A": cop_r}, "COP", M)
    pel = s.xr("s?A/B:0", {"A": q, "B": cop, "s": run}, "P_El", M, "kW")
    m = s.xr("s&!t?A:0", {"A": mcmd, "s": cp, "t": cff}, "M", M, "kg/s")
    raw = s.xr("B>0.1?A+C/(B*4.19):A+C/2", {"A": tci, "B": m, "C": q}, "", M, public=False)
    tco = s.xr("A>60?60:A", {"A": raw}, "T_Co", M, "degC")      # the unit unloads at its 60 degC pressure limit
    s.p.wire(tco, tco_p)
    bf = s.on_delay(s.xb("s&!t", {"s": bp, "t": bff}, "", M, public=False), 5, "BFlow", M, public=True)
    s.on_delay(s.xb("A>0.5", {"A": m}, "", M, public=False), 5, "CFlow", M, public=True)
    qe = s.xr("s?A-B:0", {"A": q, "B": pel, "s": bf}, "Q_Evap", M, "kW")
    tbo = s.xr("s?A-B/9.75:A", {"A": tbi, "B": qe, "s": bf}, "T_Bo", M, "degC")       # 2.5 kg/s x 3.9 kJ/kgK
    s.xb("s", {"s": flt}, "Fault_Out", M)
    s.xr("A", {"A": tbi}, "T_Bi_Out", M, "degC")
    # the unit's four sensors as the controller reads them, status 1 = good. Set/Sens_Fail: 1 T_Bi, 2 T_Bo, 3 T_Ci, 4 T_Co fails
    sf = s.pvi("Sens_Fail", 0, S)
    for i, (n, x) in enumerate((("T_Bi", tbi), ("T_Bo", tbo), ("T_Ci", tci), ("T_Co", tco)), 1):
        s.xr(f"B={i}?150:A", {"A": x, "B": sf}, n, "Sens", "degC")
        s.xb(f"A!={i}", {"A": sf}, "Ok_" + n, "Sens")
    return s


def build(out=HERE):
    progs = {"HP": hp(), "HPSim": sim()}
    for n, p in progs.items():
        p.save(os.path.join(out, n + ".aut"))
    return progs


if __name__ == "__main__":
    progs = build()
    json.dump({n: public(p) for n, p in progs.items()}, open(os.path.join(HERE, "hp_io.json"), "w"), indent=0)
    for n, p in progs.items():
        st = p.p.stats()
        print(f"{n}.aut: {st['blocks']} blocks, {st['public']} public, modules {', '.join(st['modules'])}")
