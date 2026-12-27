#!/usr/bin/env python3
"""sweep16.py [set ...] - test 16 (cold front in the expensive hours) offline from many start states, not one.

Test 16 starts from one state. This runs the same day from others (tank temperatures, time and depth of the front) and
counts how often a limit is broken: evidence of how robust the result is, not a pass or a fail. OFFLINE (autsim.py, not
EBO). Every run starts at 16:00 at -4 degC; the front falls 6 K/h to its end temperature; followed to 24:00.
Without an argument: all sets, written to results/sweep/T16.txt. A set changes operator values only, never a program.

Columns: runs; "early" / "evening" = stretches with T_sup below T_curve - 1 K that begin before / after 19:00 (until
22:00): runs with one over 30 min, and the longest (min); then the task's hard limits: runs with T_sup more than 5 K below
the curve for 30 min, the deepest T_sup (K below the curve), the lowest T_in, runs with a clock hour above 50 kWh (or the
set's own limit) without a logged exception, runs in which the supply guard did not end expensive mode; lowest D1; turns of the
immersion heater and of the peak boiler from the front on: mean and most per run.

Three groups of start states: 125 on a grid at one end temperature, 144 "other states" between the grid points, and 160
"random states" drawn over the same ranges (fixed seed). The operator values were chosen on the first two groups only; the
random ones came after the choice, as the check that it is not fitted to its own test.
"""
import os, random, sys
from concurrent.futures import ProcessPoolExecutor

ARGS, sys.argv = sys.argv[1:], sys.argv[:1]                    # test.py reads sys.argv when it is imported
import test as T                                               # noqa: E402

A = ((42, 36), (43, 37), (44, 38), (45, 39), (46, 40))         # Tank A top / bottom, degC
FRONT = (1200, 1500, 1800, 2100, 2400)                         # the front begins this many s after 16:00


def wide(x):
    return [(a, b, f, x) for a in A for b in (56, 57, 58, 59, 60) for f in FRONT]


def shifted(x):
    return [((a[0] + .6, a[1] + .4), b + .35, f + 130, x) for a, b, f, _x in wide(x)]


between = [(a, b, f, x) for a in ((42.5, 37), (43.5, 38), (45.5, 39)) for b in (56.5, 57.3, 58.4, 59.6)
           for f in (1300, 1700, 2000, 2300) for x in (-15.5, -16, -16.4)]
_r = random.Random(3612)
drawn = [((round(a, 2), round(a - 6, 2)), round(_r.uniform(56, 60), 2), _r.randrange(1200, 2401, 10), round(_r.uniform(-16.4, -15.5), 2))
         for a in (_r.uniform(42, 46) for _ in range(160))]
C = "Ctl/Set/"
SETS = {"as built, -16 degC": (wide(-16), {}),
        "as built, other states, -15.5..-16.4": (between, {}),
        "as built, -13 degC": (wide(-13), {}), "as built, -14 degC": (wide(-14), {}),
        "as built, -15 degC": (wide(-15), {}), "as built, other states, -15 degC": (shifted(-15), {}),
        "as built, -15.5 degC": (wide(-15.5), {}), "as built, -17 degC": (wide(-17), {}),
        "price control off": (wide(-16), {"Energy/Set/Price_En": 0}),
        "hour limit 52 kWh": (wide(-16), {"Energy/Set/Lim_kWh": 52}),
        "hour limit 53 kWh": (wide(-16), {"Energy/Set/Lim_kWh": 53}),
        "hour limit 54 kWh": (wide(-16), {"Energy/Set/Lim_kWh": 54}),
        "hour limit 54 kWh, other states": (between, {"Energy/Set/Lim_kWh": 54}),
        "no hour guard": (wide(-16), {"Energy/Set/Guard_En": 0}),
        "no hot water": (wide(-16), {C + "HW_En": 0}),
        **{f"Tap_Floor {v:g} (50.6)": (wide(-16), {C + "Tap_Floor": v}) for v in (50.2, 50.4, 51, 51.5, 52)},
        **{f"Tap_K {v:g} (3.5)": (wide(-16), {C + "Tap_K": v}) for v in (1, 2, 3, 4, 5)},
        **{f"Tap_Min {v:g}, Tap_K 0": (wide(-16), {C + "Tap_Min": v, C + "Tap_K": 0}) for v in (15, 25)},
        "as built, random states, -15.5..-16.4": (drawn, {}),
        **{f"{k} {v:g} ({b:g}){o}": (x, {C + k: v}) for k, b, vs in (
            ("Tap_Band", 1.2, (0.5, 1, 1.5, 1.75)), ("Load_T", 60, (30, 90, 120)), ("Share_Hi", 1.7, (0.7, 1.2, 2.2)),
            ("Peak_Gap", 600, (120, 300))) for v in vs for o, x in (("", wide(-16)), (", other states", between))}}
