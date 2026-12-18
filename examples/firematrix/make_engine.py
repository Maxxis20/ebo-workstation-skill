#!/usr/bin/env python3
"""make_engine.py - the generic cause-and-effect engine, written from the data files only.

    Cause.aut    ONE program for all causes (rows): per zone the supervised line input (0 normal, 1 alarm, 2 open
                 circuit, 3 short circuit), latching until the panel reset AND the input normal, line fault rows
                 (safe cells only), bus heartbeat, first zone in alarm with its time, firefighter switches, the fire
                 drill, the staged restart after a reset, the inhibit for the damper test, alarms.
                 Per zone it publishes ONE number, Zones/S<k> = kind x 100000 + seconds since the cause
                 (kind 1 alarm or drill, 2 line fault; 0 = row not active).
    Effect.aut   ONE program type for every effect (column): a copy per entry of effects.json. Its column of
                 matrix.csv is held in operator values Matrix/Cell_<k> (code + 10 x delay, code 1 = to the safe
                 de-energised side, 2 = energise; 0 = '-') and Matrix/FF_<k> (firefighter cell: 1 'AHU off' drives
                 it safe, 2 'extract on' energises it, 3 'extract on' drives it safe). The merge rule, normal
                 command, feedback times, prerequisites and restart step are operator values too. Nothing in the
                 logic names a zone or an effect: editing a cell changes values only (test T9 checks the files).
    DTest.aut    periodic / operator damper test sequencer: one damper at a time, AHUs at night speed, abort on duct
                 pressure or a real alarm, skipped while anything is active.
    engine_io.json  public signals.

Zone slots k = 1..N in the order of zones.json (N <= 9: the "first" merge packs the slot into one digit).
"""
import json, os, sys
from firelib import P, HERE, load, public, num, CAP

ZONES = load("zones.json")["zones"]
EFF = load("effects.json")
DAMPERS = load("dampers.json")["dampers"]
SITE = EFF["site"]
N = len(ZONES)
SC = SITE["zone_state_scale"]                       # 100000
NPATH = max([len(e.get("prereq", {}).get("path", [])) for e in EFF["effects"]] + [1])
STEPS = EFF["restart"]
assert N <= 9, "first merge packs the zone slot in one digit"
assert SITE["time_cap_s"] < SC


