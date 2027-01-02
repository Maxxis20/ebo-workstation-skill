#!/usr/bin/env python3
"""make_plant.py - the plant controller (Ctl.aut) and the plant model (Model.aut), one of each per plant copy.

    Ctl.aut     heating curve, charge set value, buffer charging (start on B2, stop on B4, substitutes for lost
                sensors), lead / lag by wear score, hot water priority with time-out and buffer recovery, immersion
                heater, weekly thermal disinfection, peak release (a) bivalence (b) degree-minutes (c) lost unit,
                mixing valve PI (velocity form on plant time), brine pump, hot water alarms. Price mode, PV run and
                the peak-power guard come in from Energy.aut (stage 3; unbound they read 0 = normal mode).
    Model.aut   the plant without I/O: borehole field, Tank A (4 layers) with the peak boiler on top, Tank B
                (2 layers) with the immersion heater, circulation loss and recirculation, the building (one zone,
                radiators, internal gains), the hot water draw, sensor failures to inject.
    plant_io.json  public signals.

The task's equations (README, "Plant model") with explicit Euler steps of dt = TCYC x Warp; the
borehole state is kept in mK below 7 degC so that its tiny steps survive 32-bit arithmetic.
"""
import json, os
from hplib import P, HERE, public, num, load

HPS = load("heatpumps.json")["heatpumps"]
if len(HPS) != 2:
    raise SystemExit("Ctl.aut: lead / lag is written for two units (README 'How to add a heat pump')")
U1, U2 = HPS[0]["id"], HPS[1]["id"]


def count(c, pulse, name, module):
    """Number of pulses since the first download (kept over a restart)."""
    p = c.blk("DELR", "", [0], module=module, public=False, backup=True)
    c.p.wire(c.xr("s?A+1:A", {"A": p, "s": pulse}, name, module), p)


