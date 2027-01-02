#!/usr/bin/env python3
"""make_substation.py [--stage S1] [--only A11,...] - the site clock, the district heating substation and its plant model.

    Site.aut     simulated clock with a time warp (Warp x, set by test or operator; or follows the server clock),
                 outdoor conditions as test values (temperature, daily swing, RH, sunny 0..1), outdoor absolute
                 humidity. Every other program reads time and warp from here.
    Sub.aut      control: radiator circuit TV1 (heating curve + shift from the building program, supply PI, high
                 limit latched, summer shut-off on the 24 h mean, Monday exercise, primary return supervision),
                 DHW (58 degC, circulation, legionella alarms, thermal disinfection with log), water main (flow,
                 day / month litres, building night minimum, burst at building level with an optional main valve).
    SubSim.aut   plant model: primary valve with dead time and lag, secondary return, DHW exchanger, six riser
                 returns, main and DHW make-up meters from the 30 apartments' flows.
    sub_io.json  public signals of the three programs.

Control description and equations: README.md.
"""
import json, os
from aptlib import P, HERE, public, num

import sys
from make_binds import apartments
CFG = json.load(open(os.path.join(HERE, "apartments.json")))
ONLY = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else None
STAGE = sys.argv[sys.argv.index("--stage") + 1] if "--stage" in sys.argv else None
APTS = [a["id"] for a in apartments(ONLY, STAGE)]      # the model sums over the apartments that are built
RISERS = list(CFG["risers"])                        # A-N, A-S, B-N, B-S, C-N, C-S
RN = [r.replace("-", "") for r in RISERS]           # names inside programs: AN, AS ...
CURVE = [(-26, 64), (-20, 59), (-10, 50), (0, 41), (10, 30), (20, 20)]


