#!/usr/bin/env python3
"""make_damper.py - the DAMPER type (one Function Block program, one copy per entry of dampers.json), its plant
model and the stage-1 stand-in.

    Damper.aut      the type: command arbiter, travel supervision, position mismatch, limit switch fault, power
                    loss, last travel times, the periodic test of this damper, its alarms. Cycle 100 ms.
    DamperSim.aut   plant model of one damper: position 0..100 %, motor open (t_open), spring close (t_close),
                    faults to inject (stuck, slow, limit switch lost, both limits made, power loss). Cycle 100 ms.
    DStim.aut       stand-in for the engine and the test sequencer while the damper is verified alone (stage 1,
                    tests D1..D7): operator values in place of the inputs the Effect / DTest programs give later.
    damper_io.json  public signals of the three programs.

Codes on the arbiter inputs (from the engine's Effect program): 0 none, 1 drive closed (safe), 2 drive open.
State: 0 CLOSED, 1 OPENING, 2 OPEN, 3 CLOSING, 4 TRAVEL_FAULT, 5 MISMATCH, 6 LS_FAULT, 7 POWER_LOSS.
Source: 4 firefighter override, 3 fire matrix, 2 live drill, 1 damper test, 0 normal BMS.
Test phase: 0 idle, 1 closing, 2 hold, 3 opening, 4 done, 5 aborted (reopened). Verdict 1 PASS, 2 FAIL, 3 ABORTED.
"""
import json, os, sys
from firelib import P, HERE, load, public, num

SITE = load("effects.json")["site"]
LIM, TST = SITE["damper_limit"], SITE["test"]