KEYS = [T.MOD(k) for k in ("Bldg/T_Sup", "Bldg/T_In", "Sensors/D1")] + [T.CTL("Curve/T_Curve")] + \
       [T.EN(k) for k in ("Meter/E_Last_Hour", "Meter/E_Hour", "Guard/Exc_Hour", "Mode/Guard_Left")] + \
       [T.CTL("HW/Imm_N"), T.CTL("Peak/Stage_N")]


def one(job):
    (tank_a, tank_b, front, tout), values = job
    t = T.T("T16")
    t.log = lambda s: None
    t.stage(base=16 * 3600, sine=(-4, 0), energy=True, tank_a=tank_a, tank_b=tank_b)
    t.set({f"{T.PRICE}/Set/Test": 1, **{f"{T.M}/{k}": v for k, v in values.items()}})
    t.trace(front, KEYS)
    t.set({f"{T.SITE}/Weather/Ovr": tout, f"{T.SITE}/Weather/Ovr_Rate": 6, f"{T.SITE}/Weather/Ovr_On": 1})
    rows = t.trace(8 * 3600, KEYS, end=8 * 3600 - 30)
    low = [{"tp": r["tp"], "low": float(r[KEYS[0]] < r[KEYS[3]] - 1)} for r in rows]
    q = [(a / 3600 + 16, ((rows[-1]["tp"] if b is None else b) - a) / 60) for a, b in T.runs(low, "low")]

    def worst(x, y):
        return max([m for h, m in q if x <= h < y] or [0])
    long, deep, hours, _over = T.comfort_guard(rows)
    lim = values.get("Energy/Set/Lim_kWh", 50)
    return dict(early=worst(16, 19), eve=worst(19, 22), long=long, deep=deep, tin=min(r[KEYS[1]] for r in rows),
                over=any(e > lim and not x for _h, e, x in hours), left=any(r[KEYS[7]] >= .5 for r in rows),
                d1=min(r[KEYS[2]] for r in rows), imm=rows[-1][KEYS[8]] - rows[0][KEYS[8]], stg=rows[-1][KEYS[9]] - rows[0][KEYS[9]])


def main():
    names = ARGS or list(SETS)
    bad = [n for n in names if n not in SETS]
    if bad:
        raise SystemExit(f"no set {bad}; sets: {list(SETS)}")
    lines = [f"Test 16 offline (autsim.py, not EBO) from many start states, code {T.COMMIT}. Columns: sweep16.py.", "",
             f"{'set':40s} runs | early >30  longest | evening >30  longest | 5 K for 30 min  deepest  T_in min | hour over"
             " | mode not left | D1 min | immersion, stage turns"]
    print("\n".join(lines), flush=True)
    with ProcessPoolExecutor() as ex:
        for n in names:
            states, values = SETS[n]
            r = list(ex.map(one, [(c, values) for c in states], chunksize=4))

            def c(f):
                return sum(1 for x in r if f(x))
            lines.append(f"{n:40s} {len(r):4d} | {c(lambda x: x['early'] > 30):9d} {max(x['early'] for x in r):8.1f} | "
                         f"{c(lambda x: x['eve'] > 30):11d} {max(x['eve'] for x in r):8.1f} | {c(lambda x: x['long'] > 1800):14d} "
                         f"{max(x['deep'] for x in r):8.2f} {min(x['tin'] for x in r):9.2f} | {c(lambda x: x['over']):9d} | "
                         f"{c(lambda x: not x['left']):13d} | {min(x['d1'] for x in r):6.1f} | {sum(x['imm'] for x in r) / len(r):4.1f} {max(x['imm'] for x in r):2.0f}, "
                         f"{sum(x['stg'] for x in r) / len(r):4.1f} {max(x['stg'] for x in r):2.0f}")
            print(lines[-1], flush=True)
    if not ARGS:
        os.makedirs(os.path.join(T.HERE, "results", "sweep"), exist_ok=True)
        open(os.path.join(T.HERE, "results", "sweep", "T16.txt"), "w").write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