def site():
    s = P("Site")
    C, E = "Clock", "Env"
    Warp = s.pvr("Warp", 1, "", C)
    dt = s.warp(Warp, C)
    ready = s.ready(C)
    # --- set the clock: by the operator / a test (Set_Now 0 -> 1), or from the server clock (Real_Clock) ------------
    set_now = s.pvb("Set_Now", 0, C)
    set_h, set_wd = s.pvr("Set_Hour", 12, "", C), s.pvr("Set_WDay", 1, "", C)
    set_md, set_mo = s.pvr("Set_MDay", 1, "", C), s.pvr("Set_Month", 1, "", C)
    real = s.pvb("Real_Clock", 0, C)
    wd_ofs = s.pvr("WDay_Ofs", 0, "", C)          # WDAY block numbering not checked on 7.1: Monday must give 1
    hh, mi, se = (s.blk(t, "", [], module=C, public=False) for t in ("HOUR", "MINUTE", "SECOND"))
    wdr, dar, mor = (s.blk(t, "", [], module=C, public=False) for t in ("WDAY", "DATE", "MONTH"))
    # The clock blocks give the server's UTC time (seen: HOUR 05:53 while Windows showed 07:53 local). Local
    # time = UTC + Tz_Ofs h (0..14; 2 = Finland) + 1 h of EU summer time (DST_Auto): from the last Sunday of March
    # 01:00 UTC to the last Sunday of October 01:00 UTC. No YEAR block exists: the year is a counter (Set_Year at
    # Set_Now, +1 at New Year), needed for 29 February when the local day is ahead of the UTC day.
    tz, dst_en = s.pvr("Tz_Ofs", 2, "h", C), s.pvb("DST_Auto", 1, C)
    set_y = s.pvr("Set_Year", 2026, "", C)
    umin = s.xr("A*60+B+C/60", {"A": hh, "B": mi, "C": se}, "UTC_Min", C)
    uwd = s.xr("(A+B+6)%7+1", {"A": wdr, "B": wd_ofs}, "UTC_WDay", C)
    past = s.xb("(D-A%7>=25)&((A%7>0)|(T>=60))", {"A": uwd, "D": dar, "T": umin}, "Past_Last_Sun", C)
    dst = s.xb("s&(((M>3)&(M<10))|((M=3)&x)|((M=10)&!x))", {"s": dst_en, "M": mor, "x": past}, "DST", C)
    lraw = s.xr("A+(B+x)*60", {"A": umin, "B": tz, "x": dst}, "", C, public=False)
    nd = s.xb("A>=1440", {"A": lraw}, "Local_Ahead", C)
    rmin = s.xr("n?A-1440:A", {"n": nd, "A": lraw}, "Real_Min", C)
    yprev = s.blk("DELR", "", [2026], module=C, public=False, backup=True)
    leap = s.xb("Y%4=0", {"Y": yprev}, "Leap", C)
    dimu = s.xr("M=2?(y?29:28):((M=4)|(M=6)|(M=9)|(M=11)?30:31)", {"M": mor, "y": leap}, "", C, public=False)
    lwd = s.xr("n?(A>=7?1:A+1):A", {"n": nd, "A": uwd}, "", C, public=False)
    lmd = s.xr("n?(A>=B?1:A+1):A", {"n": nd, "A": dar, "B": dimu}, "", C, public=False)
    lmo = s.xr("n&(A>=B)?(D>=12?1:D+1):D", {"n": nd, "A": dar, "B": dimu, "D": mor}, "", C, public=False)
    mprev = s.blk("DELR", "", [720], module=C, public=False, backup=True)
    op = s.edge(set_now, C)
    s.xb("s", {"s": op}, "Clock_Set", C)
    # Real_Clock = 1: minute, weekday, date and month are the server's own every cycle (local time with daylight
    # saving time, leap years, no drift). Real_Clock = 0: the simulated clock, set by the operator
    # or a test (Set_Now 0 -> 1) and advanced by the warped cycle time.
    msim = s.xr("B+C/60>=1440?B+C/60-1440:B+C/60", {"B": mprev, "C": dt}, "", C, public=False)
    mnew = s.xr("s?A:(t?B*60:C)", {"s": real, "A": rmin, "t": op, "B": set_h, "C": msim}, "Min_Day", C)
    s.p.wire(mnew, mprev)
    wrap = s.xb("!s&!t&(A+B/60>=1440)", {"s": real, "t": op, "A": mprev, "B": dt}, "Midnight", C)
    wprev = s.blk("DELR", "", [1], module=C, public=False, backup=True)
    # +6 not -1: the left side of % stays >= 0 for an offset down to -6 (a negative % result is a C-ism to avoid)
    wd = s.xr("s?A:(t?C:(u?(D>=7?1:D+1):D))",
              {"s": real, "A": lwd, "t": op, "C": set_wd, "u": wrap, "D": wprev}, "WDay", C)
    s.p.wire(wd, wprev)
    dprev = s.blk("DELR", "", [1], module=C, public=False, backup=True)
    moprev = s.blk("DELR", "", [1], module=C, public=False, backup=True)
    dim = s.xr("M=2?(y?29:28):((M=4)|(M=6)|(M=9)|(M=11)?30:31)", {"M": moprev, "y": leap}, "Days_In_Month", C)
    md = s.xr("s?A:(t?B:(u?(D>=C?1:D+1):D))",
              {"s": real, "A": lmd, "t": op, "B": set_md, "u": wrap, "D": dprev, "C": dim}, "MDay", C)
    mo = s.xr("s?A:(t?B:(u&(D>=C)?(E>=12?1:E+1):E))",
              {"s": real, "A": lmo, "t": op, "B": set_mo, "u": wrap, "D": dprev, "C": dim, "E": moprev}, "Month", C)
    s.p.wire(md, dprev); s.p.wire(mo, moprev)
    yr = s.xr("t?A:((B=1)&(C=12)?D+1:D)", {"t": op, "A": set_y, "B": mo, "C": moprev, "D": yprev}, "Year", C)
    s.p.wire(yr, yprev)
    # period counters: every program detects a new hour / day / month by a change of these (a pulse could be lost
    # on the way through a binding, a changed number is not). A new day / month is a change of the DATE, never a
    # clock set or a daylight saving jump as such (that made a false day and month before).
    dn_prev = s.blk("DELR", "", [1], module=C, public=False, backup=True)
    dn = s.xr("(A!=B)|(C!=D)?E+1:E", {"A": md, "B": dprev, "C": mo, "D": moprev, "E": dn_prev}, "Day_Num", C)
    s.p.wire(dn, dn_prev)
    mn_prev = s.blk("DELR", "", [1], module=C, public=False, backup=True)
    mn = s.xr("A!=B?C+1:C", {"A": mo, "B": moprev, "C": mn_prev}, "Month_Num", C)
    s.p.wire(mn, mn_prev)
    hour = s.xr("A/60", {"A": mnew}, "Hour", C)
    # simulated seconds since the program start (tests measure their delays on it, not on the wall clock)
    ssp = s.blk("DELR", "", [0], module=C, public=False)
    s.p.wire(s.xr("A+B", {"A": ssp, "B": dt}, "Sim_S", C, "s"), ssp)
    s.xr("A*24+INT(B)", {"A": dn, "B": hour}, "Hour_Num", C)
    s.xr("(A-1)*1440+B", {"A": wd, "B": mnew}, "Week_Min", C)
    # --- outdoor -------------------------------------------------------------------------------------------------
    ot_set, swing = s.pvr("OT_Set", 0, "degC", E), s.pvr("OT_Swing", 0, "K", E)
    ot = s.xr("A+B*SIN((C-9)*0.2618)", {"A": ot_set, "B": swing, "C": hour}, "OT", E, "degC")
    sunny, ot_rh = s.pvr("Sunny", 0, "", E), s.pvr("OT_RH", 85, "%Rh", E)
    s.xr("(B>9)&(B<17)?A*SIN((B-9)*0.3927):0", {"A": sunny, "B": hour}, "Sun", E)
    s.xr("6.112*EXP(17.67*A/(A+243.5))*B*2.1674/(273.15+A)", {"A": ot, "B": ot_rh}, "AH_Out", E, "g/m3")
    return s