def ctl():
    c = P("HPP_CTL")
    I, S = "Inputs", "Set"
    c.use_warp(c.ri("Warp", I), I)
    hf, wday = c.ri("Hf", I, "h"), c.ri("Wday", I)
    tout, tsup = c.ri("T_Out", I, "degC"), c.ri("T_Sup", I, "degC")
    B = {n: c.ri(n, I, "degC") for n in ("B1", "B2", "B3", "B4", "D1", "D2")}
    OK = {n: c.bi("Ok_" + n, I) for n in ("B1", "B2", "B3", "B4", "D1", "D2")}
    okout = c.bi("Ok_Out", I)                                        # status of the outdoor sensor, 1 = good
    u = {}
    for h in (U1, U2):
        u[h] = {k: (c.bi if k in ("Avail", "Lost", "Comp", "CND", "BReq") else c.ri)(f"{h}_{k}", I)
                for k in ("Avail", "Lost", "Comp", "CND", "BReq", "RunT", "Score", "TCi")}
    mode, pvrun, pvrun2 = c.ri("Mode", I), c.bi("PV_Run", I), c.bi("PV_Run2", I)   # from Energy (stage 3)
    blk_lag, blk_peak, blk_imm = c.bi("Blk_Lag", I), c.bi("Blk_Peak", I), c.bi("Blk_Imm", I)
    shed = c.bi("Shed", I)

    # set values (README "Set values" gives the reasons)
    c0, slope, tb = c.pvr("Curve_C0", 25.5, S, "degC"), c.pvr("Curve_S", 0.75, S), c.pvr("Curve_Tb", 17, S, "degC")
    cmin, cmax = c.pvr("Curve_Min", 25, S, "degC"), c.pvr("Curve_Max", 55, S, "degC")
    csm, cadd, ccap = c.pvr("Cs_Margin", 3, S, "K"), c.pvr("Cheap_Add", 10, S, "K"), c.pvr("Cs_Cap", 55, S, "degC")
    tadd, hwtco = c.pvr("Tco_Add", 2, S, "K"), c.pvr("HW_Tco", 55, S, "degC")
    lagd = c.pvr("Lag_Delay", 1200, S, "s")
    hw_en, hw_on, hw_end, hw_max = c.pvb("HW_En", 1, S), c.pvr("HW_On", 50, S, "degC"), c.pvr("HW_End", 50, S, "degC"), \
        c.pvr("HW_Max", 2700, S, "s")
    buf_t = c.pvr("Buf_T", 1800, S, "s")
    hw_pre = c.pvr("HW_Pre_D2", 40, S, "degC")                       # addition: pre-heat when the lower half is cold
    im_on, im_off = c.pvr("Imm_On", 58, S, "degC"), c.pvr("Imm_Off", 61, S, "degC")
    dis_en, dis_day = c.pvb("Dis_En", 1, S), c.pvi("Dis_Day", 7, S)
    dis_s, dis_e = c.pvr("Dis_Start", 2, S, "h"), c.pvr("Dis_End", 5, S, "h")
    dis_t, dis_hold, dis_min = c.pvr("Dis_T", 65, S, "degC"), c.pvr("Dis_Hold", 3600, S, "s"), c.pvr("Dis_Min", 62, S, "degC")
    pk_en, tbiv = c.pvb("Peak_En", 1, S), c.pvr("T_Biv", -10, S, "degC")
    dm1, dms, pgap, pmax = c.pvr("DM_Start", -300, S, "Kmin"), c.pvr("DM_Step", 150, S, "Kmin"), \
        c.pvr("Peak_Gap", 600, S, "s"), c.pvr("Peak_Max", 3, S)
    stg_m = c.pvr("Stage_Min", 120, S, "s")
    lost_t = c.pvr("Lost_T", 300, S, "s")
    kp, ti, hlim = c.pvr("Mix_Kp", 2, S, "%"), c.pvr("Mix_Ti", 120, S, "s"), c.pvr("Heat_Lim", 17, S, "degC")

    # --- sensors --------------------------------------------------------------------------------------------------
    # The tank's OK flag comes a cycle after its value: the range is checked here as well, or one cycle of a bad value would
    # stay in the degree-minutes or in a latch. Written so that a value that is not a number fails; 0 (no source) fails where
    # 0 is no real value. Below this block no rule reads a raw sensor
    Sn = "Sens"
    rng = lambda x, ok: c.xb("s&A>=2&A<=110", {"A": x, "s": ok}, "", Sn, public=False)
    OK = {n: rng(B[n], OK[n]) for n in B}
    oktci = {h: c.xb("A>=2&A<=110", {"A": u[h]["TCi"]}, "", Sn, public=False) for h in (U1, U2)}
    oksup = c.xb("A>=2&A<=110", {"A": tsup}, "", Sn, public=False)
    okout = c.xb("s&A>=0-60&A<=60", {"A": tout, "s": okout}, "", Sn, public=False)
    tout = c.keep(tout, okout, "T_Out_Used", Sn, unit="degC")      # outdoor lost: the last good value
    # the first cycles after a start: inputs read 0, every sensor looks bad, and a latch set on a substitute would stay
    ready = c.on_delay(c.xb("A<=0|A>0", {"A": tout}, "", Sn, public=False), 30, "Ready", Sn)

    # --- curve and set values -------------------------------------------------------------------------------------
    Cv = "Curve"
    raw = c.xr("A+B*(C-D)", {"A": c0, "B": slope, "C": tb, "D": tout}, "", Cv, public=False)
    tc = c.xr("A<B?B:(A>C?C:A)", {"A": raw, "B": cmin, "C": cmax}, "T_Curve", Cv, "degC")
    cheap = c.xb("A=1|s", {"A": mode, "s": pvrun}, "Cheap", Cv)
    exp_ = c.xb("A=2", {"A": mode}, "Expensive", Cv)
    # coast (mode 3, room for an expected PV surplus): charging to the curve's need only, i.e. the normal T_cs, no
    # over-charge, and the lag only on a real deficit (see staging). Charging as lean as in expensive hours was tried:
    # the lag then started on its B1 < T_curve + 1 rule while the lead sat out its minimum off time (more grid, not less)
    coast = c.xb("A=3", {"A": mode}, "Coast", Cv)
    tcsn = c.xr("A+B", {"A": tc, "B": csm}, "Tcs_Normal", Cv, "degC")
    tcsc = c.xr("A+B<C?A+B:C", {"A": tcsn, "B": cadd, "C": ccap}, "Tcs_Cheap", Cv, "degC")
    tcs = c.xr("s?A:B", {"A": tcsc, "B": tcsn, "s": cheap}, "T_Cs", Cv, "degC")

    # --- lead / lag choice --------------------------------------------------------------------------------------
    G = "Stage"
    a1, a2, c1, c2 = u[U1]["Avail"], u[U2]["Avail"], u[U1]["Comp"], u[U2]["Comp"]
    pref_now = c.xi("A<=B?1:2", {"A": u[U1]["Score"], "B": u[U2]["Score"]}, "", G, public=False)
    pref = c.hold(pref_now, c.xb("!s&!t", {"s": c1, "t": c2}, "", G, public=False), "Lead_Pref", G, init=1)
    lead = c.xi("A=1?(s?1:2):(t?2:1)", {"A": pref, "s": a1, "t": a2}, "Lead", G)
    lrt = c.xr("A=1?B:C", {"A": lead, "B": u[U1]["RunT"], "C": u[U2]["RunT"]}, "Lead_RunT", G, "s")
    ltci = c.xr("A=1?B:C", {"A": lead, "B": u[U1]["TCi"], "C": u[U2]["TCi"]}, "", G, public=False)
    ltok = c.xb("A=1&s|A!=1&t", {"A": lead, "s": oktci[U1], "t": oktci[U2]}, "", G, public=False)

    hon = c.latch(c.xb("A<B-0.5", {"A": tout, "B": hlim}, "", "Mix", public=False),
                  c.xb("A>B+0.5", {"A": tout, "B": hlim}, "", "Mix", public=False), "Heat_On", "Mix", init=1)

    # --- buffer charging ----------------------------------------------------------------------------------------
    Ch = "Charge"
    # B1 lost. The mixing valve tells the top of the tank: supply = return + valve x (top - return). With the usual drop over
    # the radiators (Ret_K x (curve - 25), it follows from the load) that is supply + drop x (100 - valve) / valve. It holds
    # while the supply is on the curve; it is the only way to see that the boiler heats a layer no other sensor
    # lies in. Valve full open and supply short: the supply IS the top. Else, and without heating: B2 + 2 K (that or more in
    # seven of ten rows of tests 7 and 10), or the next good sensor + 3 K. None left: the curve
    y_p = c.blk("DELR", "", [0], module=Ch, public=False)
    drop = c.xr("A>27?B*(A-25):B*2", {"A": tc, "B": c.pvr("Ret_K", 0.45, S)}, "", Ch, public=False)
    dtop = c.xr("A*(100-B)/(B>5?B:5)", {"A": drop, "B": y_p}, "", Ch, public=False)
    b1l = c.xr("s?A+3:(t?B+3:C)", {"A": B["B3"], "B": B["B4"], "C": tc, "s": OK["B3"], "t": OK["B4"]}, "", Ch, public=False)
    b1n = c.xr("s?A+2:B", {"A": B["B2"], "B": b1l, "s": OK["B2"]}, "", Ch, public=False)
    b1s = c.xb("s&t&(A>=B-1|C>=95)", {"A": tsup, "B": tc, "C": y_p, "s": oksup, "t": hon}, "", Ch, public=False)
    b1t = c.xr("A+B<95?A+B:95", {"A": tsup, "B": dtop}, "", Ch, public=False)
    b1v = c.xr("s?A:(t?B:C)", {"A": B["B1"], "B": b1t, "C": b1n, "s": OK["B1"], "t": b1s}, "B1_Sub", Ch, "degC")
    b2v = c.xr("s?A:B-3", {"A": B["B2"], "B": b1v, "s": OK["B2"]}, "B2_Sub", Ch, "degC")
    b3v = c.xr("s?A:(t?B:C-3)", {"A": B["B3"], "B": B["B4"], "C": b2v, "s": OK["B3"], "t": OK["B4"]}, "", Ch, public=False)
    b4v = c.xr("t?B:A", {"A": b3v, "B": B["B4"], "t": OK["B4"]}, "B4_Sub", Ch, "degC")
    # stop: B4, else B3, and without B4 and one of B2, B3 the condenser in of the lead
    stopv = c.xr("q?B:(p&r|!s?A:C)", {"A": b3v, "B": B["B4"], "C": ltci, "p": OK["B2"], "q": OK["B4"], "r": OK["B3"],
                                      "s": ltok}, "Stop_Sig", Ch, "degC")
    st = c.xb("u?A<B+1:(s?C<D-5:E<D-2)", {"A": b1v, "B": tc, "C": b4v, "D": tcs, "E": b2v, "s": cheap, "u": exp_},
              "Start_Cond", Ch)
    stop = c.xb("A>=B-3|(u&C>=D+3)", {"A": stopv, "B": tcs, "C": b1v, "D": tc, "u": exp_}, "Stop_Cond", Ch)
    # expensive hours: keep B1 just above the curve (start below T_curve + 1, stop at T_curve + 3)
    charge = c.latch(c.xb("s&!t&u", {"s": st, "t": stop, "u": ready}, "", Ch, public=False), stop, "Charge", Ch)
    c.xb("A>=B-3", {"A": b4v, "B": tcsc}, "Cap_Reached", Ch)

    # --- thermal disinfection (weekly window, plant clock) --------------------------------------------------------
    Ds = "Dis"
    # D1 lost: D2 + 10 K (that or more in nine of ten rows of tests 7 and 10), so "D1 < 50" becomes the other start limit,
    # D2 < 40. Both lost: 60, so that no priority starts blind (the immersion heater has its own thermostat then).
    # D2 lost: D1 - 5; the disinfection does not count its hold time on a substitute
    d1v = c.xr("s?A:(t?B+10:60)", {"A": B["D1"], "B": B["D2"], "s": OK["D1"], "t": OK["D2"]}, "D1_Sub", Ds, "degC")
    d2v = c.xr("s?A:B-5", {"A": B["D2"], "B": d1v, "s": OK["D2"]}, "D2_Sub", Ds, "degC")
    win = c.xb("s&A=C&B>=D&B<E", {"A": wday, "B": hf, "C": dis_day, "D": dis_s, "E": dis_e, "s": dis_en}, "Window", Ds)
    wst, wend = c.edge(win, Ds), c.edge(win, Ds, falling=True)
    done_p = c.blk("DELB", "", [0], module=Ds, public=False)
    dis = c.xb("s&!t", {"s": win, "t": done_p}, "Active", Ds)
    hold_t = c.timer(c.xb("s&t&A>=B", {"A": B["D2"], "B": dis_min, "s": dis, "t": OK["D2"]}, "", Ds, public=False), "Hold_T", Ds)
    done = c.xb("!s&(t|A>=B)", {"A": hold_t, "B": dis_hold, "s": wst, "t": done_p}, "Done", Ds)
    c.p.wire(done, done_p)
    dis_fail = c.latch(c.xb("s&!t", {"s": wend, "t": done_p}, "", Ds, public=False), done, "Failed", Ds)
    dth = c.latch(c.xb("A<B", {"A": d1v, "B": dis_t}, "", Ds, public=False),
                  c.xb("A>=B+1", {"A": d1v, "B": dis_t}, "", Ds, public=False), "", Ds, public=False)
    dis_heat = c.xb("s&t", {"s": dis, "t": dth}, "Heat", Ds)
    imm_kw = c.pvr("Imm_kW", 15, S, "kW")
    imm_fb = c.blk("DELB", "", [0], module=Ds, public=False)            # immersion command of the cycle before
    c.acc(imm_kw, c.xb("s&t", {"s": dis, "t": imm_fb}, "", Ds, public=False), wst, "E_Dis", Ds, 1 / 3600, "kWh")

    # --- hot water priority ---------------------------------------------------------------------------------------
    H = "HW"
    prio_p = c.blk("DELB", "", [0], module=H, public=False)
    fall = c.edge(prio_p, H, falling=True)
    need = c.hold(c.xr("A<B+2?1:0", {"A": b1v, "B": tc}, "", H, public=False), fall, "", H, public=False)
    bsince = c.since(fall, "Buf_Since", H)
    buf = c.xb("C>0.5&A<B", {"A": bsince, "B": buf_t, "C": need}, "Buf_Force", H)
    anyav = c.xb("s|t", {"s": a1, "t": a2}, "", H, public=False)
    # D2 pre-heat: only with a buffer reserve, not when expensive, and not while space heating asks for a peak stage:
    # then the units have nothing to spare and a warm top layer is no reserve (it took both for 22 min at -16 degC)
    pkr_p = c.blk("DELB", "", [0], module=H, public=False)
    cold = c.xb("A<B|(C<D&E>=F+2&!u&!v)", {"A": d1v, "B": hw_on, "C": d2v, "D": hw_pre, "E": b1v, "F": tc,
                                            "u": exp_, "v": pkr_p}, "Cold", H)
    hw_start = c.xb("s&!t&!u&w&v", {"s": hw_en, "t": dis, "u": buf, "v": cold, "w": anyav}, "Start", H)
    pt_p = c.blk("DELR", "", [0], module=H, public=False)
    anycnd = c.xb("s|t", {"s": u[U1]["CND"], "t": u[U2]["CND"]}, "", H, public=False)
    hw_endc = c.xb("A>=B+(s?3:0)|C>=D|t", {"A": d2v, "B": hw_end, "C": pt_p, "D": hw_max, "s": cheap, "t": anycnd},
                   "End", H)
    prio = c.xb("!t&(s|p)", {"p": prio_p, "s": hw_start, "t": hw_endc}, "Prio", H)       # reset wins
    c.p.wire(prio, prio_p)
    pt = c.timer(prio, "Prio_T", H)
    c.p.wire(pt, pt_p)
    imm_p = c.blk("DELB", "", [0], module=H, public=False)
    ith = c.latch(c.xb("A<B", {"A": d1v, "B": im_on}, "", H, public=False),
                  c.xb("A>=B", {"A": d1v, "B": im_off}, "", H, public=False), "Imm_Th", H)
    want = c.xb("s&!t&(!u|v)", {"s": hw_en, "t": prio, "u": OK["D1"], "v": ith}, "", H, public=False)
    # addition: the hour guard leaves room for the immersion or one peak stage, not for both. They share the clock hour:
    # the tap first, Tap_Min + Tap_K min per K that D1 is below Tap_Ref, then space heating (once the forecast has room
    # for a stage, a stage can run to the end of the hour; the other order cannot). The tap gets its turn at any time
    # when B1 is Share_Hi above the curve or D1 is near 50, where hot water priority would take both heat pumps
    pkw_p = c.blk("DELB", "", [0], module=H, public=False)
    tap_m, tap_r, tap_k = c.pvr("Tap_Min", 5, S, "min"), c.pvr("Tap_Ref", 57, S, "degC"), c.pvr("Tap_K", 3.5, S, "min/K")
    sh_hi = c.pvr("Share_Hi", 1.7, S, "K")
    spc = c.latch(c.xb("A<B", {"A": b1v, "B": tc}, "", H, public=False),
                  c.xb("A>=B+C", {"A": b1v, "B": tc, "C": sh_hi}, "", H, public=False), "Space_Short", H, init=1)
    tap_f = c.pvr("Tap_Floor", 50.6, S, "degC")
    tap_b = c.pvr("Tap_Band", 1.2, S, "K")
    tapl = c.latch(c.xb("A<B", {"A": d1v, "B": tap_f}, "", H, public=False),
                   c.xb("A>=B+C", {"A": d1v, "B": tap_f, "C": tap_b}, "", H, public=False), "Tap_Short", H)
    sturn = c.xb("s&!t&(A-INT(A))*60>=B+(C>D?(C-D)*E:0)", {"A": hf, "B": tap_m, "C": tap_r, "D": d1v, "E": tap_k,
                                                            "s": spc, "t": tapl}, "Space_Turn", H)
    # contactors: the immersion yields only when a stage may start (Peak_Gap over): before that nobody would use the hour, D1
    # fell and the turn flipped back. The meter shows a new load two or three cycles late: started into the same room as a
    # stage, one of the two was thrown out by the guard. So it starts only Load_T after a change of the stages, and in the
    # turn of space heating only Load_T after it yielded (the stage that starts then is seen here a cycle later). For the
    # same reason a shed must last Shed_T: at a full hour the stage steps down in the same moment, and the immersion went
    # off for 30 s
    sch_p = c.blk("DELR", "", [9999999], module=H, public=False)
    load_t, shed_t = c.pvr("Load_T", 60, S, "s"), c.pvr("Shed_T", 30, S, "s")
    yld = c.xb("s&t&A>=B", {"A": sch_p, "B": pgap, "s": pkw_p, "t": sturn}, "Imm_Yield", H)
    imm_go = c.xb("p|(!u&A>=B&!(t&C<B))", {"A": sch_p, "B": load_t, "C": c.since(yld, "", H), "p": imm_p, "t": sturn,
                                            "u": blk_imm}, "", H, public=False)
    shedi = c.on_delay(shed, shed_t, "Imm_Shed", H)
    imm = c.xb("(s&t&!w&!y)|v", {"s": want, "t": imm_go, "v": dis_heat, "w": shedi, "y": yld}, "Imm", H)
    c.p.wire(imm, imm_p); c.p.wire(imm, imm_fb)
    count(c, c.xb("s&!t", {"s": imm, "t": imm_p}, "", H, public=False), "Imm_N", H)

    # --- staging ------------------------------------------------------------------------------------------------
    # the lag rule on the cheap-hour set value only in a cheap price hour: on a PV run alone the raised set value would
    # call the lag from the grid and end the run on import
    tcsl = c.xr("A=1?B:C", {"A": mode, "B": tcs, "C": tcsn}, "", G, public=False)
    lag_c = c.xb("(A<B-4&C>=D)|E<F+1", {"A": b2v, "B": tcsl, "C": lrt, "D": lagd, "E": b1v, "F": tc}, "Lag_Cond", G)
    # coast (room for the sun): the lag only on a real deficit, B1 below the curve itself
    # and on a PV run (the run brings its own unit; the B1 rule would add one from the grid)
    lag_set = c.xb("s&!t&!u&!v&!((w|x)&A>=B)", {"s": lag_c, "t": prio, "u": exp_, "v": blk_lag, "w": coast, "x": pvrun,
                                                "A": b1v, "B": tc}, "", G, public=False)
    # a running lag serves the HW too. B3 and B4 lost: the stop signal (the condenser in of the lead), or it would never end
    lrs = c.xr("s|t?A:B", {"A": b3v, "B": stopv, "s": OK["B3"], "t": OK["B4"]}, "", G, public=False)
    lag_rst = c.xb("u|!v|A>=B-3", {"A": lrs, "B": tcsl, "u": exp_, "v": ready}, "", G, public=False)
    lag_p = c.blk("DELB", "", [0], module=G, public=False)
    lag = c.xb("!t&(s|p)", {"p": lag_p, "s": lag_set, "t": lag_rst}, "Lag", G)           # reset wins
    c.p.wire(lag, lag_p)
    # why the lag was called: the two temperatures against their limits and the lead's run time, kept from the cycle of the call
    # (the condition itself is gone again within a minute, no trend and no trace would show it)
    lcall = c.xb("s&!t", {"s": lag, "t": lag_p}, "", G, public=False)
    count(c, lcall, "Lag_N", G)
    c.hold(c.xr("A-B", {"A": b2v, "B": tcsl}, "", G, public=False), lcall, "Lag_B2", G, unit="K")
    c.hold(c.xr("A-B", {"A": b1v, "B": tc}, "", G, public=False), lcall, "Lag_B1", G, unit="K")
    c.hold(lrt, lcall, "Lag_RunT", G, unit="s")
    dlead = c.xb("s|t|u|v", {"s": charge, "t": prio, "u": buf, "v": pvrun}, "Dem_Lead", G)
    # PV run: the lead with the cheap-hour set value; the lag only by the rule applied once more (PV_Run2: export still
    # > 8 kW for 5 min with a unit on the surplus). Giving the run to the lag whenever the lead ran was tried: two units
    # at the cheap set value draw about 21 kW against about 16 kW of surplus, every run ended on import
    dlag = c.xb("s|(t&u)", {"s": lag, "t": pvrun, "u": pvrun2}, "Dem_Lag", G)
    d1 = c.xb("A=1?s:t", {"A": lead, "s": dlead, "t": dlag}, "Dem_" + U1, G)
    d2 = c.xb("A=2?s:t", {"A": lead, "s": dlead, "t": dlag}, "Dem_" + U2, G)

    # --- peak release -------------------------------------------------------------------------------------------
    Pk = "Peak"
    dmp = c.blk("DELR", "", [0], module=Pk, public=False)
    dms = c.xr("A>0?A:150", {"A": dms}, "", Pk, public=False)     # a step of 0 or less, or not a number, acts as the default (X/0 = X: 0 gave one stage)
    # held at 0 when positive (the task) and at the value that asks for the last stage: below it the integral only wound up
    # (live: -1838 K min after a day at -20 degC) and kept asking for all stages long after the deficit was gone
    dmi = c.xr("A+(B-C)*D/60", {"A": dmp, "B": b1v, "C": tc, "D": c.dt}, "", Pk, public=False)
    dm = c.xr("A>0?0:(A<B-C*(D-1)-1?B-C*(D-1)-1:A)", {"A": dmi, "B": dm1, "C": dms, "D": pmax}, "DM", Pk, "Kmin")
    c.p.wire(dm, dmp)
    allrun = c.xb("(s|v)&(!s|u)&(!v|w)", {"s": a1, "u": c1, "v": a2, "w": c2}, "All_Run", Pk)
    na = c.xb("s&t&A<B", {"A": tout, "B": tbiv, "s": c1, "t": c2}, "Req_A", Pk)
    nb = c.xr("!s&t&A<B?1+INT((B-A)/C):0", {"A": dm, "B": dm1, "C": dms, "s": exp_, "t": allrun}, "Req_B", Pk)
    l1 = c.on_delay(u[U1]["Lost"], lost_t, "Lost1", Pk)
    l2 = c.on_delay(u[U2]["Lost"], lost_t, "Lost2", Pk)
    nreq = c.xr("(s?(A>1?A:1):A)+(p?2:0)+(q?2:0)", {"A": nb, "p": l1, "q": l2, "s": na}, "Req_N", Pk)
    c.p.wire(c.xb("A>0", {"A": nreq}, "", Pk, public=False), pkr_p)
    # (c) two stages (40 kW, the lost unit's size) per lost unit, at once after the 5 min: a floor, not one step per gap
    tko_n = c.xr("(p?2:0)+(q?2:0)", {"p": l1, "q": l2}, "Tko_N", Pk)
    c.xb("p|q", {"p": l1, "q": l2}, "Takeover", Pk)
    offc = c.on_delay(c.xb("A>B+2", {"A": b1v, "B": tc}, "", Pk, public=False), 600, "Off_Cond", Pk)
    npv = c.blk("DELR", "", [0], module=Pk, public=False)
    since = c.since(c.changed(npv, Pk), "Since_Chg", Pk)
    c.p.wire(since, sch_p)
    # the immersion's turn: it asks for heat or runs, space heating is not the shorter one, and the hour is tight: the
    # guard held a stage or the immersion back within the last hour (never with the guard off, and never against a lost
    # unit's stages). A running stage steps down, a new one waits
    tight = c.xb("A<3600", {"A": c.since(c.xb("s|t", {"s": blk_peak, "t": blk_imm}, "", Pk, public=False), "", Pk)},
                 "Hour_Tight", Pk)
    give = c.xb("s&!t&!u&x&(v|w)", {"s": want, "t": sturn, "u": c.xb("p|q", {"p": l1, "q": l2}, "", Pk, public=False),
                                  "v": blk_imm, "w": imm, "x": tight}, "Give_Way", Pk)
    down = c.xb("(s&A>=B)|(t&A>=120)|(u&A>=C)", {"A": since, "B": pgap, "C": stg_m, "s": offc, "t": shed, "u": give},
                "", Pk, public=False)
    nst = c.xr("!s?0:(A<B&C>=D&!t&!u&A<E?A+1:(A>0&t?A-1:A))",
               {"A": npv, "B": nreq, "C": since, "D": pgap, "E": pmax, "s": pk_en, "t": down,
                "u": c.xb("s|t", {"s": blk_peak, "t": give}, "", Pk, public=False)}, "", Pk,
               public=False)
    n = c.xr("!s?0:(A<F?(F<E?F:E):A)", {"A": nst, "E": pmax, "F": tko_n, "s": pk_en}, "Stages", Pk)
    count(c, c.xb("A>B", {"A": n, "B": npv}, "", Pk, public=False), "Stage_N", Pk)
    c.p.wire(n, npv)
    cut = c.latch(c.xb("A>=B", {"A": b1v, "B": tcs}, "", Pk, public=False),
                  c.xb("A<B-1", {"A": b1v, "B": tcs}, "", Pk, public=False), "Cut", Pk)
    c.xr("s?0:A", {"A": n, "s": cut}, "Peak_N", Pk)
    c.p.wire(c.xb("A>B&s&!t", {"A": nreq, "B": n, "s": pk_en, "t": cut}, "Want_More", Pk), pkw_p)
    weak = c.on_delay(c.xb("A>0&B>C", {"A": n, "B": tout, "C": tbiv}, "", Pk, public=False), 14400, "Weak", Pk)

    # --- mixing valve -------------------------------------------------------------------------------------------
    Mx = "Mix"
    zero, hund = c.k(0, Mx), c.k(100, Mx)
    # supply sensor lost: the position at which the same relation gives the curve is 100 x drop / (top - curve + drop). The PI gets the
    # curve + 0.1 K per % the valve stands off it. (The supply worked back directly has a loop gain far over 1 at a small
    # position: the valve then hunts at every cycle.) Top not above the curve: the top itself, the valve opens
    sest = c.xr("A<=C?A:C+0.1*(D-100*B/(A-C+B))", {"A": b1v, "B": drop, "C": tc, "D": y_p}, "", Mx, public=False)
    tsup = c.xr("s?A:B", {"A": tsup, "B": sest, "s": oksup}, "T_Sup_Used", Mx, "degC")
    y = c.pi(tc, tsup, kp, ti, zero, hund, hon, zero, "Mix_Y", Mx)
    c.p.wire(y, y_p)
    c.on_delay(c.xb("A>=99.5&B<C-1", {"A": y, "B": tsup, "C": tc}, "", Mx, public=False), 600, "Sup_Low", Mx)
    c.on_delay(c.xb("A<B-5", {"A": tsup, "B": tc}, "", Mx, public=False), 1800, "Sup_Cold", Mx)

    # --- outputs ------------------------------------------------------------------------------------------------
    O = "Out"
    c.xr("s?A:(B+C<D?B+C:D)", {"A": hwtco, "B": tcs, "C": tadd, "D": ccap, "s": prio}, "Tco_Req", O, "degC")
    c.xb("s", {"s": prio}, "Div", O)
    c.xb("s|t", {"s": u[U1]["BReq"], "t": u[U2]["BReq"]}, "Brine_Pump", O)
    c.xb("s", {"s": dis}, "Recirc", O)

    Al = "Alarms"
    c.p.alarm("HW_Warn", c.on_delay(c.xb("A<55", {"A": d1v}, "", Al, public=False), 3600, "HW_Low55", Al),
              "Hot water top below 55 degC for 60 min", priority=3, module=Al)
    c.p.alarm("HW_Alarm", c.on_delay(c.xb("A<50", {"A": d1v}, "", Al, public=False), 1800, "HW_Low50", Al),
              "Hot water top below 50 degC for 30 min", priority=2, module=Al)
    c.p.alarm("Dis_Failed", dis_fail, "Thermal disinfection not completed in its window", priority=2, module=Al)
    c.p.alarm("Sensor_Out", c.on_delay(c.xb("!s", {"s": okout}, "", Al, public=False), 30, "Out_Bad", Al),
              "Outdoor sensor fault: last good value in use", priority=2, module=Al)
    c.p.alarm("Sensor_Sup", c.on_delay(c.xb("!s", {"s": oksup}, "", Al, public=False), 30, "Sup_Bad", Al),
              "Supply sensor fault: mixing valve held", priority=2, module=Al)
    c.p.alarm("Peak_Weak", weak, "Peak heat on over 4 h above the bivalence point: a unit may be weak", priority=3,
              module=Al)
    return c