def effect():
    e = P("EFFECT")
    I, M, S, X, O = "Inputs", "Matrix", "Set", "Engine", "Out"
    s_in = [e.ri(f"S{k}", I) for k in range(1, N + 1)]
    ff_in, drill, rst = e.ri("FF", I), e.ri("Drill", I), e.ri("Rst", I)
    fb, pre_fb = e.ri("Fb", I), e.ri("Pre_Fb", I)
    paths = [e.ri(f"P{j}", I) for j in range(1, NPATH + 1)]
    cells = [e.pvi(f"Cell_{k}", 0, M) for k in range(1, N + 1)]
    ffc = [e.pvi(f"FF_{k}", 0, M) for k in range(1, N + 1)]
    m_first, normal, d_live = e.pvb("Merge_First", 0, S), e.pvb("Normal", 0, S), e.pvb("Drill_Live", 0, S)
    fb_on, fb_off = e.pvr("Fb_On_T", 15, S, "s"), e.pvr("Fb_Off_T", 20, S, "s")
    rd_t, p_use, p_t = e.pvr("Rundown_T", 0, S, "s"), e.pvb("Path_Use", 0, S), e.pvr("Path_T", 60, S, "s")
    group = e.pvi("Group", 6, S)

    # --- cells of the active rows ----------------------------------------------------------------------------
    cz, kz, gz = [], [], []
    for k in range(1, N + 1):
        A, B = s_in[k - 1], cells[k - 1]
        ef = e.xi(f"A<1?0:(INT(A/{SC})=2&B-INT(B/10)*10=2?0:B-INT(B/10)*10)", {"A": A, "B": B}, "", X)     # line fault: safe cells
        c = e.xi(f"C=0?0:(A%{SC}>=INT(B/10)?C:C+3)", {"A": A, "B": B, "C": ef}, f"C{k}", X)  # 1/2 due, 4/5 waiting
        cz.append(c)
        kz.append(e.xr(f"A>0?(B%{SC})*100+{(10 - k) * 10}+A:(0-1)", {"A": c, "B": A}, "", X))
        d = e.xi(f"INT(A/{4 ** (k - 1)})%4", {"A": ff_in}, "", X)
        gz.append(e.xi("B=1&(A=1|A=3)?1:(A>1?(B=2?2:(B=3?1:0)):0)", {"A": d, "B": ffc[k - 1]}, f"G{k}", X))
    any1 = e.any_of(cz, "=1", X, "Any_Safe")
    any2 = e.any_of(cz, "=2", X, "Any_Energise")
    anyw = e.any_of(cz, ">=4", X, "Any_Wait")
    wmax = e.tree(kz, "max", X)
    wc = e.xi("A<0?0:A%10", {"A": wmax}, "First_Code", X)
    r = e.xi("m?(A<3?A:0):(p?1:(q?2:0))", {"A": wc, "m": m_first, "p": any1, "q": any2}, "Shown", O)
    waiting = e.xb("m?(A>=4):(p&B=0)", {"A": wc, "B": r, "m": m_first, "p": anyw}, "Waiting", O)
    f1, f2 = e.any_of(gz, "=1", X), e.any_of(gz, "=2", X)
    ovr = e.xi("p?1:(q?2:0)", {"p": f1, "q": f2}, "FF_Code", X)

    # --- sources: firefighter > matrix > live drill > normal ---------------------------------------------------
    mx = e.xi("A>0?0:B", {"A": drill, "B": r}, "Mx_Code", X)
    dr = e.xi("A=2&u?B:0", {"A": drill, "B": r, "u": d_live}, "Dr_Code", X)
    w = e.xi("A>0?A:(B>0?B:C)", {"A": ovr, "B": mx, "C": dr}, "Want_Code", X)
    src = e.xi("A>0?3:(B>0?2:(C>0?1:0))", {"A": ovr, "B": mx, "C": dr}, "Source", O)
    want = e.xb("A=0?n:(A=2)", {"A": w, "n": normal}, "", X)
    hold = e.xb("A>=1&A<B", {"A": rst, "B": group}, "Held", O)
    c_prev = e.blk("DELB", "", [0], module=X, public=False)
    want_h = e.xb("h?p:w", {"h": hold, "p": c_prev, "w": want}, "Want", X)
    t_req = e.timer(e.xb("!w&p", {"w": want_h, "p": c_prev}, "", X), "", X, public=False)
    not_rd = e.xb("A>0&B>=0.5&C<A", {"A": rd_t, "B": pre_fb, "C": t_req}, "Rundown_Wait", X)
    L = "ABCDEFGH"[:NPATH]
    p_ok = e.xb(f"!u|(!({'|'.join(c + '=1' for c in L)})&({'|'.join(c + '=2' for c in L)}))",
                dict(list(zip(L, paths)) + [("u", p_use)]), "Path_OK", X)
    cmd = e.xb("w?(p|q):(p&r)", {"w": want_h, "p": c_prev, "q": p_ok, "r": not_rd}, "Cmd", O)
    e.p.wire(cmd, c_prev)

    # --- feedback ------------------------------------------------------------------------------------------------
    act = e.xb("A>0|h", {"A": w, "h": hold}, "Active", O)
    conf = e.xb("u?(A>0.75):(A<0.25)", {"A": fb, "u": cmd}, "", X)
    restart_t = e.xb("s|t", {"s": e.changed(cmd, X, binary=True), "t": e.edge(act, X)}, "", X)
    t_ch = e.since(restart_t, "Cmd_T", X)
    lim = e.xr("u?A:B", {"A": fb_on, "B": fb_off, "u": cmd}, "Fb_Limit", X, "s")
    confe = e.xb("A<=0|p", {"A": lim, "p": conf}, "Confirmed", O)
    failed = e.xb("u&!p&A>0&B>A", {"u": act, "p": conf, "A": lim, "B": t_ch}, "Failed", O)
    e.xi("A>0&u?(p?2:1):0", {"A": w, "u": cmd, "p": confe}, "Path_State", O)
    e.xb("A=B&((u^n)|!p)", {"A": rst, "B": group, "n": normal, "u": cmd, "p": confe}, "Rst_Pend", O)
    st = e.xi("A>0|h?(p?4:(q?3:2)):(w?1:0)", {"A": w, "h": hold, "p": failed, "q": confe, "w": waiting}, "State", O)
    e.xi("A>0?1:0", {"A": drill}, "Drill_Shown", O, public=True)
    # for a damper: the winning source with the gated command, on its own arbiter input (held = matrix)
    lvl = e.xi("A>0?B:(h?2:0)", {"A": w, "B": src, "h": hold}, "", X)
    e.xi("A=3?(u?2:1):0", {"A": lvl, "u": cmd}, "Ovr_Out", O)
    e.xi("A=2?(u?2:1):0", {"A": lvl, "u": cmd}, "Mx_Out", O)
    e.xi("A=1?(u?2:1):0", {"A": lvl, "u": cmd}, "Dr_Out", O)
    # --- what the matrix page shows per cell, ONE number (HMI; nothing in the logic reads it) -----------------
    # Cells/D<k> = disp + 10 x drill + 100 x code + 1000 x delay + 100000 x seconds left (while waiting);
    # disp 0 not active, 1 waiting (delay), 2 commanded, 3 confirmed, 4 failed, 5 due but overruled (another row
    # or the firefighter wins); code 1 safe letter, 2 energise letter, 0 '-'.
    for k in range(1, N + 1):
        ds = e.xi("A=0?0:(A>3?1:(A=B?(C>1?C:2):5))", {"A": cz[k - 1], "B": r, "C": st}, "", "Cells", public=False)
        db = e.xr("B+(F>0?10:0)+100*(D%10)+1000*INT(D/10)", {"B": ds, "D": cells[k - 1], "F": drill}, "", "Cells",
                  public=False)
        e.xr(f"B+(A>3?{SC}*(INT(D/10)-E%{SC}):0)", {"A": cz[k - 1], "B": db, "D": cells[k - 1], "E": s_in[k - 1]},
             f"D{k}", "Cells")
    nopath = e.on_delay(e.xb("w&!p&u", {"w": want_h, "p": cmd, "u": p_use}, "", X), p_t, "Path_Fail", X)
    e.p.alarm("Effect_Failed", failed, "Fire effect failed: commanded but not confirmed in time", priority=1,
              module="Alarms")
    e.p.alarm("Path_Not_Proven", nopath, "Extract path not proven: fan held off", priority=1, module="Alarms")
    return e


