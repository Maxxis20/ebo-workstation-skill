#!/usr/bin/env python3
"""stage_loops.py - ONE wrong reading of the supply air (1 s) in every stage controller of AHU01, beside a plain PI law and the older program. Offline.

    python3 stage_loops.py <older AHU01.aut>      table on the screen (kept in results/stage-loops.txt); some minutes

The program with its plant model in ../heatpump/autsim.py, an offline interpreter: NOT EBO. Each of the four stage controllers in control in turn, the rotor
both heating and cooling. The wrong reading comes when the loop is settled (3 h after it took over), or around the cycle in which the stage takes over: the
reading before, the 1st, 2nd, 3rd, 4th one; "lost again": the 1st wrong and the 2nd no number. Compared with the same run without it, for 1 h.
"valve" = largest difference of any of the three outputs (rotor, TV1, TV2) AFTER the wrong reading, in %, and seconds with more than 1 %. "air" = supply air, K.
The plain law is the older program with its four stage controllers replaced by u = G*e + I with an integral of its own that takes over on the TRUE value.
It needs the older program, so that one must be given. Judged: valve no further off than the plain law + 2 % + "moves" (the gain times what the true value moved over
the first four readings: a middle of three with one wrong one can be off by that), supply air within 0.5 K, or no more than
0.1 K further off than with the plain law.
Second table: the take-over itself and the settled loop without a wrong reading, program - plain law.
"""
import math, os, sys
from multiprocessing import Pool
import protect_check as pc
from protect_check import HERE, NAN, Unit, autsim
OLD = sys.argv[1] if len(sys.argv) > 1 else None
NAMES = ("HRU", "CCH", "HC", "Cool")
SUMMER = {"Operation/Season_Sel": 2}
# state: (outdoor, settings of the program, settings of the plant, controller, cooling: the sign of the error is turned)
STATES = {
    "rotor heats": (18, {}, {}, "HRU", 1),
    "coil with warm water": (8, {"Operation/Heating_Mode": 1}, {"TEST/CC_Water_T": 35}, "CCH", 1),
    "heating coil, 0 degC": (0, {}, {}, "HC", 1),
    "heating coil, nearly shut": (-5, {"ST/SP_Y1": 17.5, "ST/SP_Y2": 12}, {}, "HC", 1),
    "rotor cools": (26, {**SUMMER, "ST/SP_Y1": 24, "ST/SP_Y2": 24}, {}, "HRU", -1),
    "cooling valve": (32, SUMMER, {}, "Cool", -1),
}
WHEN = ("settled", "before", "1st", "2nd", "3rd", "4th", "lost again")
WRONG = (-40, -10, 10, 40)
LONG = 3600
TRUE = {}


def plain_pida(s, i, mv, sp, mode, tsg, g, ti, umin, umax):
    if i not in TRUE["ids"]:
        return ORIG(s, i, mv, sp, mode, tsg, g, ti, umin, umax)
    st = s["pid"]; e = sp - mv
    if int(mode) == 0:
        st[i] = None; return tsg
    if st.get(i) is None:                                      # takes over from the output, on the true value
        cools = abs(sp - TRUE["seen"]) < 1e-9
        st[i] = tsg - g * (e + TRUE["wrong"] * (-1 if cools else 1))
        return tsg
    I = st[i]; u = g * e + I
    if not (u >= umax and e > 0 or u <= umin and e < 0):
        I += g * e / ti
    st[i] = max(I, -g * e) if e > 0 else min(I, 100 - g * e)
    return min(max(g * e + st[i], umin), umax)


ORIG = autsim._pida


def unit(kind, old):
    if kind == "plain":
        autsim._pida = plain_pida; TRUE.update(wrong=0.0, seen=NAN, ids=set())
        try:
            u = Unit.__new__(Unit); code = autsim.Code(old); TRUE["ids"] = {code.by_name[f"ST/{n}_PIDA"] for n in NAMES}
            u.__init__(old)
        finally:
            autsim._pida = ORIG
        return u
    return Unit(old if kind == "older" else os.path.join(HERE, "AHU01.aut"))


def step(u, wrong=None):
    """wrong: added to the supply air reading of this cycle (NAN: no number)"""
    t = u.s.get("PLANT/TE2")
    now = wrong if wrong is not None and wrong == wrong else 0.0      # the controllers read a hold block, one cycle later
    TRUE["wrong"], TRUE["seen"] = (TRUE.get("last") or (0.0, t)) if autsim.SHR_DELAY else (now, t + now)
    TRUE["last"] = (now, t + now)
    u.cycle({} if wrong is None else {"TE2": t + wrong if wrong == wrong else NAN})
    return (u.get("ST/SC3_Seq"), u.get("ST/TV1_Seq"), u.get("ST/TV2_Seq"), u.s.get("PLANT/TE2"))


