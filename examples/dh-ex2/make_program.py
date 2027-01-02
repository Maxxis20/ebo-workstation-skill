#!/usr/bin/env python3
"""DH-ex2 controller: Function Block program for /Server 1/DH-ex2 (modules OUTDOOR, TC1_DHW, TC2_HEAT, ALARM)."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "scripts"))
from aut import Program


def build():
    p = Program("DH-ex2")
    # set values that are block parameters: program constants (properties of the program object)
    for n, v in [("TOUT_FILT_T", 900), ("DHW_ALM_DLY", 300), ("SUM_DLY", 3600), ("CRV_N20", 58), ("CRV_0", 41),
                 ("CRV_P20", 20), ("TS_MIN", 18), ("TS_MAX", 70), ("HEAT_ALM_DLY", 600), ("SENS_DLY", 5)]:
        p.const(n, v)

    def sv(m, name, v):                         # public set value
        return p.block("PVR", name, [v], public=True, module=m)

    def k(m, name, v):                          # private fixed constant
        return p.block("PVR", name, [v], module=m)

    def x(m, typ, name, expr, ins, public=False):
        b = p.block(typ, name, [expr], public=public, module=m)
        for letter, src in ins.items():
            p.wire(src, b, letter)
        return b

    def pid(m, name, mv, sp, en, pband, ti):
        mode = x(m, "XPI", name + "_MODE", "e?1:3", {"e": en})          # 1 normal, 3 forced to UMin = 0 %
        g = x(m, "XPR", name + "_G", "100/A", {"A": pband})             # gain = 100 / proportional band
        c = p.block("PIDA", name, [1, 0, 100, 60], public=True, module=m)
        for pin, src in [("MV", mv), ("SP", sp), ("Mode", mode), ("G", g), ("Ti", ti),
                         ("Td", k(m, name + "_TD", 0)), ("DZ", k(m, name + "_DZ", 0.5))]:
            p.wire(src, c, pin)
        p.wire(c, c, "TSg")                                             # own output back to the tracking signal
        return c

    def late(m, name, now, public=False):       # true when `now` has been true for SENS_DLY seconds; false at once
        d = p.block("DELAY", name, ["SENS_DLY", 0], public=public, module=m); p.wire(now, d)
        return d

    def sensor(m, name, start):
        """Temperature -> (reading, value for the loop, fault). Out of range or not-a-number: the loop gets the last good reading at once, the
        fault that closes the valve comes after SENS_DLY. One bad sample must not switch the PID off: that empties its memory."""
        te = x(m, "XPR", name, "A", {"A": p.block("RI", name + "_IN", [0], module=m)}, True)
        bad = x(m, "XPB", name + "_BAD", "!((A>=(-20))&(A<=120))", {"A": te})
        good = p.block("SHR", name + "_GOOD", [start], public=True, module=m)
        p.wire(te, good, "D"); p.wire(x(m, "XPB", name + "_OK", "!b", {"b": bad}), good, "c")
        return te, good, late(m, name + "_FAULT", bad, True)

    # 1 OUTDOOR
    m = "OUTDOOR"
    te2b_in = p.block("RI", "TE2B_IN", [0], module=m)
    te2b = x(m, "XPR", "TE2B", "A", {"A": te2b_in}, True)
    f2b = x(m, "XPB", "TE2B_FAULT", "!((A>=(-45))&(A<=50))", {"A": te2b}, True)
    sel = x(m, "XPR", "TE2B_SEL", "f?B:A", {"A": te2b, "B": sv(m, "TOUT_FALLBACK", 0), "f": f2b})
    # Slow filter, not the block FILT: that one begins at 0 degC (outdoor_start.py). For 20 s after a start, while the inputs come alive, the reading itself; then it
    # begins at the middle one of the last three readings, is their plain mean until TOUT_FILT_T is over (a wrong or dead value at the start fades as 1 / time), then the first order filter.
    # A public constant is refused in an expression and in OpR, but not as a limit: LIMIT (0, TOUT_FILT_T) of a big number gives its value.
    tc, tf = p.block("TCYC", module=m), p.block("LIMIT", "", [0, "TOUT_FILT_T"], module=m); p.wire(p.block("OpR", "", [1e6], module=m), tf)
    s1, s2, age0, f0 = (p.block("DELR", "", [0], module=m) for _ in range(4)); p.wire(sel, s1); p.wire(s1, s2)
    mid = x(m, "XPR", "TE2B_MID", "A>B?(B>C?B:(A>C?C:A)):(A>C?A:(B>C?C:B))", {"A": sel, "B": s1, "C": s2})
    age = x(m, "XPR", "TE2B_AGE", "A+C<T+20?A+C:T+20", {"A": age0, "C": tc, "T": tf}); p.wire(age, age0)
    te2b_f = x(m, "XPR", "TE2B_F", "D>20+C?B+(M-B)*C/(D-20):(D>20?M:X)", {"B": f0, "C": tc, "D": age, "M": mid, "X": sel}, True)
    p.wire(te2b_f, f0)

    # 2 TC1_DHW
    m = "TC1_DHW"
    te1, te1_g, f1 = sensor(m, "TE1", 58)
    p1 = x(m, "XPB", "P1_RUN", "A>0.5", {"A": sv(m, "DHW_ENABLE", 1)}, True)
    pf1 = x(m, "XPB", "P1_FAULT", "A>0.5", {"A": p.block("RI", "P1_FLT_IN", [0], module=m)}, True)   # motor protection of P1 (HS)
    x(m, "XPI", "P1_ST", "f?2:(r?1:0)", {"f": pf1, "r": p1}, True)        # 0 stopped, 1 running, 2 fault: for displays
    en1 = x(m, "XPB", "DHW_CTRL_EN", "p&!f", {"p": p1, "f": f1})      # a P1 fault only alarms: tapping still flows through the exchanger
    tv1 = pid(m, "TV1", te1_g, sv(m, "DHW_SP", 58), en1, sv(m, "DHW_PID_P", 60), sv(m, "DHW_PID_I", 15))
    a1 = x(m, "XPB", "DHW_ALM_RAW", "e&(A>B|A<C)", {"A": te1, "B": sv(m, "DHW_HI_LIM", 65), "C": sv(m, "DHW_LO_LIM", 50), "e": en1})
    alm1 = p.block("DELAY", "DHW_TEMP_ALM", ["DHW_ALM_DLY", 0], public=True, module=m); p.wire(a1, alm1)
    p.wire(tv1, p.block("RO", "TV1_OUT", module=m)); p.wire(p1, p.block("BO", "P1_OUT", module=m))

    # 3 TC2_HEAT
    m = "TC2_HEAT"
    hot = x(m, "XPB", "SUM_ABOVE", "A>B", {"A": te2b_f, "B": sv(m, "SUM_STOP", 18)})
    hot_d = p.block("DELAY", "SUM_DELAYED", ["SUM_DLY", 0], module=m); p.wire(hot, hot_d)
    res = x(m, "XPB", "SUM_RESET", "A<B", {"A": te2b_f, "B": sv(m, "SUM_START", 16)})
    sset = x(m, "XPB", "SUM_SET", "d&!r", {"d": hot_d, "r": res})       # reset dominant: never set and reset together
    summer = p.block("SR", "SUMMER", [0], public=True, module=m); p.wire(sset, summer, "s"); p.wire(res, summer, "r")
    p2 = x(m, "XPB", "P2_RUN", "A>0.5&!s", {"A": sv(m, "HEAT_ENABLE", 1), "s": summer}, True)
    te2a, te2a_g, f2a = sensor(m, "TE2A", 40)
    crv = p.block("CURVE", "HEAT_CURVE", [1, -20, "CRV_N20", 0, "CRV_0", 20, "CRV_P20"], module=m); p.wire(te2b_f, crv)
    sp2 = p.block("LIMIT", "HEAT_SP", ["TS_MIN", "TS_MAX"], public=True, module=m); p.wire(crv, sp2)
    pf2 = x(m, "XPB", "P2_FAULT", "A>0.5", {"A": p.block("RI", "P2_FLT_IN", [0], module=m)}, True)   # motor protection of P2 (HS)
    x(m, "XPI", "P2_ST", "f?2:(r?1:0)", {"f": pf2, "r": p2}, True)
    en2 = x(m, "XPB", "HEAT_CTRL_EN", "p&!f&!g", {"p": p2, "f": f2a, "g": late(m, "P2_FAULT_D", pf2)})   # no flow without P2: close TV2 (after SENS_DLY), do not waste district heat
    tv2 = pid(m, "TV2", te2a_g, sp2, en2, sv(m, "HEAT_PID_P", 40), sv(m, "HEAT_PID_I", 60))
    a2 = x(m, "XPB", "HEAT_ALM_RAW", "A>B|A<C", {"A": te2a, "B": sv(m, "HEAT_HI_LIM", 80), "C": sv(m, "HEAT_LO_LIM", 8)})
    alm2 = p.block("DELAY", "HEAT_TEMP_ALM", ["HEAT_ALM_DLY", 0], public=True, module=m); p.wire(a2, alm2)
    p.wire(tv2, p.block("RO", "TV2_OUT", module=m)); p.wire(p2, p.block("BO", "P2_OUT", module=m))

    # 4 ALARM
    m = "ALARM"
    s = x(m, "XPB", "ALARM_SUM", "a|b|c|d|e|f|g", {"a": f2b, "b": f1, "c": alm1, "d": f2a, "e": alm2, "f": pf1, "g": pf2}, True)
    p.wire(s, p.block("BO", "ALARM_OUT", module=m))
    return p


if __name__ == "__main__":
    p = build()
    p.save(os.path.join(HERE, "DH-ex2.aut"))
    bad = p.overlaps()
    json.dump(p.expected(), open(os.path.join(HERE, "expected.json"), "w"), indent=1)
    print(p.stats(), "overlaps:", bad)
    sys.exit(1 if bad else 0)
