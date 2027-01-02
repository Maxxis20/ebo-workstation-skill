#!/usr/bin/env python3
"""make_room.py - the conference room control program (one file for every room) and its plant model.

    Room.aut      control: occupancy mode, temperature sequence heating / dead band / cooling with interlock,
                  airflow demand (CO2, cooling assist, RH, mode minimum), alarms. Same file in every room;
                  what differs per room (airflow limits) are operator values written into each room's copy.
    RoomSim.aut   plant model of one room (heat balance, CO2, RH, VAV box) with test inputs.
    room_io.json  public signals of both programs (for bindings, MQTT and graphics).

Control description: README.md, "The room program".
"""
import json, os
from roomlib import P, HERE

OPEN_RATE, RELEASE_T = 2, 600                                      # % per s, s (the valve loops)
WAIT_MIN, WAIT_MAX = 30, 120                                       # s, the wait between heating and cooling
Q = {"Q_Max": 96, "Q_Occ": 38, "Q_Stby": 12, "Q_Unocc": 0}          # CR103 Pine; each room gets its own values


def room():
    r = P("Room")
    I, S, C, A, O, K = "Inputs", "Set", "Ctrl", "Alarms", "Outputs", "Air"
    # --- inputs (bound per room: sensor, VAV box, AHU, schedule) ---------------------------------------------
    T, RHv, CO2 = r.ri("T", "degC"), r.ri("RH", "%Rh"), r.ri("CO2", "ppm")
    Flow, Damper, T_Sup, P_Duct = r.ri("Flow"), r.ri("Damper", "%"), r.ri("T_Sup", "degC"), r.ri("P_Duct", "Pa")
    PIR, Sched, AHU_Run = r.bi("PIR"), r.bi("Sched"), r.bi("AHU_Run")
    HV_Fault, CV_Fault = r.bi("HV_Fault"), r.bi("CV_Fault")
    # status of each sensor value from its source (driver status, communication time-out, stale): 1 = bad
    St = {"T": r.bi("T_St"), "RH": r.bi("RH_St"), "CO2": r.bi("CO2_St")}
    # pass-through copies of the measurements for readers outside (floor aggregates, pages, trace)
    for n, s_, u in (("T", T, "degC"), ("RH", RHv, "%Rh"), ("CO2", CO2, "ppm"), ("Flow", Flow, ""), ("Damper", Damper, "%"),
                     ("T_Sup", T_Sup, "degC"), ("P_Duct", P_Duct, "Pa")):
        r.xr("A", {"A": s_}, n, "Meas", u)
    # --- operator values --------------------------------------------------------------------------------------
    sp = {n: r.pvr(n, v, "degC") for n, v in (("H_Occ", 21), ("C_Occ", 24), ("H_Stby", 19), ("C_Stby", 26),
                                              ("H_Unocc", 16), ("C_Unocc", 28))}
    Offset = r.pvr("Offset", 0, "degC")
    CO2_SP, CO2_Lim, RH_Lim = r.pvr("CO2_SP", 800, "ppm"), r.pvr("CO2_Lim", 1000, "ppm"), r.pvr("RH_Lim", 60, "%Rh")
    Mode_Ovr = r.pvr("Mode_Ovr", 0)                    # 0 auto, 1 occupied, 2 standby, 3 unoccupied; else = auto
    Ovr_Time = r.pvr("Ovr_Time", 14400, "s")           # an override expires after this time; 0 = never
    HV_Man, CV_Man = r.pvr("HV_Man", -1, "%"), r.pvr("CV_Man", -1, "%")   # -1 auto, 0..100 operator command
    HV_FaultPos = r.pvr("HV_FaultPos", 30, "%")
    CHW_T = r.pvr("CHW_T", 15, "degC")                 # chilled water flow temperature of the cooling radiator
    q = {n: r.pvr(n, v) for n, v in Q.items()}
    PIR_Delay = r.pvr("PIR_Delay", 900, "s")
    CO2_Alm_D = r.pvr("CO2_Alm_Delay", 600, "s")
    Temp_Alm_D = r.pvr("Temp_Alm_Delay", 900, "s")
    Flow_Alm_D = r.pvr("Flow_Alm_Delay", 300, "s")
    Sens_Alm_D = r.pvr("Sens_Alm_Delay", 30, "s")      # sensor and link fault alarms
    Mode_Hold = r.pvr("Mode_Hold", 3600, "s")          # temperature deviation alarm held off after a mode change
    Flat_T = r.pvr("Flat_Time", 28800, "s")            # occupied time without a move -> maintenance warning only
    Flat_Band = {"T": r.pvr("Flat_Band_T", 0.1, "degC"), "RH": r.pvr("Flat_Band_RH", 0.1, "%Rh"),
                 "CO2": r.pvr("Flat_Band_CO2", 1, "ppm")}   # one sensor resolution
    P_Min = r.pvr("P_Duct_Min", 30, "Pa")
    Rogue_T = r.pvr("Rogue_Time", 1800, "s")           # damper above 95 % this long with its airflow alarm: rogue              # airflow alarm only above this duct pressure
    Ti = r.pvr("Ti", 300, "s"); G = r.pvr("Gain", 20)  # temperature PI: 5 K band, 300 s
    Latch_Reset = r.pvb("Latch_Reset", 0)              # clears the both-valves-open latch (test)
    Change_Wait = r.pvr("Change_Wait", WAIT_MAX, "s")  # wait between heating and cooling; per room, rooms.json: time constant of the room / 10
    five = r.blk("OpR", "", [5], module=C, public=False)
    # --- occupancy mode, override as an enumeration with expiry ----------------------------------------------
    Occ = r.off_delay(PIR, PIR_Delay, "Occ", C)
    auto = r.xr("s?1:(t?2:3)", {"s": Occ, "t": Sched}, "Mode_Auto", C)
    ovr_ok = r.xb("(A=1)|(A=2)|(A=3)", {"A": Mode_Ovr}, "Ovr_Valid", C)
    oprev = r.blk("DELR", "", [0], module=C, public=False)
    ochg = r.xb("A!=B", {"A": Mode_Ovr, "B": oprev}); r.p.wire(Mode_Ovr, oprev)
    tprev = r.blk("DELR", "", [0], module=C, public=False)
    ot = r.xr("(!s)|t?0:B+C", {"s": ovr_ok, "t": ochg, "B": tprev, "C": r.tcyc(C)}, "Ovr_T", C, "s")
    r.p.wire(ot, tprev)
    ovr = r.xb("s&((B<0.5)|(A<B))", {"s": ovr_ok, "A": ot, "B": Ovr_Time}, "Ovr_Active", C)
    Mode = r.xr("s?A:B", {"s": ovr, "A": Mode_Ovr, "B": auto}, "Mode", C)
    in_use = r.xb("M<2.5", {"M": Mode}, "In_Use", C)
    r.xb("M<1.5", {"M": Mode}, "Mode_Occ", C)              # the AHU request of this room
    # --- sensor checks: a FAULT only from a bad status, out of range or not-a-number (debounced
    #     5 s); a flat line is a maintenance WARNING (no safe position, still counted), judged while occupied
    occd = r.xb("M<1.5", {"M": Mode}, "", C)
    def flat(x, thr, name, raw):
        """Reference held while the value stays within thr of it; the timer counts while it does and the room is
        occupied and the sensor delivers good values (a silent one is a fault, no flat line); warning at Flat_Time. A move of thr or more takes a new reference and clears it."""
        ref = r.blk("DELR", "", [-999], module=C, public=False)
        moved = r.xb("ABS(A-B)>=C", {"A": x, "B": ref, "C": thr})
        nref = r.xr("s?A:B", {"s": moved, "A": x, "B": ref}); r.p.wire(nref, ref)
        tp = r.blk("DELR", "", [0], module=C, public=False)
        t = r.xr("s?0:(u&!v?(B<=D?B+C:B):B)", {"s": moved, "u": occd, "v": raw, "B": tp, "C": r.tcyc(C), "D": Flat_T},
                 f"{name}_Flat_T", C, "s")
        r.p.wire(t, tp)
        return r.xb("A>=B", {"A": t, "B": Flat_T}, f"{name}_Flat", C)
    # ranges exclude 0: an input reads 0 before its binding is live (bench: after a server restart every room read
    # T = 0 degC, a loop error of 19 K, and the heating valve went to 100 % in the first minute)
    rng = {"T": r.xb("!((A>=5)&(A<=50))", {"A": T}, "T_Range", C), "RH": r.xb("!((A>=1)&(A<=100))", {"A": RHv}, "RH_Range", C),
           "CO2": r.xb("!((A>=200)&(A<=5000))", {"A": CO2}, "CO2_Range", C)}
    raw, bad, warn = {}, {}, []
    for n, x in (("T", T), ("RH", RHv), ("CO2", CO2)):
        raw[n] = r.xb("s|t", {"s": rng[n], "t": St[n]}, f"{n}_Raw_Bad", C)    # NaN fails every comparison
        if n == "T":
            # Faulty until three readings in a row are good: the valve loops start from the middle one of them (below), and nothing from before
            # the fault may take part in it.
            np_ = r.blk("DELR", "", [0], module=C, public=False)
            tn = r.xr("s?0:(A<3?A+1:3)", {"s": raw[n], "A": np_}, "T_Good_N", C); r.p.wire(tn, np_)
            T_Three = r.xb("A>=3", {"A": tn}, "", C)
            late, bp = r.on_delay(raw[n], five, "T_Bad_Late", C), r.blk("DELB", "", [0], module=C, public=False)
            bad[n] = r.xb("s|(p&!t)", {"s": late, "p": bp, "t": T_Three}, "T_Bad", C); r.p.wire(bad[n], bp)
        else:
            bad[n] = r.on_delay(raw[n], five, f"{n}_Bad", C)
        r.xb("!(s|t)", {"s": bad[n], "t": raw[n]}, f"{n}_OK", C)            # counts in the floor aggregates
        warn.append(flat(x, Flat_Band[n], n, raw[n]))
    r.xb("a|b|c", {"a": warn[0], "b": warn[1], "c": warn[2]}, "Flat_Warn", C)
    T_Bad, RH_Bad, CO2_Bad = bad["T"], bad["RH"], bad["CO2"]
    # --- inputs over a link that are not room sensors: out of range or not-a-number for 5 s
    #     = bad, and a bad one never counts as a plausible value: P_Duct bad keeps the airflow alarm inhibited
    #     (no judgement possible) and raises the link alarm; Flow / Damper bad: no airflow or pinned-damper
    #     judgement, the room is left out of the reset as a rogue zone; T_Sup bad: shown, link alarm.
    lk = {}
    for n, x, lo, hi in (("Flow", Flow, 0, 2000), ("Damper", Damper, 0, 100), ("T_Sup", T_Sup, 0, 60),
                         ("P_Duct", P_Duct, 0, 1000)):
        lk[n] = r.on_delay(r.xb(f"!((A>={lo})&(A<={hi}))", {"A": x}, f"{n}_Range", C), five, f"{n}_Bad", C)
    Link_Bad = r.xb("a|b|c|d", {"a": lk["Flow"], "b": lk["Damper"], "c": lk["T_Sup"], "d": lk["P_Duct"]}, "Link_Bad", C)
    Sens_Bad = r.xb("s|t|u", {"s": T_Bad, "t": RH_Bad, "u": CO2_Bad}, "Sensor_Bad", C)
    # the loops see the last good temperature (the middle one of the last three, below) from the first moment a reading is out of range
    tg_prev = r.blk("DELR", "", [20], module=C, public=False)
    T_Good = r.xr("s|t?B:A", {"s": raw["T"], "t": T_Bad, "A": T, "B": tg_prev}, "T_Good", C, "degC")
    # --- set values -----------------------------------------------------------------------------------------
    Off = r.blk("LIMIT", "", [-3, 3], [(0, Offset)], module=C, public=False)
    Hb = r.xr("M<1.5?A:(M<2.5?B:C)", {"M": Mode, "A": sp["H_Occ"], "B": sp["H_Stby"], "C": sp["H_Unocc"]}, "", C)
    Cb = r.xr("M<1.5?A:(M<2.5?B:C)", {"M": Mode, "A": sp["C_Occ"], "B": sp["C_Stby"], "C": sp["C_Unocc"]}, "", C)
    Hsp = r.xr("M<2.5?A+B:A", {"M": Mode, "A": Hb, "B": Off}, "H_SP", C, "degC")
    C0 = r.xr("M<2.5?A+B:A", {"M": Mode, "A": Cb, "B": Off}, "", C)
    Csp = r.xr("B>(A+1)?B:A+1", {"A": Hsp, "B": C0}, "C_SP", C, "degC")
    # --- condensation guard: dew point (Magnus) within 2 K of the chilled water, 0.5 K hysteresis, 60 s on and
    #     off; ON (cooling shut) while temperature or RH is faulted: fails to the safe side
    gam = r.xr("LN((B<1?1:B)/100)+17.62*A/(243.12+A)", {"A": T, "B": RHv}, "", C)
    dew = r.xr("243.12*A/(17.62-A)", {"A": gam}, "Dew_Point", C, "degC")
    cprev = r.blk("DELB", "", [0], module=C, public=False)
    near = r.xb("(A>(B-2))|(p&(A>(B-2.5)))", {"A": dew, "B": CHW_T, "p": cprev}, "Dew_Near", C)
    r.p.wire(near, cprev)
    sixty = r.blk("OpR", "", [60], module=C, public=False)
    on = r.on_delay(near, sixty, "Dew_On", C)
    off_ = r.on_delay(r.xb("!s", {"s": near}), sixty, "Dew_Off", C)
    gprev = r.blk("DELB", "", [0], module=C, public=False)
    guard = r.xb("(s|(p&!t))", {"s": on, "p": gprev, "t": off_}, "Dew_Guard", C)
    r.p.wire(guard, gprev)
    cond = r.xb("s|t|u", {"s": guard, "t": T_Bad, "u": RH_Bad}, "Cond_Risk", C)
    # --- temperature sequence -------------------------------------------------------------------------------
    # Two PI, u = G*e + I, clamped 0..100, each with an integral of its own (Heat_I, Cool_I), apart from the valve.
    # Only a NAMED cause makes the integral follow the valve (I = valve - G*e, so the loop starts from what the valve really got):
    # manual, sensor fault, for cooling also the condensation guard and a heating valve open for longer than the changeover wait. A limit,
    # the release rule, the opening rate and the changeover wait act on the valve and leave the integral alone: an earlier form that
    # started each cycle from the final valve command lost it to every one of them (README, "The valve loops").
    # The start does not hang on one reading (loop_starts.py): its error is that of the middle one of the last three temperatures, and the loop
    # waits, with its valve where it stands, until three in a row were good. In the cycle of the start the valve stays where it stands.
    # An integral time of 0 or less, or not a number, stops the integral (X/0 = X on a server: 0 gave the fastest one).
    # Integral: upwards by G*e*dt/Ti while the output is below 100 %, downwards to 0, also while the valve is shut, so a long
    # warm spell empties it. While it is shut more than 1 K too much counts as 1 K: a short wrong reading takes little away. Not a PIDA: on the bench a PIDA whose TSg carried the final command
    # of the cycle before flickered between 0 and ~78 % in a no-demand state (results/spike.txt, run 3).
    hvp = r.blk("DELR", "", [0], module=C, public=False)          # final valve commands of the cycle before
    cvp = r.blk("DELR", "", [0], module=C, public=False)
    # Start hold: for the first 20 s after a deploy / restart both automatic valves stay shut (no fault position,
    # no step): the inputs' bindings come alive in that time. The integrals start from 0 when it ends.
    up_p = r.blk("DELR", "", [0], module=C, public=False)
    up = r.xr("A<99999?A+B:A", {"A": up_p, "B": r.tcyc(C)}, "Up_T", C, "s"); r.p.wire(up, up_p)
    hman = r.xb("A>=0", {"A": HV_Man}, "", C); cman = r.xb("A>=0", {"A": CV_Man}, "", C)
    # Changeover: "recently open" = open now or within the last Change_Wait seconds (model valve: 60 s lag). A SHUT automatic valve waits for the other
    # one; an open one is never shut by it. Heating does not wait for a cooling valve in manual (frost side).
    # A value outside 30 .. 120 s, or not a number, counts as 120 s: a client that writes 0, -1 or 1E9 neither takes the protection against a
    # short wrong reading away nor keeps the other valve shut for good. Written so that not-a-number fails the comparison.
    wait_t = r.xr(f"(A>={WAIT_MIN})&(A<={WAIT_MAX})?A:{WAIT_MAX}", {"A": Change_Wait}, "Wait_Used", C, "s")
    h_rec = r.off_delay(r.xb("A>0.5", {"A": hvp}), wait_t, "HV_Recent", C)
    c_rec = r.off_delay(r.xb("A>0.5", {"A": cvp}), wait_t, "CV_Recent", C)
    h_wait = r.xb("s&!m&(A<=0.5)", {"s": c_rec, "m": cman, "A": hvp}, "Heat_Wait", C)
    c_wait = r.xb("s&(A<=0.5)", {"s": h_rec, "A": cvp}, "Cool_Wait", C)
    blocked = r.on_delay(r.xb("A>0.5", {"A": hvp}), wait_t, "Cool_Blocked", C)
    pis, pis_e = [], []
    t1, t2 = (r.blk("DELR", "", [20], module=C, public=False) for _ in range(2)); r.p.wire(T, t1); r.p.wire(t1, t2)
    T_Mid = r.xr("A>B?(B>C?B:(A>C?C:A)):(A>C?A:(B>C?C:B))", {"A": T, "B": t1, "C": t2}, "T_Mid", C, "degC")
    # held for a loss: the middle one too, or a wrong reading right before the loss would stay for its whole length
    r.p.wire(r.xr("t?M:A", {"A": T_Good, "M": T_Mid, "t": T_Three}, "", C), tg_prev)
    part = r.xr("B>0?A/B:0", {"A": r.tcyc(C), "B": Ti}, "", C)
    for name, sp_, mv_, vp, cause, wait in (
            ("Heat", Hsp, T_Good, hvp, r.xb("m|t", {"m": hman, "t": T_Bad}), h_wait),
            ("Cool", T_Good, Csp, cvp, r.xb("m|g|b", {"m": cman, "g": cond, "b": blocked}), c_wait)):   # cooling: e = T - C_SP
        e = r.xr("A-B", {"A": sp_, "B": mv_}, f"{name}_E", C, "K"); pis_e.append(e)
        # the cause of the cycle before: in the cycle in which it ends the integral is set once more, with the live reading
        kp = r.blk("DELB", "", [0], module=C, public=False)
        cause = r.xb("s|(p&!t)", {"s": cause, "p": kp, "t": T_Three}, "", C); r.p.wire(cause, kp)
        em = r.xr("A-B", {"A": sp_, "B": T_Mid} if name == "Heat" else {"A": T_Mid, "B": mv_}, "", C)
        ip = r.blk("DELR", "", [0], module=C, public=False)
        ei = r.xr("(V<=0)&(B<0-1)?0-1:B", {"V": vp, "B": e}, "", C)      # shut valve: more than 1 K too much counts as 1 K
        i1 = r.xr("(B>0)&(D*B+A>=100)?A:A+D*B*F", {"A": ip, "B": ei, "D": G, "F": part}, "", C)
        i2 = r.xr("U<20?0:(k|s?V-D*B:A)", {"U": up, "k": kp, "s": cause, "V": vp, "D": G, "B": em, "A": i1}, "", C)
        i_ = r.xr("A<0?0:(A>100?100:A)", {"A": i2}, f"{name}_I", C, "%")
        r.p.wire(i_, ip)
        u = r.xr("(U>=20)&(k|s)?V:D*B+A", {"U": up, "k": kp, "s": cause, "V": vp, "A": i_, "B": e, "D": G}, "", C)
        u = r.xr("A<0?0:(A>100?100:A)", {"A": u}, f"{name}_PI", C, "%")
        # Release rule: an automatic valve whose loop has no demand (room 0.3 K past its set value for RELEASE_T) closes. Without the
        # time a fast room swings for good: every overshoot shuts the valve (300 s and 150 s room, 0 and 120 s: swings; 300 s: settles).
        # It opens again, after this or anything else, by at most OPEN_RATE % per second: a valve may step closed, never open.
        # Judged on the middle one of three readings: one wrong reading began the 10 min anew, and a heating valve that was to close stayed open.
        # While there are not yet three good ones it stays as judged before.
        esp = r.blk("DELR", "", [0], module=C, public=False)
        es = r.xr("t?A:B", {"A": em, "B": esp, "t": T_Three}, "", C); r.p.wire(es, esp)
        rel = r.on_delay(r.xb("A<0-0.3", {"A": es}, "", C), r.blk("OpR", "", [RELEASE_T], module=C, public=False), f"{name}_Release", C)
        w = r.xr("s|w?0:A", {"A": u, "s": rel, "w": wait}, "", C)
        pis.append(r.xr(f"A>(V+{OPEN_RATE}*F)?V+{OPEN_RATE}*F:A", {"A": w, "V": vp, "F": r.tcyc(C)}, f"{name}_Auto", C, "%"))
    hpid, cpid = pis
    hreq = r.xr("B>=0?B:(U<20?0:(s?C:A))", {"A": hpid, "B": HV_Man, "s": T_Bad, "C": HV_FaultPos, "U": up}, "HV_Req", C, "%")
    creq = r.xr("B>=0?B:(U<20?0:(s?0:A))", {"A": cpid, "B": CV_Man, "s": T_Bad, "U": up}, "CV_Req", C, "%")
    HV = r.xr("A<0?0:(A>100?100:A)", {"A": hreq}, "HV_Cmd", C, "%")
    CV = r.xr("(A>0.5)|s|(B<0)?0:(B>100?100:B)", {"A": HV, "s": cond, "B": creq}, "CV_Cmd", C, "%")
    r.p.wire(HV, hvp); r.p.wire(CV, cvp)
    # first minute after a deploy / restart, recorded by the program itself: time since start,
    # the largest valve commands and the largest loop errors in that minute. Shut for 20 s, then at most OPEN_RATE:
    # HV max <= 40 s * OPEN_RATE, and <= Gain * E max * (1 + 40 / Ti).
    for nm, src in (("Start_HV", HV), ("Start_CV", CV), ("Start_E", r.xr("A>B?A:B", {"A": pis_e[0], "B": pis_e[1]}))):
        mp = r.blk("DELR", "", [-999], module=C, public=False)
        mx = r.xr("U<=60?(A>B?A:B):B", {"U": up, "A": src, "B": mp}, f"{nm}_Max", C); r.p.wire(mx, mp)
    # Interlock mark: the cooling side WANTS (operator's manual value open, or in auto the room above its cooling
    # set value with a good reading) and is not allowed (heating open or the guard). Not from CV_Req: a blocked loop
    # follows its valve down to 0, so a mark taken from it would fade while still blocked.
    cwant = r.xb("(M>0.5)|((M<0)&(D>E)&!t)", {"M": CV_Man, "D": T_Good, "E": Csp, "t": T_Bad}, "Cool_Want", C)
    # the dew guard counts only while T and RH are good: a fault-held guard is the fault state, not an interlock
    r.xb("w&((A>0.5)|(g&!f))", {"w": cwant, "A": HV, "g": guard, "f": r.xb("s|t", {"s": T_Bad, "t": RH_Bad})},
         "Interlock", C)
    # condensation ALARM: only while the real guard holds back a wanted cooling; the guard
    # alone is an indication (Cond_Risk), a guard held by a T / RH fault is covered by the sensor-fault alarm
    cond_alm = r.xb("g&w&!f", {"g": guard, "w": cwant, "f": r.xb("s|t", {"s": T_Bad, "t": RH_Bad})}, "Cond_Alarm", C)
    lprev = r.blk("DELB", "", [0], module=C, public=False)
    both = r.xb("(p|((A>0.5)&(B>0.5)))&!s", {"p": lprev, "A": HV, "B": CV, "s": Latch_Reset}, "Both_Open_Latch", C)
    r.p.wire(both, lprev)
    r.xb("(A>=0)|(B>=0)", {"A": HV_Man, "B": CV_Man}, "Valve_Manual", C)
    # --- airflow: largest demand between the mode minimum and the room maximum --------------------------------
    Qmin = r.xr("M<1.5?A:(M<2.5?B:C)", {"M": Mode, "A": q["Q_Occ"], "B": q["Q_Stby"], "C": q["Q_Unocc"]}, "Q_Min", K)
    lim = r.xr("B>(A+50)?B:A+50", {"A": CO2_SP, "B": CO2_Lim}, "CO2_Lim_Used", K, "ppm")   # never a flat ramp
    fb = r.xr("M<1.5?0.5:0", {"M": Mode}, "", K)                  # fixed demand of a faulted sensor
    f_co2 = r.xr("s?D:(A-B)/(C-B)", {"s": CO2_Bad, "D": fb, "A": CO2, "B": CO2_SP, "C": lim}, "F_CO2", K)
    f_cool = r.xr("(A-80)/20", {"A": CV}, "F_Cool", K)
    f_rh = r.xr("s?D:(A-B)/10", {"s": RH_Bad, "D": fb, "A": RHv, "B": RH_Lim}, "F_RH", K)
    fmax = r.xr("A>B?(A>C?A:C):(B>C?B:C)", {"A": f_co2, "B": f_cool, "C": f_rh}, "", K)
    frac = r.blk("LIMIT", "Demand", [0, 1], [(0, fmax)], module=K, public=True)
    qmx = r.xr("B>A?B:A", {"A": Qmin, "B": q["Q_Max"]}, "", K)
    VAV = r.xr("A+(B-A)*C", {"A": Qmin, "B": qmx, "C": frac}, "VAV_Cmd", K)
    r.xr("A<(B-0.5)?0:(A>(C+0.5)?2:1)", {"A": T_Good, "B": Hsp, "C": Csp}, "Comfort", C)
    # --- alarms ------------------------------------------------------------------------------------------------
    hprev = r.blk("DELB", "", [0], module=A, public=False)
    hi = r.xb("(!s)&((A>1200)|(p&(A>1150)))", {"s": CO2_Bad, "A": CO2, "p": hprev}, "CO2_Above", A)
    r.p.wire(hi, hprev)
    co2_hi = r.on_delay(hi, CO2_Alm_D, "CO2_High", A)
    mprev = r.blk("DELR", "", [0], module=A, public=False); r.p.wire(Mode, mprev)
    mt_prev = r.blk("DELR", "", [99999], module=A, public=False)
    mt = r.xr("A!=B?0:(D<=E?D+C:D)", {"A": Mode, "B": mprev, "C": r.tcyc(A), "D": mt_prev, "E": Mode_Hold},
              "Since_Mode", A, "s")
    r.p.wire(mt, mt_prev)
    tcond = r.xb("((A<(B-2))|(A>(C+2)))&(M<2.5)&!s&(D>=E)",
                 {"A": T, "B": Hsp, "C": Csp, "M": Mode, "s": T_Bad, "D": mt, "E": Mode_Hold})
    t_dev = r.on_delay(tcond, Temp_Alm_D, "Temp_Dev", A)
    s_bad = r.on_delay(Sens_Bad, Sens_Alm_D, "Sens_Fault", A)
    ahu_ok = r.on_delay(r.xb("s&!t&(A>=B)", {"s": AHU_Run, "t": lk["P_Duct"], "A": P_Duct, "B": P_Min}),
                        r.blk("OpR", "", [300], module=A, public=False), "AHU_Settled", A)
    fcond = r.xb("s&!t&(ABS(A-B)>(B*0.2>10?B*0.2:10))", {"s": ahu_ok, "t": lk["Flow"], "A": Flow, "B": VAV})
    v_dev = r.on_delay(fcond, Flow_Alm_D, "Flow_Dev", A)
    d95 = r.on_delay(r.xb("(A>95)&!t", {"A": Damper, "t": lk["Damper"]}), Rogue_T, "Damper_Pinned", A)
    r.xb("(s&t)|u|v|w", {"s": d95, "t": v_dev, "u": Sens_Bad, "v": lk["Flow"], "w": lk["Damper"]}, "Rogue", A)
    l_bad = r.on_delay(Link_Bad, Sens_Alm_D, "Link_Fault", A)
    for nm, src, text, prio in (("Alm_CO2", co2_hi, "CO2 high", 2), ("Alm_Temp", t_dev, "Room temperature deviation", 2),
                                ("Alm_Sensor", s_bad, "Room sensor fault", 1), ("Alm_VAV", v_dev, "Airflow deviation", 1),
                                ("Alm_HV", HV_Fault, "Heating valve fault", 1), ("Alm_CV", CV_Fault, "Cooling valve fault", 1),
                                ("Alm_Cond", cond_alm, "Condensation guard holds the cooling back", 2),
                                ("Alm_Link", l_bad, "Room input link fault (airflow, damper, supply air, duct pressure)", 1)):
        r.p.alarm(nm, src, text, delay_on=0, priority=prio, module=A)
    r.xb("a|b|c|d|e|f|g|h", {"a": co2_hi, "b": t_dev, "c": s_bad, "d": v_dev, "e": HV_Fault, "f": CV_Fault,
                             "g": cond_alm, "h": l_bad},
         "Any_Alarm", A)
    r.ro("VAV_SP", VAV); r.ro("HV", HV, "%"); r.ro("CV", CV, "%")
    return r