def damper():
    d = P("DAMPER")
    I, S = "Inputs", "Set"
    ovr, mx, dr = d.ri("Ovr", I), d.ri("Mx", I), d.ri("Dr", I)
    t_idx, t_zone = d.ri("Test_Idx", I), d.ri("Test_Zone", I)
    t_run, t_abort = d.bi("Test_Run", I), d.bi("Test_Abort", I)
    o, k, pw = d.bi("Open_LS", I), d.bi("Closed_LS", I), d.bi("Power_OK", I)
    idx, zone = d.pvi("Index", 1, S), d.pvi("Zone", 1, S)
    to_c, tc_c = d.pvr("T_Open_C", 45, S, "s"), d.pvr("T_Close_C", 15, S, "s")
    nrm = d.pvb("Normal_Open", 1, S)
    f_rst = d.pvb("Fault_Reset", 0, S)                                # acknowledge on the pop-up: clears the latch
    lf, lmax = d.pvr("Lim_Factor", LIM["factor"], S), d.pvr("Lim_Max", LIM["max_s"], S, "s")
    mm_t, lsf_t = d.pvr("Mismatch_T", LIM["mismatch_s"], S, "s"), d.pvr("LSF_T", LIM["ls_fault_s"], S, "s")
    tf, tmax = d.pvr("Test_Factor", TST["factor"], S), d.pvr("Test_Max", TST["max_s"], S, "s")
    thold = d.pvr("Test_Hold", TST["hold_s"], S, "s")

    # --- periodic test of this damper (phase chain; inputs of the cycle before where it closes a loop) ----------
    T = "Test"
    ph_prev = d.blk("DELR", "", [0], module=T, public=False)
    tfl_prev = d.blk("DELB", "", [0], module=T, public=False)
    sel = d.xb("u&A=B", {"u": t_run, "A": t_idx, "B": idx}, "Selected", T)
    part = d.xb("A<1|A=B", {"A": t_zone, "B": zone}, "Part", T, public=False)
    tp = d.since(d.changed(ph_prev, T), "Phase_T", T)            # time in the phase of the cycle before
    n1 = d.xi("A=0?1:(A=1&(k|t)?2:(A=3&(o|t)?4:A))", {"A": ph_prev, "k": k, "o": o, "t": tfl_prev}, "", T)
    n2 = d.xi("A=2&B>=C?3:D", {"A": ph_prev, "B": tp, "C": thold, "D": n1}, "", T)
    ph = d.xi("u&v?(w&A>0&A<4?5:B):0", {"A": ph_prev, "B": n2, "u": sel, "v": part, "w": t_abort}, "Phase", T)
    d.p.wire(ph, ph_prev)
    tst = d.xi("A=1|A=2?1:(A=3|A=5?2:0)", {"A": ph}, "Test_Code", T)
    d.xi("u?(!v?1:(A>=4?2:0)):0", {"A": ph, "u": sel, "v": part}, "Test_Done", T)

    # --- command arbiter: override > matrix > live drill > test > normal ----------------------------------------
    A = "Arb"
    code = d.xi("A>0?A:(B>0?B:(C>0?C:D))", {"A": ovr, "B": mx, "C": dr, "D": tst}, "Code", A)
    d.xi("A>0?4:(B>0?3:(C>0?2:(D>0?1:0)))", {"A": ovr, "B": mx, "C": dr, "D": tst}, "Source", A)
    cmd = d.xb("A=2|(A=0&n)", {"A": code, "n": nrm}, "Cmd_Out", A)

    # --- travel supervision ------------------------------------------------------------------------------------
    V = "Travel"
    chg = d.changed(cmd, V, binary=True)
    clr = d.xb("s|t", {"s": chg, "t": d.changed(f_rst, V, binary=True)}, "", V, public=False)   # a fault reset supervises anew
    tc = d.since(clr, "Cmd_T", V)                                  # 0.1 s resolution at a 100 ms cycle
    lim = d.xr("u?(A*C<D?A*C:D):(B*C<D?B*C:D)", {"A": to_c, "B": tc_c, "C": lf, "D": lmax, "u": cmd}, "Limit", V,
               "s")
    r_prev = d.blk("DELB", "", [0], module=V, public=False)
    end = d.xb("c?o:k", {"c": cmd, "o": o, "k": k}, "", V, public=False)
    reached = d.xb("!s&(t|u)", {"s": chg, "t": r_prev, "u": end}, "Reached", V)
    d.p.wire(reached, r_prev)
    tfl_p = d.blk("DELB", "", [0], module=V, public=False)
    tfl = d.xb("!s&(t|(!u&p&(A>B)))", {"s": clr, "t": tfl_p, "u": reached, "p": pw, "A": tc, "B": lim},
               "Travel_Fault", V)
    d.p.wire(tfl, tfl_p); d.p.wire(tfl, tfl_prev)
    first = d.xb("u&!t", {"u": reached, "t": r_prev}, "", V, public=False)       # end limit reached, first cycle
    d.hold(tc, d.xb("s&c", {"s": first, "c": cmd}, "", V, public=False), "Last_Open_T", V, unit="s")
    d.hold(tc, d.xb("s&!c", {"s": first, "c": cmd}, "", V, public=False), "Last_Close_T", V, unit="s")
    mm = d.on_delay(d.xb("u&!t", {"u": reached, "t": end}, "", V, public=False), mm_t, "Mismatch", V)
    lsf = d.on_delay(d.xb("o&k", {"o": o, "k": k}, "", V, public=False), lsf_t, "LS_Fault", V)

    # --- state, feedback, closed-by ----------------------------------------------------------------------------
    St = "State"
    d.xi("l?6:(!p?7:(m?5:(t?4:(o?2:(k?0:(c?1:3))))))",
         {"l": lsf, "p": pw, "m": mm, "t": tfl, "o": o, "k": k, "c": cmd}, "State", St)
    d.xr("l|m|t?0.5:(o&!k?1:(k&!o?0:0.5))", {"k": k, "l": lsf, "m": mm, "o": o, "t": tfl}, "Fb", St)
    d.xi("k&!o?(!p?2:(c?0:1)):0", {"c": cmd, "k": k, "o": o, "p": pw}, "Closed_By", St)

    # --- test times and verdict ----------------------------------------------------------------------------------
    t_close = d.hold(tc, d.xb("A=1", {"A": ph_prev}, "", T, public=False), "Test_Close_T", T, unit="s")
    t_open = d.hold(tc, d.xb("A=3", {"A": ph_prev}, "", T, public=False), "Test_Open_T", T, unit="s")
    ok = d.xb("A<=C*E&A<=F&B<=D*E&B<=F", {"A": t_close, "B": t_open, "C": tc_c, "D": to_c, "E": tf, "F": tmax},
              "", T, public=False)
    v_now = d.xi("A=5?3:(p?1:2)", {"A": ph, "p": ok}, "", T, public=False)
    verdict = d.hold(v_now, d.xb("A>=4&B<4", {"A": ph, "B": ph_prev}, "", T, public=False), "Verdict", T)

    Al = "Alarms"
    d.p.alarm("Travel", tfl, "Damper travel fault: no end limit within the limit time", priority=1, module=Al)
    d.p.alarm("Mismatch", mm, "Damper position mismatch: end limit lost with the command unchanged", priority=1,
              module=Al)
    d.p.alarm("LS_Fault", lsf, "Damper limit switch fault: both limits made", priority=1, module=Al)
    d.p.alarm("Power", d.xb("!p", {"p": pw}, "Power_Lost", St), "Damper actuator power lost, spring closed",
              priority=1, module=Al)
    d.p.alarm("Test_Fail", d.xb("A=2", {"A": verdict}, "Test_Failed", T),
              "Damper test failed: travel time above 1.3 x commissioning or 60 s (maintenance)", priority=3,
              module=Al)
    return d