def substation():
    s = P("Sub")
    I, O, H, D, W, A = "Inputs", "Outdoor", "TV1", "DHW", "Water", "Alarms"
    OT, TS, TR, TRP = s.ri("OT", "degC"), s.ri("TS", "degC"), s.ri("TR", "degC"), s.ri("TRP", "degC")
    TDHW = s.ri("TDHW", "degC")
    R = [s.ri(f"R_{n}", "degC") for n in RN]
    Main_M, DHW_M = s.ri("Main_M", "l"), s.ri("DHW_M", "l")
    Shift = s.ri("Shift", "K")
    Hour, WDay, Day_Num, Month_Num, Hour_Num = (s.ri(n) for n in ("Hour", "WDay", "Day_Num", "Month_Num", "Hour_Num"))
    Warp = s.ri("Warp")
    dt = s.warp(Warp, I)
    ready = s.ready(I)
    # --- outdoor: filtered (tau 2 h), 24 h mean from 24 hourly means -------------------------------------------
    ot_f = s.outdoor(OT, -60, 60, 7200, "OT_F", O, ready)
    new_h = s.period_change(Hour_Num, ready, "New_Hour", O)
    one = s.xb("A>-100", {"A": OT}, "", O, public=False)
    hm = s.period_mean(OT, one, new_h, "OT_Hour_Mean", O)
    ot24, ot24_full = s.shift_mean(hm, new_h, 24, "OT_24h", O, init=-99, empty_below=-60)
    on_l, off_l = s.pvr("Summer_On", 17, "degC", O), s.pvr("Summer_Off", 15, "degC", O)
    sp = s.blk("DELB", "", [0], module=O, public=False)
    # judged only on a full 24 h (after a restart the circuit stays in winter mode until 24 hourly means exist)
    summer = s.xb("(t&(A>B))|(s&(A>C))", {"A": ot24, "B": on_l, "C": off_l, "s": sp, "t": ot24_full}, "Summer", O)
    s.p.wire(summer, sp)
    en = s.pvb("Heat_Enable", 1, H)
    heat = s.xb("s&!t", {"s": en, "t": summer}, "Heat_On", H)
    # --- heating curve with the shift ---------------------------------------------------------------------------
    pts = []
    for x, y in CURVE:
        pts += [x, s.p.const(f"Curve_{'m' if x < 0 else 'p'}{abs(x)}", y, "°C")]
    curve = s.blk("CURVE", "Curve_SP", [1] + pts, [(0, ot_f)], module=H, unit="degC")
    shift_man = s.pvr("Shift_Man", 0, "K", H)
    lo, hi = s.pvr("TS_Min", 20, "degC", H), s.pvr("TS_Max", 70, "degC", H)
    raw = s.xr("A+B+C", {"A": curve, "B": Shift, "C": shift_man}, "TS_SP_Raw", H, "degC")
    ts_sp = s.xr("A<B?B:(A>C?C:A)", {"A": raw, "B": lo, "C": hi}, "TS_SP", H, "degC")
    # --- exercise while off: Monday 10:00, pump Ex_Time, valve full stroke (open the first half, then shut) --------
    ex_min = s.pvr("Ex_Time", 5, "", H)
    ex = s.xb("s&(A=1)&(B>=10)&(B<10+C/60)", {"s": summer, "A": WDay, "B": Hour, "C": ex_min}, "Ex_Run", H)
    ex_v = s.xr("s&(B<10+C/120)?100:0", {"s": ex, "B": Hour, "C": ex_min}, "Ex_Valve", H, "%")
    # --- high limit, latched until reset --------------------------------------------------------------------------
    hl_lim, hl_rst = s.pvr("HL_Limit", 75, "degC", H), s.pvb("HL_Reset", 0, H)
    hlp = s.blk("DELB", "", [0], module=H, public=False)
    # Above the limit AND inside the sensor range (0..120 degC, below) for 5 s (real): one wrong sample must not latch it. A sensor
    # out of range is a sensor fault (valve to TV1_FaultPos), not a high temperature. Above 120 degC the trip already stands.
    hl_over = s.on_total(s.xb("(A>B)&(A<=120)", {"A": TS, "B": hl_lim}, "", H, public=False), 5, "HL_Over", H)
    hl = s.xb("o|(p&!s)", {"o": hl_over, "p": hlp, "s": hl_rst}, "HL_Trip", H)
    s.p.wire(hl, hlp)
    # --- supply PI on the primary valve: Kp 2 %/K, Ti 60 s (real time) ---------------------------------------------
    # Supply sensor: out of 0..120 degC (or not a number) = bad. The loop never sees a bad value: its measurement
    # is the last good one (taken while good); after 5 s (real) of bad the valve goes to TV1_FaultPos,
    # until three readings in a row are good. The PI
    # tracks the command that really goes to the valve (TSg = last cycle's TV1_Cmd, mode 0 whenever it does not
    # control), so manual, high limit, exercise and fault positions hand back without a jump.
    ts_bad_now = s.xb("!((A>=0)&(A<=120))", {"A": TS}, "TS_Bad_Now", H)
    ts_bad, ts_three = s.sensor_fault(ts_bad_now, 5, "TS_Bad", H)
    ts_good = s.hold(TS, s.xb("!s", {"s": ts_bad_now}), "TS_Good", H, init=40, unit="degC")
    G, Ti = s.pvr("TV1_Gain", 2, "", H), s.pvr("TV1_Ti", 60, "s", H)
    man, fpos = s.pvr("TV1_Man", -1, "%", H), s.pvr("TV1_FaultPos", 30, "%", H)
    ctl = s.xb("s&!t&!u&(A<0)", {"s": heat, "t": hl, "u": ts_bad, "A": man}, "", H, public=False)
    s.xi("s?1:0", {"s": ctl}, "TV1_Mode", H)
    trk = s.blk("DELR", "", [0], module=H, public=False)     # the final command of the cycle before
    pid = s.vpi(ts_sp, ts_good, G, Ti, trk, s.xb("!s", {"s": ctl}, "", H, public=False), "TV1_PI", H, TS, ts_three)
    raw = s.xr("A>=0?A:(s?(u?C:B):(t?D:0))", {"A": man, "B": pid, "C": fpos, "D": ex_v, "s": heat, "t": ex, "u": ts_bad},
               "TV1_Req", H, "%")
    # the high limit acts last, on the value that leaves the program: it beats manual too
    tv1 = s.xr("t?0:(A<0?0:(A>100?100:A))", {"A": raw, "t": hl}, "TV1_Cmd", H, "%")
    s.p.wire(tv1, trk)
    s.xb("t&(A>0.5)", {"A": raw, "t": hl}, "HL_Acting", H)
    p1 = s.xb("s|t|(A>=0)", {"s": heat, "t": ex, "A": man}, "P1_Cmd", H)
    # primary return supervision, in the heating season only
    trp_lim, trp_d = s.pvr("TRP_Limit", 45, "degC", H), s.pvr("TRP_Delay", 3600, "s", H)
    trp_hi = s.on_delay(s.xb("s&(A>B)", {"s": heat, "A": TRP, "B": trp_lim}), trp_d, "TRP_High", H)
    # --- DHW ------------------------------------------------------------------------------------------------------
    dhw_sp, dis_sp = s.pvr("DHW_SP", 58, "degC", D), s.pvr("Dis_SP", 65, "degC", D)
    p2_en = s.pvb("P2_Enable", 1, D)
    rmin = s.xr("A", {"A": s.chain("MIN", R, D)}, "R_Min", D, "degC")
    leg_lim, leg_d = s.pvr("Leg_Limit", 55, "degC", D), s.pvr("Leg_Delay", 3600, "s", D)
    leg_hl, leg_hd = s.pvr("Leg_Hi_Limit", 50, "degC", D), s.pvr("Leg_Hi_Delay", 1800, "s", D)
    leg = s.on_delay(s.xb("A<B", {"A": rmin, "B": leg_lim}), leg_d, "Leg_Risk", D)
    leg_hi = s.on_delay(s.xb("A<B", {"A": rmin, "B": leg_hl}), leg_hd, "Leg_Risk_Hi", D)
    # thermal disinfection: weekly (Dis_Day 1 = Monday .. 7 = Sunday, Dis_Hour), or Dis_Start 0 -> 1
    dis_en, dis_day, dis_hour = s.pvb("Dis_Enable", 1, D), s.pvr("Dis_Day", 7, "", D), s.pvr("Dis_Hour", 3, "", D)
    dis_start, dis_max, dis_hold = s.pvb("Dis_Start", 0, D), s.pvr("Dis_Max", 7200, "s", D), s.pvr("Dis_Hold", 600, "s", D)
    dis_pass_t = s.pvr("Dis_Pass_T", 60, "degC", D)
    hp = s.prev(Hour, 0, D)
    due = s.xb("s&(A=B)&(C>=D)&(E<D)", {"s": dis_en, "A": WDay, "B": dis_day, "C": Hour, "D": dis_hour, "E": hp},
               "Dis_Due", D)
    man = s.edge(dis_start, D)
    actp = s.blk("DELB", "", [0], module=D, public=False)
    run_t = s.timer(actp, "Dis_Run_T", D)
    hold_t = s.timer(s.xb("p&(A>B)", {"p": actp, "A": rmin, "B": dis_pass_t}), "Dis_Hold_T", D)
    ok = s.xb("p&(A>=B)", {"p": actp, "A": hold_t, "B": dis_hold}, "Dis_Pass_Now", D)
    bad = s.xb("p&!s&(A>=B)", {"p": actp, "s": ok, "A": run_t, "B": dis_max}, "Dis_Fail_Now", D)
    start = s.xb("(s|t)&v&!p", {"s": due, "t": man, "v": dis_en, "p": actp}, "Dis_Begin", D)
    act = s.xb("(s|p)&!t&!u&v", {"s": start, "p": actp, "t": ok, "u": bad, "v": dis_en}, "Dis_Active", D)
    s.p.wire(act, actp)
    end = s.xb("s|t", {"s": ok, "t": bad}, "Dis_End", D)
    # log of the last run (each value also in a change-of-value trend log = the log rows)
    stamp = s.xr("A*24+B", {"A": Day_Num, "B": Hour}, "Sim_Time_H", D)
    st0 = s.hold(stamp, start, "Dis_Start_Tmp", D, public=False)
    s.hold(s.prev(st0, 0, D), end, "Dis_Last_Start", D)
    s.hold(stamp, end, "Dis_Last_End", D)
    s.hold(rmin, end, "Dis_Last_Low", D, unit="degC")
    res = s.hold(s.xr("s?1:2", {"s": ok}), end, "Dis_Last_Result", D)      # 0 none, 1 pass, 2 fail
    cnt_p = s.blk("DELR", "", [0], module=D, public=False, backup=True)
    cnt = s.xr("s?A+1:A", {"s": end, "A": cnt_p}, "Dis_Count", D)
    s.p.wire(cnt, cnt_p)
    s.xi("p?(A>0?2:1):(B>1.5?4:(B>0.5?3:0))", {"p": act, "A": hold_t, "B": res}, "Dis_State", D)
    sp_dhw = s.xr("s?A:B", {"s": act, "A": dis_sp, "B": dhw_sp}, "DHW_SP_Act", D, "degC")
    # DHW supply sensor bad -> the primary DHW valve shuts (scald side), PI tracks the shut valve
    tdhw_bad_now = s.xb("!((A>=0)&(A<=120))", {"A": TDHW}, "TDHW_Bad_Now", D)
    tdhw_bad, tdhw_three = s.sensor_fault(tdhw_bad_now, 5, "TDHW_Bad", D)
    tdhw_good = s.hold(TDHW, s.xb("!s", {"s": tdhw_bad_now}), "TDHW_Good", D, init=55, unit="degC")
    G2, Ti2 = s.pvr("TV2_Gain", 3, "", D), s.pvr("TV2_Ti", 30, "s", D)
    trk2 = s.blk("DELR", "", [0], module=D, public=False)    # the final command of the cycle before
    pid2 = s.vpi(sp_dhw, tdhw_good, G2, Ti2, trk2, tdhw_bad, "TV2_PI", D, TDHW, tdhw_three)
    tv2 = s.xr("s?0:A", {"A": pid2, "s": tdhw_bad}, "TV2_Cmd", D, "%")
    s.p.wire(tv2, trk2)
    p2 = s.xb("s", {"s": p2_en}, "P2_Cmd", D)
    # --- water main -----------------------------------------------------------------------------------------------
    new_d = s.period_change(Day_Num, ready, "New_Day", W)
    new_m = s.period_change(Month_Num, ready, "New_Month", W)
    mp = s.prev(Main_M, 0, W)
    inc = s.xr("s&(A>=B)?A-B:0", {"s": ready, "A": Main_M, "B": mp}, "", W)
    flow_raw = s.xr("B>0?A/B*3600:0", {"A": inc, "B": dt}, "", W)
    flow = s.lag(flow_raw, 300, 0, "Main_Flow", W, "l/h")
    d0 = s.hold(Main_M, new_d, "Main_D0", W, public=False)
    m0 = s.hold(Main_M, new_m, "Main_M0", W, public=False)
    s.xr("A-B", {"A": Main_M, "B": d0}, "Main_Day", W, "l")
    s.xr("A-B", {"A": Main_M, "B": m0}, "Main_Month", W, "l")
    s.hold(s.xr("A-B", {"A": mp, "B": s.prev(m0, 0, W)}), new_m, "Main_Last_Month", W, unit="l")
    dd0 = s.hold(DHW_M, new_d, "DHW_D0", W, public=False)
    s.xr("A-B", {"A": DHW_M, "B": dd0}, "DHW_Day", W, "l")
    # building night minimum: lowest 15 min flow between 02:00 and 05:00
    q = s.xr("INT(A*4)", {"A": Hour}, "", W)
    qch = s.changed(q, W, ready)
    elp = s.blk("DELR", "", [0], module=W, public=False)
    el = s.xr("s?0:A+B", {"s": qch, "A": elp, "B": dt}, "Bucket_T", W, "s")
    s.p.wire(el, elp)
    b0 = s.hold(Main_M, qch, "", W, public=False)
    bucket = s.xr("A>60?(B-C)/A*3600:-1", {"A": elp, "B": Main_M, "C": s.prev(b0, 0, W)}, "Bucket_Flow", W, "l/h")
    in_win = s.xb("(A>=2)&(A<5)", {"A": hp}, "", W, public=False)        # the bucket that just ended was in 02..05
    n_start = s.xb("(A>=2)&(B<2)", {"A": Hour, "B": hp}, "Night_Begin", W)
    n_end = s.xb("(A>=5)&(B<5)", {"A": Hour, "B": hp}, "Night_End", W)
    nmp = s.blk("DELR", "", [99999], module=W, public=False)
    nmin = s.xr("s?99999:(t&u&(B>=0)&(B<A)?B:A)", {"s": n_start, "t": qch, "u": in_win, "A": nmp, "B": bucket},
                "Night_Min_Now", W, "l/h")
    s.p.wire(nmin, nmp)
    nlast = s.hold(nmin, n_end, "Night_Min", W, unit="l/h")
    nm_lim, nm_n = s.pvr("Night_Limit", 30, "", W), s.pvr("Night_Count", 3, "", W)
    nc_p = s.blk("DELR", "", [0], module=W, public=False, backup=True)
    nc = s.xr("s?(A>B?C+1:0):C", {"s": n_end, "A": nmin, "B": nm_lim, "C": nc_p}, "Nights_High", W)
    s.p.wire(nc, nc_p)
    night_alm = s.xb("A>=B", {"A": nc, "B": nm_n}, "Night_Min_High", W)
    # burst at building level, optional main valve (closes only if enabled; operator reset)
    b_lim, b_d = s.pvr("Burst_Limit", 2.0, "", W), s.pvr("Burst_Delay", 600, "s", W)
    burst = s.on_delay(s.xb("A/3600>B", {"A": flow, "B": b_lim}), b_d, "Main_Burst", W)
    v_en, v_rst = s.pvb("Main_Valve_En", 0, W), s.pvb("Main_Valve_Reset", 0, W)
    close = s.latch(s.xb("s&t", {"s": burst, "t": v_en}), v_rst, "Main_Valve_Shut", W)
    main_open = s.xb("!s", {"s": close}, "Main_Valve_Cmd", W)
    # --- alarms -----------------------------------------------------------------------------------------------------
    for nm, src, text, prio in (("Alm_HL", hl, "Supply TV1 high limit 75 degC tripped, valve closed", 1),
                                ("Alm_TS", ts_bad, "Supply TV1 sensor fault, valve at fault position", 2),
                                ("Alm_TDHW", tdhw_bad, "DHW supply sensor fault, DHW valve shut", 2),
                                ("Alm_TRP", trp_hi, "Primary return temperature high", 3),
                                ("Alm_Leg", leg, "Legionella risk: circulation return below 55 degC", 2),
                                ("Alm_Leg_Hi", leg_hi, "Legionella risk high: circulation return below 50 degC", 1),
                                ("Alm_Dis_Fail", s.xb("A>1.5", {"A": res}), "Thermal disinfection failed", 2),
                                ("Alm_Night", night_alm, "Building night minimum flow high on 3 nights", 3),
                                ("Alm_Burst", burst, "Water main flow above burst limit", 1)):
        s.p.alarm(nm, src, text, priority=prio, module=A)
    s.bo("P1", p1); s.ro("TV1", tv1, "%"); s.bo("P2", p2); s.ro("TV2", tv2, "%"); s.bo("Main_Valve", main_open)
    return s