def model():
    m = P("HPP_MODEL")
    I, S = "Inputs", "Set"
    m.use_warp(m.ri("Warp", I), I)
    hf, tout, draw = m.ri("Hf", I, "h"), m.ri("T_Out", I, "degC"), m.ri("Draw", I, "l/s")
    div, rec = m.bi("Div", I), m.bi("Recirc", I)
    mixy, pkn, imm = m.ri("Mix_Y", I, "%"), m.ri("Peak_N", I), m.bi("Imm", I)
    U = {h: {k: m.ri(f"{h}_{k}", I) for k in ("M", "T_Co", "Q_Evap")} for h in (U1, U2)}
    init = m.pvb("Init", 0, S)                                     # command: any change loads the Init_ values
    ia_t, ia_b = m.pvr("Init_A_Top", 45, S, "degC"), m.pvr("Init_A_Bot", 38, S, "degC")
    ib, itin, itbh = m.pvr("Init_B", 58, S, "degC"), m.pvr("Init_Tin", 21, S, "degC"), m.pvr("Init_Tbh", 5, S, "degC")
    bh_on, bh_v = m.pvb("Tbh_On", 0, S), m.pvr("Tbh_Val", -2, S, "degC")
    fail = {n: m.pvb(n + "_Fail", 0, S) for n in ("B1", "B2", "B3", "B4", "D1", "D2")}
    ip = m.changed(init, S, binary=True)

    # --- charge flows ---------------------------------------------------------------------------------------------
    F = "Flow"
    mc = m.xr("A+B", {"A": U[U1]["M"], "B": U[U2]["M"]}, "M_C", F, "kg/s")
    tco = m.xr("E>0.05?(A*B+C*D)/E:30", {"A": U[U1]["M"], "B": U[U1]["T_Co"], "C": U[U2]["M"], "D": U[U2]["T_Co"],
                                          "E": mc}, "T_Co_Mix", F, "degC")
    mca = m.xr("s?0:A", {"A": mc, "s": div}, "M_A", F, "kg/s")
    mcb = m.xr("s?A:0", {"A": mc, "s": div}, "M_B", F, "kg/s")
    md = m.xr("A/100*1.75", {"A": mixy}, "M_D", F, "kg/s")

    # --- Tank A: 4 layers, peak boiler on top ------------------------------------------------------------------
    A = "TankA"
    ta_p = [m.blk("DELR", "", [45 - 2 * i], module=A, public=False) for i in range(4)]
    tret_p = m.blk("DELR", "", [35], module="Bldg", public=False)
    dn = m.xr("A-B>0?A-B:0", {"A": mca, "B": md}, "", A, public=False)
    up = m.xr("B-A>0?B-A:0", {"A": mca, "B": md}, "", A, public=False)
    qpk = m.xr("A*20", {"A": pkn}, "Q_Peak", A, "kW")
    k = 1000 * 4.19
    q = [m.xr("A*4.19*(B-C)+D*4.19*(E-C)-0.01*(C-20)+F", {"A": mca, "B": tco, "C": ta_p[0], "D": up, "E": ta_p[1],
                                                         "F": qpk}, "", A, public=False)]
    for i in (1, 2):
        q.append(m.xr("A*4.19*(B-C)+D*4.19*(E-C)-0.01*(C-20)", {"A": dn, "B": ta_p[i - 1], "C": ta_p[i], "D": up,
                                                                "E": ta_p[i + 1]}, "", A, public=False))
    q.append(m.xr("A*4.19*(B-C)+D*4.19*(E-C)-0.01*(C-20)", {"A": md, "B": tret_p, "C": ta_p[3], "D": dn,
                                                            "E": ta_p[2]}, "", A, public=False))
    new = [m.xr(f"A+B*C/{num(k)}", {"A": ta_p[i], "B": q[i], "C": m.dt}, "", A, public=False) for i in range(4)]
    new = buoy(m, new, A)
    ta = []
    for i in range(4):
        ini = m.xr(f"A+(B-A)*{i}/3", {"A": ia_t, "B": ia_b}, "", A, public=False)
        v = m.xr("s?A:B", {"A": ini, "B": new[i], "s": ip}, f"T{i + 1}", A, "degC")
        m.p.wire(v, ta_p[i]); ta.append(v)

    # --- Tank B: 2 layers, immersion heater, circulation loss, recirculation -------------------------------------
    Bt = "TankB"
    tb_p = [m.blk("DELR", "", [58 - 3 * i], module=Bt, public=False) for i in range(2)]
    own = m.latch(m.xb("A<65", {"A": tb_p[0]}, "", Bt, public=False), m.xb("A>=70", {"A": tb_p[0]}, "", Bt, public=False),
                  "Own_Th", Bt, init=1)
    pim = m.xr("s&t?15:0", {"s": imm, "t": own}, "P_Imm", Bt, "kW")
    mx = m.xr("s?1:0", {"s": rec}, "", Bt, public=False)
    dnb = m.xr("A-B>0?A-B:0", {"A": mcb, "B": draw}, "", Bt, public=False)
    upb = m.xr("B-A>0?B-A:0", {"A": mcb, "B": draw}, "", Bt, public=False)
    u1 = m.xr("A+B", {"A": upb, "B": mx}, "", Bt, public=False)
    u2 = m.xr("A+B", {"A": dnb, "B": mx}, "", Bt, public=False)
    qb1 = m.xr("A*4.19*(B-C)+D*4.19*(E-C)-0.01*(C-20)-3+F", {"A": mcb, "B": tco, "C": tb_p[0], "D": u1, "E": tb_p[1],
                                                            "F": pim}, "", Bt, public=False)
    qb2 = m.xr("A*4.19*(8-C)+D*4.19*(E-C)-0.01*(C-20)", {"A": draw, "C": tb_p[1], "D": u2, "E": tb_p[0]}, "", Bt,
               public=False)
    kb = 750 * 4.19
    nb = [m.xr(f"A+B*C/{num(kb)}", {"A": tb_p[i], "B": qq, "C": m.dt}, "", Bt, public=False) for i, qq in enumerate((qb1, qb2))]
    nb = buoy(m, nb, Bt)
    tbv = []
    for i in range(2):
        v = m.xr("s?A:B", {"A": ib, "B": nb[i], "s": ip}, f"T{i + 1}", Bt, "degC")
        m.p.wire(v, tb_p[i]); tbv.append(v)

    # --- borehole field (state in mK below 7 degC) and brine in ---------------------------------------------------
    Bh = "Bore"
    xp = m.blk("DELR", "", [-2000], module=Bh, public=False)
    qext = m.xr("A+B", {"A": U[U1]["Q_Evap"], "B": U[U2]["Q_Evap"]}, "Q_Ext", Bh, "kW")
    xn = m.xr("A+(0-20*A/1000-B)*C/35000", {"A": xp, "B": qext, "C": m.dt}, "", Bh, public=False)   # C_g 3.5e7 kJ/K
    x = m.xr("s?(A-7)*1000:B", {"A": itbh, "B": xn, "s": ip}, "", Bh, public=False)
    m.p.wire(x, xp)
    tbh = m.xr("s?B:7+A/1000", {"A": x, "B": bh_v, "s": bh_on}, "T_Bh", Bh, "degC")
    m.xr("A-B/15", {"A": tbh, "B": qext}, "T_Bi", Bh, "degC")

    # --- building -------------------------------------------------------------------------------------------------
    Bg = "Bldg"
    tin_p = m.blk("DELR", "", [21], module=Bg, public=False)
    tsup = m.xr("A/100*B+(1-A/100)*C", {"A": mixy, "B": ta_p[0], "C": tret_p}, "T_Sup", Bg, "degC")
    dT = m.xr("(A+B)/2-C", {"A": tsup, "B": tret_p, "C": tin_p}, "", Bg, public=False)
    qrad = m.xr("A>0.01?110*EXP(1.3*LN(A/27.5)):0", {"A": dT}, "Q_Rad", Bg, "kW")
    tret = m.xr("A-B/7.3325", {"A": tsup, "B": qrad}, "T_Ret", Bg, "degC")             # 1.75 kg/s x 4.19
    m.p.wire(tret, tret_p)
    qint = m.xr("A>=23|A<6?5.25:(A>=17&A<22?9:7.5)", {"A": hf}, "Q_Int", Bg, "kW")
    tn = m.xr("A+(B-2.5*(A-C)+D)*E/450000", {"A": tin_p, "B": qrad, "C": tout, "D": qint, "E": m.dt}, "", Bg,
              public=False)
    tin = m.xr("s?A:B", {"A": itin, "B": tn, "s": ip}, "T_In", Bg, "degC")
    m.p.wire(tin, tin_p)

    # --- sensors (a failed one reads 150 degC with a bad status) and the units' condenser in -------------------------
    Sn = "Sensors"
    for n, v in zip(("B1", "B2", "B3", "B4", "D1", "D2"), ta + tbv):
        m.xr("s?150:A", {"A": v, "s": fail[n]}, n, Sn, "degC")
        m.xb("s", {"s": fail[n]}, "St_" + n, Sn)
    m.xr("s?A:B", {"A": tbv[1], "B": ta[3], "s": div}, "T_Ci", Sn, "degC")
    return m


def buoy(m, t, mod):
    """A lower layer warmer than the one above mixes with it to their mean (one top-down pass per cycle)."""
    t = list(t)
    for i in range(len(t) - 1):
        a, b = t[i], t[i + 1]
        t[i] = m.xr("B>A?(A+B)/2:A", {"A": a, "B": b}, "", mod, public=False)
        t[i + 1] = m.xr("B>A?(A+B)/2:B", {"A": a, "B": b}, "", mod, public=False)
    return t


def build(out=HERE):
    progs = {"Ctl": ctl(), "Model": model()}
    for n, p in progs.items():
        p.save(os.path.join(out, n + ".aut"))
    return progs


if __name__ == "__main__":
    progs = build()
    json.dump({n: public(p) for n, p in progs.items()}, open(os.path.join(HERE, "plant_io.json"), "w"), indent=0)
    for n, p in progs.items():
        st = p.p.stats()
        print(f"{n}.aut: {st['blocks']} blocks, {st['public']} public, modules {', '.join(st['modules'])}")