def sim():
    s = P("DAMPER_SIM")
    I, S, M = "Inputs", "Set", "Model"
    c = s.bi("Cmd", I)
    t_o, t_c = s.pvr("T_Open", 45, S, "s"), s.pvr("T_Close", 15, S, "s")
    stuck, slow = s.pvb("Stuck", 0, S), s.pvr("Slow", 1, S)
    ls_lost, both, pl = s.pvi("LS_Lost", 0, S), s.pvb("LS_Both", 0, S), s.pvb("Power_Lost", 0, S)
    prev = s.blk("DELR", "", [100], module=M, public=False)
    drive = s.xb("u&!v", {"u": c, "v": pl}, "Drive", M)
    raw = s.xr("s?B:(u?B+100*C/(A*F):B-100*C/(D*F))",
               {"A": t_o, "B": prev, "C": s.tcyc(M), "D": t_c, "F": slow, "s": stuck, "u": drive}, "", M)
    pos = s.xr("A>100?100:(A<0?0:A)", {"A": raw}, "Pos", M, "%")
    s.p.wire(pos, prev)
    s.xb("(A>=98&B!=1)|u", {"A": pos, "B": ls_lost, "u": both}, "Open_LS", M)
    s.xb("(A<=2&B!=2)|u", {"A": pos, "B": ls_lost, "u": both}, "Closed_LS", M)
    s.xb("!v", {"v": pl}, "Power_OK", M)
    return s


def stim():
    """Stage 1 only: what the engine (Effect) and the test sequencer (DTest) will give the damper."""
    s = P("DAMPER_STIM")
    M = "Stim"
    for n in ("Ovr", "Mx", "Dr", "Test_Idx", "Test_Zone"):
        s.pvi(n, 0, M)
    for n in ("Test_Run", "Test_Abort"):
        s.pvb(n, 0, M)
    return s


STIM_BINDS = [("Ovr", "Stim/Ovr"), ("Mx", "Stim/Mx"), ("Dr", "Stim/Dr"), ("Test_Idx", "Stim/Test_Idx"),
              ("Test_Zone", "Stim/Test_Zone"), ("Test_Run", "Stim/Test_Run"), ("Test_Abort", "Stim/Test_Abort")]


def build(out=HERE):
    progs = {"Damper": damper(), "DamperSim": sim(), "DStim": stim()}
    for n, p in progs.items():
        p.save(os.path.join(out, n + ".aut"))
    return progs


if __name__ == "__main__":
    progs = build()
    json.dump({n: public(p) for n, p in progs.items()}, open(os.path.join(HERE, "damper_io.json"), "w"), indent=0)
    for n, p in progs.items():
        st = p.p.stats()
        print(f"{n}.aut: {st['blocks']} blocks, {st['public']} public, modules {', '.join(st['modules'])}")
