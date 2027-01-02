#!/usr/bin/env python3
"""make_fan.py - the EXTRACT FAN unit (one per stairwell; the same files in folders FanA, FanB, FanC).

    Fan.aut      duct pressure PI on the VFD speed (20..100 %): set value by time programme (low 23-06 70 Pa,
                 normal 120 Pa, boost 16:30-19:00 160 Pa) or operator mode, frost reduction x0.8 below -15 degC and
                 x0.6 below -25 degC with 2 K hysteresis, belt / fan fault (running and pressure < 30 Pa for 3 min,
                 or VFD fault), latched until reset.
    FanSim.aut   fan model: pressure = 250 Pa x (speed / 100)^2 through a 10 s lag (real time); belt break and VFD
                 fault as test inputs.
"""
import json, os
from aptlib import P, HERE, public


def fan():
    f = P("Fan")
    I, S, C, A = "Inputs", "Set", "Ctrl", "Alarms"
    Pr, OT, Hour, Warp = f.ri("P", "Pa"), f.ri("OT", "degC"), f.ri("Hour"), f.ri("Warp")
    vfd = f.bi("VFD_Fault")
    f.warp(Warp, I)
    pv = lambda n, v, u="": f.pvr(n, v, u, S)
    sp_lo, sp_no, sp_bo = pv("SP_Low", 70, "Pa"), pv("SP_Normal", 120, "Pa"), pv("SP_Boost", 160, "Pa")
    lo_a, lo_b, bo_a, bo_b = pv("Low_From", 23), pv("Low_To", 6), pv("Boost_From", 16.5), pv("Boost_To", 19)
    fr1, fr2, hy = pv("Frost1_T", -15, "degC"), pv("Frost2_T", -25, "degC"), pv("Frost_Hyst", 2, "K")
    k1, k2 = pv("Frost1_K", 0.8), pv("Frost2_K", 0.6)
    ovr = pv("Mode_Ovr", 0)                       # 0 auto, 1 low, 2 normal, 3 boost, 4 off; anything else = auto
    G, Ti = pv("Gain", 0.2), pv("Ti", 20, "s")
    f_lim, f_d = pv("Fault_P", 30, "Pa"), pv("Fault_Delay", 180, "s")
    en, rst = f.pvb("Enable", 1, S), f.pvb("Fault_Reset", 0, S)
    auto = f.xi("(A>=B)|(A<C)?1:((A>=D)&(A<E)?3:2)", {"A": Hour, "B": lo_a, "C": lo_b, "D": bo_a, "E": bo_b},
                "Mode_Auto", C)
    mode = f.xi("(A>=1)&(A<=4)&(A=INT(A))?A:B", {"A": ovr, "B": auto}, "Mode", C)
    base = f.xr("A=1?B:(A=3?D:C)", {"A": mode, "B": sp_lo, "C": sp_no, "D": sp_bo}, "SP_Base", C, "Pa")
    p1, p2 = f.blk("DELB", "", [0], module=C, public=False), f.blk("DELB", "", [0], module=C, public=False)
    f1 = f.xb("(A<B)|(s&(A<B+C))", {"A": OT, "B": fr1, "C": hy, "s": p1}, "Frost1", C)
    f2 = f.xb("(A<B)|(s&(A<B+C))", {"A": OT, "B": fr2, "C": hy, "s": p2}, "Frost2", C)
    f.p.wire(f1, p1); f.p.wire(f2, p2)
    sp = f.xr("A*(t?C:(s?B:1))", {"A": base, "B": k1, "C": k2, "s": f1, "t": f2}, "SP_Act", C, "Pa")
    run = f.xb("s&(ABS(A-4)>0.5)", {"s": en, "A": mode}, "Run_Cmd", C)
    # pressure sensor out of -50..1000 Pa (or not a number): the PI gets the last good value, after 5 s the speed
    # goes to Fault_Speed, until three readings in a row are good; the PI tracks the speed that really goes out (TSg = last cycle's Speed_Cmd)
    p_bad_now = f.xb("!((A>=-50)&(A<=1000))", {"A": Pr}, "P_Bad_Now", C)
    p_bad, p_three = f.sensor_fault(p_bad_now, 5, "P_Bad", C)
    p_good = f.hold(Pr, f.xb("!s", {"s": p_bad_now}), "P_Good", C, unit="Pa")
    fspd = pv("Fault_Speed", 60, "%")
    trk = f.blk("DELR", "", [0], module=C, public=False)     # the speed of the cycle before
    pid = f.vpi(sp, p_good, G, Ti, trk, f.xb("!s|t", {"s": run, "t": p_bad}, "", C, public=False), "Fan_PI", C,
                Pr, p_three, lo=20, hi=100)
    speed = f.xr("s?(t?B:A):0", {"s": run, "t": p_bad, "A": pid, "B": fspd}, "Speed_Cmd", C, "%")
    f.p.wire(speed, trk)
    low_p = f.on_delay(f.xb("s&!t&(A<B)", {"s": run, "t": p_bad_now, "A": Pr, "B": f_lim}), f_d, "Low_Pressure", A, warped=False)
    fault = f.latch(f.xb("s|t", {"s": low_p, "t": vfd}), rst, "Fan_Fault", A)
    f.p.alarm("Alm_Fan", fault, "Extract fan fault: belt or VFD", priority=2, module=A)
    f.p.alarm("Alm_P_Sensor", p_bad, "Extract duct pressure sensor fault, fan at fixed speed", priority=3, module=A)
    f.ro("Speed", speed, "%"); f.bo("Run", run)
    return f


def fansim():
    s = P("FanSim")
    M, T = "Model", "Test"
    sp, run = s.ri("Speed", "%"), s.bi("Run")
    belt, vfd = s.pvb("Belt_Break", 0, T), s.pvb("VFD_Fault", 0, T)
    tgt = s.xr("s&!t&!u?250*A*A/10000:3", {"s": run, "t": belt, "u": vfd, "A": sp}, "", M)
    s.lag(tgt, 10, 0, "P", M, "Pa", warped=False, public=True)
    s.xb("s", {"s": vfd}, "VFD_Fault_Out", M)
    return s


if __name__ == "__main__":
    a, m = fan(), fansim()
    a.save(os.path.join(HERE, "Fan.aut")); m.save(os.path.join(HERE, "FanSim.aut"))
    json.dump({"Fan": public(a), "FanSim": public(m)}, open(os.path.join(HERE, "fan_io.json"), "w"), indent=1)
    print(f"Fan.aut {len(list(a.p.all_blocks()))} blocks, FanSim.aut {len(list(m.p.all_blocks()))} blocks")