def subsim(apts=None):
    APTS_ = [a["id"] for a in apts] if apts is not None else APTS
    s = P("SubSim")
    I, M, T = "Inputs", "Model", "Test"
    TV1, TV2 = s.ri("TV1", "%"), s.ri("TV2", "%")
    P1, P2 = s.bi("P1"), s.bi("P2")
    Warp = s.ri("Warp")
    s.warp(Warp, I)
    Ta = [s.ri(f"T_{a}", "degC") for a in APTS_]
    Fa = [s.ri(f"F_{a}") for a in APTS_]                      # apartment water flow l/min (cold + hot)
    Ha = [s.ri(f"H_{a}") for a in APTS_]                      # of which hot
    stuck = s.pvr("TV1_Stuck", -1, "%", T)                    # a valve stuck at a position (-1 = no fault)
    ts_ofs, trp_add = s.pvr("TS_Ofs", 0, "K", T), s.pvr("TRP_Add", 0, "K", T)
    common = s.pvr("Common_Use", 0.03, "", T)
    loss = [s.pvr(f"Loss_{n}", CFG["risers"][r]["loss_k"], "K", T) for n, r in zip(RN, RISERS)]
    stk = [s.pvb(f"Stuck_{n}", 0, T) for n in RN]
    # --- building and radiator circuit (real time: valve dead time 15 s, lag 90 s) -----------------------------------
    tb = s.xr(f"A/{len(APTS_)}", {"A": s.tree_sum(Ta, M)}, "T_Bldg", M, "degC")
    v = s.xr("A>=0?A:B", {"A": stuck, "B": TV1}, "Valve_Pos", M, "%")
    d = v
    for _ in range(15):                                       # 15 cycles of 1 s = 15 s dead time
        d = s.prev(d, 0, M)
    tsp = s.blk("DELR", "", [40], module=M, public=False)
    tr = s.xr("(A+B)/2", {"A": tb, "B": tsp}, "TR", M, "degC")
    tgt = s.xr("s?A+B/100*(85-A):C", {"s": P1, "A": tr, "B": d, "C": tb}, "TS_Target", M, "degC")
    ts = s.lag(tgt, 90, 40, "TS_True", M, "degC", warped=False)
    s.p.wire(ts, tsp)
    # TS_Spike > 0: the supply sensor reads -40 degC for that many REAL seconds from the moment it is set (the
    # model makes the spike, so its length does not depend on how fast a test can write)
    spike = s.pvr("TS_Spike", 0, "s", T)
    sp_on = s.xb("A>0", {"A": spike}, "", M, public=False)
    sp_t = s.timer(sp_on, "", M, warped=False)
    sp_act = s.xb("s&(A<=B)", {"s": sp_on, "A": sp_t, "B": spike}, "Spike_On", M)
    s.xr("s?-40:A+B", {"s": sp_act, "A": ts, "B": ts_ofs}, "TS", M, "degC")
    s.xr("A+3+B", {"A": tr, "B": trp_add}, "TRP", M, "degC")
    # --- DHW exchanger (real time) and risers (warped lag) -------------------------------------------------------------
    tdhw = s.lag(s.xr("10+A/100*70", {"A": TV2}), 40, 55, "TDHW", M, "degC", warped=False)
    for n, l, k in zip(RN, loss, stk):
        tgt_r = s.xr("s?A-(t?2*B:B):20", {"s": P2, "t": k, "A": tdhw, "B": l}, "", M)
        s.lag(tgt_r, 300, 55, f"R_{n}", M, "degC")
    # --- meters: main = apartments x (1 + common use); small flows under-registered by 10 % -----------------------
    ftot = s.tree_sum(Fa, M, "Flow_Apts")
    fmain = s.xr("A<2?A*(1+B)*0.9:A*(1+B)", {"A": ftot, "B": common}, "Flow_Main", M)
    s.meter(fmain, "Main_M", M, res=0.1)                     # building meter: a bus value in 0.1 l
    s.meter(s.tree_sum(Ha, M, "Flow_Hot"), "DHW_M", M)
    return s


if __name__ == "__main__":
    io = {}
    for prog in (site(), substation(), subsim()):
        prog.save(os.path.join(HERE, prog.p.title + ".aut"))
        io[prog.p.title] = public(prog)
        print(f"{prog.p.title}.aut {len(list(prog.p.all_blocks()))} blocks")
    json.dump(io, open(os.path.join(HERE, "sub_io.json"), "w"), indent=1)