def sim():
    s = P("RoomSim")
    M, I = "Model", "Inputs"
    VAV_SP, HV, CV = s.ri("VAV_SP"), s.ri("HV", "%"), s.ri("CV", "%")
    T_Sup, P_Duct = s.ri("T_Sup", "degC"), s.ri("P_Duct", "Pa")
    OT, RH_Base, CO2_Out = s.ri("OT", "degC"), s.ri("RH_Base", "%Rh"), s.ri("CO2_Out", "ppm")
    Area, Qmax = s.pvr("Area", 24, "", "Room"), s.pvr("Q_Max", 96, "", "Room")
    People = s.pvr("People", 0, "", "Test")
    Gain_W, RH_Add = s.pvr("Gain_W", 0, "", "Test"), s.pvr("RH_Add", 0, "%Rh", "Test")
    T_Broken, VAV_Fail = s.pvb("T_Broken", 0, "Test"), s.pvb("VAV_Fail", 0, "Test")
    Freeze = s.pvb("Freeze", 0, "Test")                 # sensor outputs held: a flat line
    for n in ("T", "RH", "CO2"):                        # a bad / stale status from the source, per sensor
        s.xb("s", {"s": s.pvb(f"{n}_StBad", 0, "Test")}, f"{n}_St", M)
    Spike = s.pvb("Spike", 0, "Test")                   # temperature reads -40 while on (a short spike)
    # sensor noise: a slow dither, as a live sensor always moves a little (T 0.1 K, RH 0.5 %, CO2 5 ppm)
    clk = s.blk("DELR", "", [0], module=M, public=False)
    ph = s.xr("B+C", {"B": clk, "C": s.tcyc(M)}, "", M); s.p.wire(ph, clk)
    dith = s.xr("SIN(A*0.0105)", {"A": ph}, "Dither", M)
    hv = s.lag(HV, 60, 0, "HV_Pos", M, "%")
    cv = s.lag(CV, 60, 0, "CV_Pos", M, "%")
    # VAV box: a fully open damper passes 1.25 Q_Max at 80 Pa, square root of the duct pressure
    qfull = s.xr("1.25*A*SQRT((B>0?B:0)/80)", {"A": Qmax, "B": P_Duct}, "Q_Full", M)
    # Link_Broken: damper feedback and airflow read out of range (-1), the way a dead link that brings no value
    # must look to the room program
    Link_Broken = s.pvb("Link_Broken", 0, "Test")
    dmp = s.xr("B>1?(A/B*100<100?A/B*100:100):(A>0?100:0)", {"A": VAV_SP, "B": qfull}, "Damper_Pos", M, "%")
    s.xr("f?-1:A", {"f": Link_Broken, "A": dmp}, "Damper", M, "%")
    qt = s.xr("f?0:(A<B?A:B)", {"f": VAV_Fail, "A": VAV_SP, "B": qfull}, "", M)
    flow = s.lag(qt, 20, 0, "Flow_Q", M, lo=0)
    s.xr("f?-1:A", {"f": Link_Broken, "A": flow}, "Flow", M)
    # heat balance per m2: UA 2 W/K, people 100 W, light 10 W/m2 while in, radiator 60, cooling 80 W/m2 at 100 %
    ua = s.xr("2*A", {"A": Area}, "", M)
    gains = s.xr("100*A+(A>0.5?10*B:0)+C", {"A": People, "B": Area, "C": Gain_W}, "Gains", M)
    q_hc = s.xr("(60*B-80*C)*A/100", {"A": Area, "B": hv, "C": cv}, "", M)
    t_ss = s.xr("(A*B+1.2*C*D+E+F)/(A+1.2*C)", {"A": ua, "B": OT, "C": flow, "D": T_Sup, "E": gains, "F": q_hc},
                "T_Target", M)
    t_room = s.lag(t_ss, 300, 20, "T_Room", M, "degC", lo=10)
    hold = lambda x, name, unit, amp: _held(s, Freeze, s.xr(f"A+{amp}*B", {"A": x, "B": dith}, "", M), name, M, unit)
    t_n = hold(t_room, "T_Sensor", "degC", 0.1)
    s.xr("f|g?-40:A", {"f": T_Broken, "g": Spike, "A": t_n}, "T", M, "degC")
    co2_ss = s.xr("A+5200*B/(C+2)", {"A": CO2_Out, "B": People, "C": flow}, "", M)
    hold(s.lag(co2_ss, 300, 420, "CO2_Room", M, "ppm", lo=400), "CO2", "ppm", 5)
    rh_ss = s.xr("A+74*B/(C+5)+D", {"A": RH_Base, "B": People, "C": flow, "D": RH_Add}, "", M)
    # moisture CONTENT: rh_ss is the RH the room's moisture would give at 20 degC; the
    # room's RH follows from it and the room temperature (Magnus ratio of saturation pressures), so a room that
    # warms keeps its dew point and its RH falls
    rh20 = s.lag(rh_ss, 300, 35, "RH_20", M, "%Rh", lo=5)
    rh_t = s.xr("A*EXP(1.3393-17.62*B/(243.12+B))", {"A": rh20, "B": t_room}, "RH_Room", M, "%Rh")
    hold(rh_t, "RH", "%Rh", 0.5)
    s.xb("A>0.5", {"A": People}, "PIR", M)
    return s


def _held(s, frz, x, name, module, unit):
    """Sensor output that keeps its last value while `frz` is on."""
    prev = s.blk("DELR", "", [0], module=module, public=False)
    y = s.xr("f?B:A", {"f": frz, "A": x, "B": prev}, name, module, unit)
    s.p.wire(y, prev)
    return y


def public(prog):
    out = {}
    for b in prog.p.all_blocks():
        if b.public and b.name and b.typ not in ("ALARM",):
            out[b.full_name.replace("\\", "/")] = b.typ
    return out


if __name__ == "__main__":
    r, s = room(), sim()
    r.save(os.path.join(HERE, "Room.aut")); s.save(os.path.join(HERE, "RoomSim.aut"))
    io = {"Room": public(r), "RoomSim": public(s)}
    json.dump(io, open(os.path.join(HERE, "room_io.json"), "w"), indent=1)
    print(f"Room.aut {len(list(r.p.all_blocks()))} blocks, RoomSim.aut {len(list(s.p.all_blocks()))} blocks")
