#!/usr/bin/env python3
"""make_energy.py - stage 3: price mode with its supply guard, PV surplus run, peak-power guard, main meter, cost
and KPIs (Energy.aut, one per plant copy; in the baseline copy Price_En, PV_En and Guard_En are 0).

    Mode        0 normal, 1 cheap, 2 expensive, 3 coast (before / during an expected PV surplus): the class of Price.aut when Price_En; the supply guard (mixing valve
                at 100 % and T_sup < T_curve - 1 K for 10 min, from Ctl) leaves expensive mode at once and keeps it
                left until the class is no longer expensive.
    PV run      export > 8 kW for 5 min -> run (Ctl gives it to the lead unit with the cheap-hour set value); ends on
                import > 3 kW for 5 min or when Tank A is charged to the cheap-hour level (Cap_Reached from Ctl).
    Guard       energy imported this clock hour + (P_now + P_new) x time left > 50 kWh -> block the start of the lag
                unit (P_new 10 kW), a peak stage (20 kW) or the immersion heater (15 kW). Exceptions: take-over of a
                lost unit (c) and the comfort guard (T_in < 20.5 degC, or T_sup < T_curve - 5 K for 30 min): no
                block, an event counted (Exc_Count) and flagged for the hour (Exc_Hour).
    Meter, cost main meter = base load + units + peak boiler + immersion - PV; cost today = sum of import x price,
                export credited at the price; against the baseline copy's cost (bound in Main only).
"""
import json, os
from hplib import P, HERE, public, num, load

HPS = load("heatpumps.json")["heatpumps"]
U1, U2 = HPS[0]["id"], HPS[1]["id"]