def cause(n_eff):
    c = P("CAUSE")
    I, Z, S, F, D, R, X = "Inputs", "Zones", "Set", "FF", "Drill", "Restart", "Panel"
    lines = [c.ri(f"Line_{k}", I) for k in range(1, N + 1)]
    cf, sil, rst_in, hb = c.bi("Common_Fault", I), c.bi("Silenced", I), c.bi("Reset", I), c.ri("HB", I)
    pend = [c.bi(f"Pend_{j}", I) for j in range(1, n_eff + 1)]
    bus, hb_t = c.pvb("Bus", 1 if SITE["bus"]["enabled"] else 0, S), c.pvr("HB_T", SITE["bus"]["heartbeat_lost_s"], S, "s")
    ff_en = c.pvb("Enable", 0, F)
    aoff = [c.pvb(f"AHU_Off_{k}", 0, F) for k in range(1, N + 1)]
    exon = [c.pvb(f"Extract_On_{k}", 0, F) for k in range(1, N + 1)]
    restart = c.pvb("Restart", 0, R)
    rst_min = [c.pvr(f"Min_{s['step']}", s["min_s"], R, "s") for s in STEPS]
    rst_max = c.pvr("Max_T", EFF["restart_max_s"], R, "s")
    d_zone, d_mode = c.pvi("Zone", 0, D), c.pvi("Mode", 1, D)
    d_start, d_stop, d_t = c.pvb("Start", 0, D), c.pvb("Stop", 0, D), c.pvr("Max_T", SITE["drill"]["max_s"], D, "s")

    # panel and line supervision
    hb_lost = c.xb("u&(A>B)", {"u": bus, "A": c.timer(c.xb("!s", {"s": c.changed(hb, X)}, "", X), "", X,
                                                        public=False), "B": hb_t}, "HB_Lost", X)
    rst_e = c.edge(rst_in, X)
    c.xb("s", {"s": sil}, "Silenced", X)                                           # logged only
    c.xb("s", {"s": cf}, "Common_Fault", X)                                        # alarm only, no action
    k_prev = [c.blk("DELR", "", [0], module=Z, public=False) for _ in range(N)]
    bad = c.any_of([c.xb("A>0&(B!=0|h)", {"A": k_prev[i], "B": lines[i], "h": hb_lost}, "", Z) for i in range(N)],
                   None, Z)
    any_prev = c.any_of(k_prev, ">0", Z)
    rst_ok = c.xb("s&!t", {"s": rst_e, "t": bad}, "Reset_OK", X)
    c.pulse_hold(c.xb("s&t&u", {"s": rst_in, "t": bad, "u": any_prev}, "", X), 10, "Reset_Refused", X)
    up_prev = c.blk("DELR", "", [0], module=X, public=False)
    up = c.xr("B<9999999?B+C:B", {"B": up_prev, "C": c.tcyc(X)}, "Up_S", X, "s")     # seconds since program start
    c.p.wire(up, up_prev)
    tod = c.xr("A*3600+B*60+C", {"A": c.blk("HOUR", "", [], module=X, public=False),
                                  "B": c.blk("MINUTE", "", [], module=X, public=False),
                                  "C": c.blk("SECOND", "", [], module=X, public=False)}, "TOD", X, "s")
    ks, ts, lfs = [], [], []
    for k in range(1, N + 1):
        lf = c.xb("A>1|h", {"A": lines[k - 1], "h": hb_lost}, f"LF{k}", Z)
        kk = c.xi("A=1?1:(B>0&!r?B:(f?2:0))", {"A": lines[k - 1], "B": k_prev[k - 1], "f": lf, "r": rst_ok},
                  f"K{k}", Z)
        c.p.wire(kk, k_prev[k - 1])
        ks.append(kk); lfs.append(lf)
        ts.append(c.timer(c.xb("A>0", {"A": kk}, "", Z), f"T{k}", Z))
    any_real = c.any_of(ks, ">0", Z, "Any_Row")
    any_lf = c.any_of(lfs, None, Z, "Any_LF")

    # drill (cancelled at once by any real row)
    d_prev = c.blk("DELB", "", [0], module=D, public=False)
    td = c.timer(d_prev, "Drill_S", D)
    d_set = c.xb(f"s&!t&A>=1&A<=2&B>=1&B<={N}", {"s": c.changed(d_start, D, binary=True), "t": any_real, "A": d_mode, "B": d_zone},
                 "", D)
    d_rst = c.xb("s|t|(A>=B)", {"s": c.changed(d_stop, D, binary=True), "t": any_real, "A": td, "B": d_t}, "", D)
    d_act = c.latch(d_set, d_rst, "Active", D)
    c.p.wire(d_act, d_prev)
    d_st = c.xi("u?A:0", {"A": d_mode, "u": d_act}, "Drill_St", D)

    for k in range(1, N + 1):
        c.xr(f"A>0?A*{SC}+B:(u&C={k}?{SC}+D:0)", {"A": ks[k - 1], "B": ts[k - 1], "C": d_zone, "D": td, "u": d_act},
             f"S{k}", Z)

    # first zone in alarm (kind 1), held until the accepted reset
    cand = [c.xi(f"A=1?{k}:99", {"A": ks[k - 1]}, "", Z) for k in range(1, N + 1)]
    mn = c.tree(cand, "min", Z)
    f_prev = c.blk("DELR", "", [0], module=Z, public=False)
    first = c.xi("r?0:(A>0?A:(B<99?B:0))", {"A": f_prev, "B": mn, "r": rst_ok}, "First", Z)
    c.p.wire(first, f_prev)
    c.hold(tod, c.xb("A>0&B=0", {"A": first, "B": f_prev}, "", Z), "First_TOD", Z, unit="s")
    c.hold(up, c.xb("A>0&B=0", {"A": first, "B": f_prev}, "", Z), "First_Up", Z, unit="s")

    # firefighter switches, packed 2 bits per zone (bit 0 AHU off, bit 1 extract on)
    ffd = [c.xr(f"u?((p?1:0)+(q?2:0))*{4 ** (k - 1)}:0", {"u": ff_en, "p": aoff[k - 1], "q": exon[k - 1]}, "", F)
           for k in range(1, N + 1)]
    ffv = c.tree(ffd, "+", F, "FF")
    c.xb("u&(A>0)", {"u": ff_en, "A": ffv}, "FF_Active", F)

    # staged restart: 0 normal or fire, 1 awaiting the operator's Restart, then the steps of effects.json
    fire = c.xb("p|(A=2)", {"p": any_real, "A": d_st}, "Fire_Mode", R)
    ended = c.xb("!p&q", {"p": fire, "q": c.prev(fire, 0, R, binary=True)}, "", R)
    r_prev = c.blk("DELR", "", [0], module=R, public=False)
    t_step = c.since(c.changed(r_prev, R), "Step_T", R)
    pending = c.any_of(pend, None, R, "Pending")
    min_t = c.mux(r_prev, rst_min, R, base=STEPS[0]["step"])
    adv = c.xb("!p&A>=B&A>=2", {"A": t_step, "B": min_t, "p": pending}, "", R)
    last = STEPS[-1]["step"]
    rst = c.xi(f"p?0:(q?1:(A=1&r?{STEPS[0]['step']}:(A>=2&s?(A>={last}?0:A+1):A)))",
               {"A": r_prev, "p": fire, "q": ended, "r": c.changed(restart, R, binary=True), "s": adv}, "Step", R)
    c.p.wire(rst, r_prev)
    r_fail = c.xb("A>=2&p&B>C", {"A": rst, "p": pending, "B": t_step, "C": rst_max}, "Failed", R)
    awaiting = c.xb("A=1", {"A": rst}, "Awaiting", R)
    # zone view for the HMI (building section): 0 normal, 1 alarm, 2 line fault, 3 awaiting restart, 4 drill
    for k in range(1, N + 1):
        c.xi(f"A>0?A:(u&C={k}?4:(p?3:0))", {"A": ks[k - 1], "C": d_zone, "p": awaiting, "u": d_act}, f"V{k}", Z)
    inh = c.any_of([any_real, cf, d_act, ff_en, any_lf, c.xb("A>0", {"A": rst}, "", R)], None, X, "Inhibit")

    Al = "Alarms"
    for k, z in enumerate(ZONES, 1):
        c.p.alarm(f"Fire_{z['id']}", c.xb("A=1", {"A": ks[k - 1]}, "", Al), f"Fire alarm zone {z['id']}",
                  priority=1, module=Al)
        c.p.alarm(f"Line_{z['id']}", lfs[k - 1], f"Line fault zone {z['id']}", priority=2, module=Al)
    c.p.alarm("Panel_Fault", cf, "Fire panel common fault (no action taken)", priority=2, module=Al)
    c.p.alarm("Bus_Lost", hb_lost, "Fire panel bus heartbeat lost: line fault on all zones", priority=2, module=Al)
    c.p.alarm("Restart_Failed", r_fail, "Restart after fire stopped: a step was not confirmed", priority=2,
              module=Al)
    return c