def prepare(u, state):
    """-> kept states {"release": two cycles before the stage takes over for good, "settled"}"""
    ot, sets, sim, n, _sg = STATES[state]; act = f"ST/{n}_Act"
    start = u.save()

    def begin():
        u.load(start); u.s.set("TEST/OT_Manual", ot)
        for k, v in sets.items():
            u.a.set(k, v)
        for k, v in sim.items():
            u.s.set(k, v)
        for k in range(120):                                   # stopped for 2 min, then a start
            step_off(u)
    begin(); on = []; was = 0
    for k in range(3 * 3600):
        step(u); a = u.get(act)
        if a and not was:
            on.append(k)
        was = a
    assert was, f"{state}: {act} is not in control after 3 h"
    kept = {"settled": u.save()}
    begin()
    for k in range(on[-1] - 1 - autsim.SHR_DELAY):             # the controllers see a reading one cycle later: "before", "1st" ... count from there
        step(u)
    kept["release"] = u.save()
    return kept, on[-1]


def step_off(u):
    u.a.ext[u.pin["Time_Schedule"]] = 0.0
    step(u)
    u.a.ext[u.pin["Time_Schedule"]] = 1.0


POS = {"settled": 0, "before": 0, "1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "lost again": 1}


def run(u, kept, when, wrong):
    u.load(kept["settled" if when == "settled" else "release"]); r = []
    for k in range(LONG):
        w = wrong if k == POS[when] else None
        if when == "lost again" and k == 2:
            w = NAN
        r.append(step(u, w))
    return r


def one(job):
    kind, state = job; u = unit(kind, OLD); kept, rel = prepare(u, state); res = {}
    g = u.get(f"ST/{STATES[state][3]}_Gain")
    ref = {w: run(u, kept, w, 0 if w == "lost again" else None) for w in ("settled", "1st", "lost again")}
    te = [x[3] for x in ref["1st"][:5]]; res["moves"] = g * (max(te) - min(te)); res["ref"] = (ref["settled"], ref["1st"]); res["release"] = rel
    for when in WHEN:
        for x in WRONG:
            r = run(u, kept, when, x); b = ref[when if when in ref else "1st"]; f = POS[when] + (2 if when == "lost again" else 1) + autsim.SHR_DELAY
            d = [max((p - q for p, q in zip(m[:3], n[:3])), key=abs) for m, n in zip(r, b)][f:]
            res[when, x] = (max(d, key=abs), sum(abs(y) > 1 for y in d), max((m[3] - n[3] for m, n in zip(r, b)), key=abs)) if all(map(math.isfinite, d)) else None
    return job, res


if __name__ == "__main__":
    if not OLD:
        sys.exit(__doc__)
    with Pool(6) as pool:
        R = dict(pool.map(one, [(k, s) for s in STATES for k in ("this", "older", "plain")], chunksize=1))
    print("AHU01, one wrong reading of the supply air (1 s) in each stage controller. Offline interpreter with the plant model, not EBO.")
    print("largest difference to the run without it after the wrong reading: valve / rotor %, seconds with more than 1 %, supply air K\n")
    print(f"{'in control':27s}{'reading':11s}{'wrong K':>7s}" + "".join(f"{x:>34s}" for x in ("this program", "older program", "plain law")) + "   moves   verdict this / older")
    bad = {"this": 0, "older": 0}; worst = {k: (0, "") for k in bad}; n = 0
    for s in STATES:
        for when in WHEN:
            for x in WRONG:
                n += 1; p = R["plain", s][when, x]; cells = ""; v = []
                for k in ("this", "older", "plain"):
                    q = R[k, s][when, x]; cells += f"{'no number any more':>34s}" if q is None else f"{q[0]:+14.1f} %{q[1]:6d} s{q[2]:+7.2f} K "
                    if k in bad:
                        ok = q is not None and abs(q[0]) <= abs(p[0]) + 2 + R["plain", s]["moves"] and abs(q[2]) <= max(0.5, abs(p[2]) + 0.1)
                        bad[k] += not ok; v.append("pass" if ok else "FAIL")
                        if q and abs(q[2]) > abs(worst[k][0]):
                            worst[k] = (q[2], f"{s}, {when} reading {x:+d} K: valve {q[0]:+.1f} %, {q[1]} s")
                print(f"{s:27s}{when:11s}{x:+7d}{cells}{R['plain', s]['moves']:8.1f}   {' / '.join(v)}")
    for k in bad:
        print(f"\n{k} program: {bad[k]} of {n} cases fail; furthest supply air {worst[k][0]:+.1f} K ({worst[k][1]})")
    print("\nNo wrong reading: program - plain law over 1 h from the take-over on, and settled; valve %, supply air K")
    for s in STATES:
        for k in ("this", "older"):
            o = ""
            for i, t in ((1, "take-over"), (0, "settled")):
                a, b = R[k, s]["ref"][i], R["plain", s]["ref"][i]
                v = max((max((p - q for p, q in zip(m[:3], z[:3])), key=abs) for m, z in zip(a, b)), key=abs); te = max((m[3] - z[3] for m, z in zip(a, b)), key=abs)
                o += f"   {t} {v:+6.1f} % {te:+6.2f} K"
            print(f"{s:27s}{k + ' program':15s}{o}   took over {R[k, s]['release']} s after the start (plain law {R['plain', s]['release']} s)")
    sys.exit(bad["this"] > 0)