def energy():
    e = P("HPP_ENERGY")
    I, S = "Inputs", "Set"
    e.use_warp(e.ri("Warp", I), I)
    tod, hf, hn, day = e.ri("Tod", I, "s"), e.ri("Hf", I, "h"), e.ri("HourN", I), e.ri("Day", I)
    cls, price = e.ri("Class", I), e.ri("P_Now", I, "c/kWh")
    pv, base = e.ri("P_PV", I, "kW"), e.ri("P_Base", I, "kW")
    pel = [e.ri(f"{h}_P_El", I, "kW") for h in (U1, U2)]
    qhp = [e.ri(f"{h}_Q_Heat", I, "kW") for h in (U1, U2)]
    qpk, pim = e.ri("Q_Peak", I, "kW"), e.ri("P_Imm", I, "kW")
    tin, tbi = e.ri("T_In", I, "degC"), e.ri("T_Bi", I, "degC")
    suplow, supcold, tko, cap = e.bi("Sup_Low", I), e.bi("Sup_Cold", I), e.bi("Takeover", I), e.bi("Cap", I)
    bcost = e.ri("Base_Cost", I, "EUR")
    cmp_, pkn, immc = [e.bi(f"{h}_Comp", I) for h in (U1, U2)], e.ri("Peak_N", I), e.bi("Imm", I)      # commands
    okd1 = e.bi("Ok_D1", I)

    pr_en, pv_en, g_en = e.pvb("Price_En", 1, S), e.pvb("PV_En", 1, S), e.pvb("Guard_En", 1, S)
    lim = e.pvr("Lim_kWh", 50, S, "kWh")
    pv_on, pv_off, pv_t = e.pvr("PV_On_kW", 8, S, "kW"), e.pvr("PV_Off_kW", 3, S, "kW"), e.pvr("PV_T", 300, S, "s")
    pu, ps, pi_ = e.pvr("Unit_kW", 10, S, "kW"), e.pvr("Stage_kW", 20, S, "kW"), e.pvr("Imm_kW", 15, S, "kW")
    # readings: one outside its range or not a number would stay in the sums of the hour and the day, and a comparison with it
    # is false: the hour guard would be blind. For a load the command knows, its rated power stands in (the last good reading
    # may be 0 from before it was switched on); so it does for a load that is commanded on and reads nothing for a minute (the
    # binding is gone, or the load does not run). Base load: the last good value (never 0, so a lost binding is seen); PV: 0
    Rd = "Read"
    bads = []
    def kw(x, cmd, seen=None):
        ok = e.xb("A>=0&A<=200", {"A": x}, "", Rd, public=False)
        none = e.xb("A<0.1*B", {"A": x, "B": cmd}, "", Rd, public=False)
        back = e.xb("A>0.5", {"A": x}, "", Rd, public=False)                        # stays until the reading shows a load again
        if seen is not None:                                                        # only then is 0 no real value
            none = e.xb("s&t", {"s": none, "t": seen}, "", Rd, public=False)
            back = e.xb("s|!t", {"s": back, "t": seen}, "", Rd, public=False)
        dead = e.on_delay(none, 60, "", Rd, public=False)
        ok = e.xb("s&!t", {"s": ok, "t": e.latch(dead, back, "", Rd)}, "", Rd, public=False)
        bads.append(ok)
        return e.xr("s?A:B", {"A": x, "B": cmd, "s": ok}, "", Rd, public=False)
    okb = e.xb("A>=0.5&A<=500", {"A": base}, "", Rd, public=False)
    bads.append(okb)
    base = e.keep(base, okb, "", Rd, init=8, unit="kW")
    pel = [kw(x, e.xr("s?A:0", {"A": pu, "s": c}, "", Rd, public=False)) for x, c in zip(pel, cmp_)]
    qpk = kw(qpk, e.xr("A>=0&A<=9?A*B:0", {"A": pkn, "B": ps}, "", Rd, public=False))
    # hot water sensor D1 bad: the immersion is commanded on for good and its own thermostat switches it, so 0 is real then
    pim = kw(pim, e.xr("s?A:0", {"A": pi_, "s": immc}, "", Rd, public=False), okd1)
    qhp = [e.xr("A>=0&A<=500?A:0", {"A": x}, "", Rd, public=False) for x in qhp]
    okp = e.xb("A>=0&A<=500", {"A": pv}, "", Rd, public=False)
    bads.append(okp)
    pv = e.xr("s?A:0", {"A": pv, "s": okp}, "", Rd, public=False)
    tbi = e.keep(tbi, e.xb("A>=0-40&A<=60", {"A": tbi}, "", Rd, public=False), "", Rd, unit="degC")
    bad = e.on_delay(e.xb("!(s&t&u&v&w&x)", dict(zip("stuvwx", bads)), "", Rd, public=False), 30, "Bad", Rd)
    e.p.alarm("Meter", bad, "Power reading bad: rated power of the running loads in the hour guard", priority=2, module="Alarms")

    tmin = e.pvr("Tin_Min", 20.5, S, "degC")
    sur_f, sur_t, coast_h = e.pvr("Sur_From", -1, S, "h"), e.pvr("Sur_To", -1, S, "h"), e.pvr("Coast_H", 2, S, "h")

    Md = "Mode"
    hch = e.changed(hn, Md)
    gl = e.latch(e.xb("s&A=2", {"A": cls, "s": suplow}, "", Md, public=False),
                 e.xb("A!=2", {"A": cls}, "", Md, public=False), "Guard_Left", Md)
    e.xb("s&A=2", {"A": cls, "s": gl}, "Guard_Event", Md)

    Mt = "Meter"
    pm = e.xr("A+B+C+D+E-F", {"A": base, "B": pel[0], "C": pel[1], "D": qpk, "E": pim, "F": pv}, "P_Meter", Mt, "kW")
    imp = e.xr("A>0?A:0", {"A": pm}, "P_Import", Mt, "kW")
    exp_ = e.xr("A<0?0-A:0", {"A": pm}, "P_Export", Mt, "kW")
    eh = e.acc(imp, None, hch, "E_Hour", Mt, scale=1 / 3600, unit="kWh")
    ehp = e.prev(eh, 0, Mt)
    e.hold(ehp, hch, "E_Last_Hour", Mt, unit="kWh")
    tl = e.xr("3600-(A-INT(A/3600)*3600)", {"A": tod}, "T_Left", Mt, "s")

    G = "Guard"
    exc = e.xb("s|t|A>=5&A<B", {"A": tin, "B": tmin, "s": supcold, "t": tko}, "Exception", G)
    ecnt_p = e.blk("DELR", "", [0], module=G, public=False, backup=True)
    ecnt = e.xr("s?A+1:A", {"A": ecnt_p, "s": e.edge(exc, G)}, "Exc_Count", G)
    e.p.wire(ecnt, ecnt_p)
    exh = e.latch(exc, hch, "Exc_Hour", G)
    exh_p = e.prev(exh, 0, G, binary=True)
    vc_p = e.blk("DELR", "", [0], module=G, public=False, backup=True)
    vc = e.xr("s&!t&B>C?A+1:A", {"A": vc_p, "B": ehp, "C": lim, "s": hch, "t": exh_p}, "Viol_Count", G)
    e.p.wire(vc, vc_p)
    # addition: shed running electric heat (a peak stage, then the immersion) when even the load now overruns the hour
    # with a band over the start rule, or a stage that just fitted is thrown out again on the next ripple of the load (and
    # then waits its 10 min). The band (5 kW x the time left, at most Shed_Band) is less than one shed step saves in the
    # time left (15 or 20 kW), so the hour still ends within the limit; it is 0 at the end of the hour
    band = e.pvr("Shed_Band", 0.7, S, "kWh")
    e.xb("s&!t&A+B*C/3600>D+(5*C/3600>E?E:5*C/3600)", {"A": eh, "B": imp, "C": tl, "D": lim, "E": band, "s": g_en,
                                                       "t": exc}, "Shed", G)
    for nm, pn in (("Blk_Lag", pu), ("Blk_Peak", ps), ("Blk_Imm", pi_)):
        e.xb("s&!t&A+(B+C)*D/3600>E", {"A": eh, "B": imp, "C": pn, "D": tl, "E": lim, "s": g_en, "t": exc}, nm, G)

    Pv = "PV"
    e5 = e.on_delay(e.xb("A>B", {"A": exp_, "B": pv_on}, "", Pv, public=False), pv_t, "Export5", Pv)
    # import caused by the run: the immersion heater runs on its own thermostat with or without a PV run (the task's
    # "unless normal charging needs it"), so its power does not end the run
    i5 = e.on_delay(e.xb("A-C>B", {"A": imp, "B": pv_off, "C": pim}, "", Pv, public=False), pv_t, "Import5", Pv)
    run_p = e.blk("DELB", "", [0], module=Pv, public=False)
    # addition: a unit that already runs while the plant still exports runs on the sun: keep it on the cheap-hour set
    # value instead of stopping it at the normal stop. No start, so no short-cycling to filter: 60 s, not 5 min
    pv_tr = e.pvr("PV_T_Run", 60, S, "s")
    e5r = e.on_delay(e.xb("A>0.5&C+D>3", {"A": exp_, "C": pel[0], "D": pel[1]}, "", Pv, public=False), pv_tr,
                     "Export_Run", Pv)
    run = e.xb("!(t|u|!v)&(s|w|p)", {"p": run_p, "s": e5, "w": e5r, "t": i5, "u": cap, "v": pv_en}, "PV_Run", Pv)
    e.p.wire(run, run_p)
    # the rule once more for a second unit: export still > 8 kW for 5 min while a unit already runs on the surplus
    e52 = e.on_delay(e.xb("s&A>B&C+D>3", {"A": exp_, "B": pv_on, "C": pel[0], "D": pel[1], "s": run}, "", Pv,
                          public=False), pv_t, "Export5_2", Pv)
    e.latch(e52, e.xb("!s", {"s": run}, "", Pv, public=False), "PV_Run2", Pv)
    # leave the tank room for the sun: from Coast_H before the expected surplus (Sur_From..Sur_To, plant hours of the
    # day, written from outside by a PV forecast like the prices; -1 = none) to its end, no charging above the curve's
    # need except on a PV run (mode 3 = coast: Ctl charges as in expensive hours, lag and peak stay allowed)
    coast = e.xb("s&!t&B>=0&A>=B-D&A<C", {"A": hf, "B": sur_f, "C": sur_t, "D": coast_h, "s": pv_en, "t": run},
                 "Coast", Pv)
    e.xi("A=1&s?1:(A=2&s&!t?2:(u?3:0))", {"A": cls, "s": pr_en, "t": gl, "u": coast}, "Mode", Md)

    K = "KPI"
    dch = e.changed(day, K)
    cost = e.acc(e.xr("A*B/100", {"A": pm, "B": price}, "", K, public=False), None, dch, "Cost_Day", K, 1 / 3600, "EUR")
    e.hold(e.prev(cost, 0, K), dch, "Cost_Yest", K, unit="EUR")
    e.acc(imp, None, dch, "E_Imp_Day", K, 1 / 3600, "kWh")
    e.acc(exp_, None, dch, "E_Exp_Day", K, 1 / 3600, "kWh")
    e.acc(imp, e.xb("A>=17&A<20", {"A": hf}, "", K, public=False), dch, "E_17_20", K, 1 / 3600, "kWh")
    e.xr("B>0.01?(B-A)/B*100:0", {"A": cost, "B": bcost}, "Saving_Pct", K, "%")
    qh = e.acc(e.xr("A+B", {"A": qhp[0], "B": qhp[1]}, "", K, public=False), None, dch, "Q_HP_Day", K, 1 / 3600, "kWh")
    eh_hp = e.acc(e.xr("A+B", {"A": pel[0], "B": pel[1]}, "", K, public=False), None, dch, "E_HP_Day", K, 1 / 3600, "kWh")
    qp = e.acc(qpk, None, dch, "Q_Peak_Day", K, 1 / 3600, "kWh")
    qi = e.acc(pim, None, dch, "Q_Imm_Day", K, 1 / 3600, "kWh")
    e.xr("B>0.01?A/B:0", {"A": qh, "B": eh_hp}, "COP_Plant_Day", K)
    e.xr("A+B+C>0.01?(B+C)/(A+B+C)*100:0", {"A": qh, "B": qp, "C": qi}, "Elec_Heat_Pct", K, "%")
    one = e.k(1, K)
    bs, bt = e.acc(tbi, None, dch, "", K, backup=False), e.acc(one, None, dch, "", K, backup=False)
    e.xr("B>0?A/B:0", {"A": bs, "B": bt}, "T_Bi_Mean", K, "degC")
    return e


def build(out=HERE):
    progs = {"Energy": energy()}
    for n, p in progs.items():
        p.save(os.path.join(out, n + ".aut"))
    return progs


if __name__ == "__main__":
    progs = build()
    json.dump({n: public(p) for n, p in progs.items()}, open(os.path.join(HERE, "energy_io.json"), "w"), indent=0)
    for n, p in progs.items():
        st = p.p.stats()
        print(f"{n}.aut: {st['blocks']} blocks, {st['public']} public, modules {', '.join(st['modules'])}")