def dtest():
    t = P("DAMPER_TEST")
    I, S, X = "Inputs", "Set", "Seq"
    done_in = [t.ri(f"Done_{d['index']}", I) for d in DAMPERS]
    ahus = sorted({d["ahu"] for d in DAMPERS})
    p_in = [t.ri(f"P_{a}", I, "Pa") for a in ahus]
    any_row, inhibit = t.bi("Any_Row", I), t.bi("Inhibit", I)
    T = SITE["test"]
    period, hour, wday = t.pvi("Period", T["period"], S), t.pvi("Hour", T["hour"], S), t.pvi("WDay", T["wday"], S)
    s_all, s_zone, s_one, stop = (t.pvb(n, 0, S) for n in ("Start_All", "Start_Zone", "Start_One", "Stop"))
    zone, one = t.pvi("Zone", 0, S), t.pvi("One", 0, S)
    pause, pmax, n = t.pvr("Pause_T", T["pause_s"], S, "s"), t.pvr("P_Max", T["p_max_pa"], S, "Pa"), t.pvi("N", len(DAMPERS), S)

    clk = {b: t.blk(b, "", [], module=X, public=False) for b in ("HOUR", "MINUTE", "WDAY", "DATE")}
    sched = t.xb("A>0&B=C&D=0&E=F&(A=1|G<=7)", {"A": period, "B": clk["HOUR"], "C": hour, "D": clk["MINUTE"],
                                                  "E": clk["WDAY"], "F": wday, "G": clk["DATE"]}, "Sched_Due", X)
    e_s = t.edge(sched, X)
    e_a, e_z, e_o = (t.changed(x, X, binary=True) for x in (s_all, s_zone, s_one))
    start = t.any_of([e_s, e_a, e_z, e_o], None, X)
    i_prev = t.blk("DELR", "", [0], module=X, public=False)
    idle = t.xb("A=0", {"A": i_prev}, "", X, public=False)
    go = t.xb("s&t&!u", {"s": start, "t": idle, "u": inhibit}, "Started", X)
    skip = t.xb("s&t&u", {"s": start, "t": idle, "u": inhibit}, "", X, public=False)
    sk_prev = t.blk("DELR", "", [0], module=X, public=False, backup=True)
    sk = t.xr("s?A+1:A", {"A": sk_prev, "s": skip}, "Skipped_N", X)
    t.p.wire(sk, sk_prev)
    t.pulse_hold(skip, 10, "Skipped", X)
    mode_now = t.xi("q?2:(r?3:1)", {"q": e_z, "r": e_o}, "", X)
    mode = t.hold(mode_now, go, "Mode", X)
    zsel = t.hold(t.xi("A=2?B:0", {"A": mode_now, "B": zone}, "", X), go, "Test_Zone", X)
    done = t.tree(done_in, "+", X, "Done")
    t_at = t.since(t.changed(i_prev, X), "At_T", X)
    dn2 = t.xb("A>=1.5&B>=2", {"A": done, "B": t_at}, "", X, public=False)
    dn1 = t.xb("A>0.5&A<1.5&B>=2", {"A": done, "B": t_at}, "", X, public=False)
    pz_prev = t.blk("DELB", "", [0], module=X, public=False)
    tp = t.timer(pz_prev, "Pause_S", X)
    pz = t.xb("(p|q)&A<B", {"p": dn2, "q": pz_prev, "A": tp, "B": pause}, "Pausing", X)
    t.p.wire(pz, pz_prev)
    nxt = t.xb("r|(q&A>=B)", {"r": dn1, "q": pz_prev, "A": tp, "B": pause}, "", X, public=False)
    t_ab = t.timer(t.xb("s&A>0", {"s": any_row, "A": i_prev}, "", X), "", X, public=False)
    stop_all = t.xb("s|(A>=2)", {"s": t.changed(stop, X, binary=True), "A": t_ab}, "", X, public=False)
    i_start = t.xi("A=3?B:1", {"A": mode_now, "B": one}, "", X)
    i_adv = t.xi("A=3|B>=C?0:B+1", {"A": mode, "B": i_prev, "C": n}, "", X)
    idx = t.xi("s?0:(t?A:(u&B>0?C:B))", {"A": i_start, "B": i_prev, "C": i_adv, "s": stop_all, "t": go, "u": nxt},
               "Test_Idx", X)
    t.p.wire(idx, i_prev)
    run = t.xb("A>0", {"A": idx}, "Test_Run", X)
    pm = t.tree(p_in, "max", X, "P_Max_Now", "Pa")
    t.xb("p|(A>B)", {"p": any_row, "A": pm, "B": pmax}, "Test_Abort", X)
    t.xb("s", {"s": run}, "Night", X)
    return t


def build(out=HERE):
    progs = {"Cause": cause(len(EFF["effects"])), "Effect": effect(), "DTest": dtest()}
    for nme, p in progs.items():
        p.save(os.path.join(out, nme + ".aut"))
    return progs


if __name__ == "__main__":
    progs = build()
    json.dump({n: public(p) for n, p in progs.items()}, open(os.path.join(HERE, "engine_io.json"), "w"), indent=0)
    for nme, p in progs.items():
        st = p.p.stats()
        print(f"{nme}.aut: {st['blocks']} blocks, {st['public']} public, modules {', '.join(st['modules'])}")
