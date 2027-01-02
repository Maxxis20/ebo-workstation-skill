#!/usr/bin/env python3
"""wrong_start.py - one wrong sample in the moment a PI loop is released, offline, beside an undisturbed twin.

    python3 wrong_start.py [examples folder of an older version]        table on the screen (kept in results/wrong-start.txt), about 3 minutes

A loop that starts without a bump takes its start from ONE reading of the measured value. Here that reading is wrong
(inside the sensor range) for 1, 2 or 10 cycles of 1 s: from the first cycle after the release, or up to the last cycle
before it. A second table: the last reading before a sensor leaves its range is a wild one, and what is held of it. The rest
of the time program and plant model run as they are. Covers this example's heating valve and, from the
folders beside it, the apartments' valves and fan, the stair fan, the two valves of DH-ex2 and the outdoor sensor of the
heat pump plant. All in ../heatpump/autsim.py, an offline interpreter: NOT EBO, nothing here ran on a server.
The door contact of the stair fan comes from its model one cycle late, so its first cycle "after" is still a held one.
DH-ex2 uses the block PIDA. Whether PIDA takes the measured value into its memory while it is forced to 0 % is not known,
so both answers are run ("memory yes / no").
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
EX = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..")      # the programs and plant models
sys.path.insert(0, os.path.join(HERE, "..", "heatpump"))
import autsim                                                 # noqa: E402
from autsim import Code, Instance                             # noqa: E402

CLK = dict.fromkeys(("HOUR", "MINUTE", "SECOND", "WDAY", "DATE", "MONTH"), 1.0); CLK["TCYC"] = 1.0
DH = next(d for d in ("dh-ex2", "../public/example-dh-ex2") if os.path.exists(os.path.join(EX, d, "wrong_state.py")))
AFTER = 3600


def find(code, name):
    return next(n for n in code.by_name if n.split("/")[-1] == name)


def case(title, ctl, sim, to_sim, to_ctl, ctl_in, sim_in, sig, plant, pin, unit, idle, live, wrongs, warm, hold, sides):
    """idle / live: what is set until / from the release: an input of the program, '#' its operator value, '@' the model's"""
    C, S = (Code(os.path.join(EX, f + ".aut")) for f in (ctl, sim))
    pc, ps = ({x.name[i].split("/")[-1]: i for i in x.inputs} for x in (C, S))

    def run(side, wrong, n):
        c, s, out = Instance(C, "ctl"), Instance(S, "sim"), []
        for x, pins, values in ((c, pc, ctl_in), (s, ps, sim_in)):
            for k, v in values.items():
                x.ext[pins[k]] = float(v)
        for k in range(-warm - hold, AFTER):
            for a, b in to_ctl.items():
                c.ext[pc[a]] = s.get(b)
            for a, v in (idle if -hold <= k < 0 else live).items():
                if a[0] == "#":
                    c.set(a[1:], v)
                elif a[0] == "@":
                    s.set(a[1:], v)
                else:
                    c.ext[pc[a]] = float(v)
            if (side == "before" and -n <= k < 0) or (side == "after" and 0 <= k < n):
                c.ext[pc[pin]] += wrong
            C.step(c.v, c.st, c.ext, CLK)
            for a, b in to_sim.items():
                s.ext[ps[a]] = c.get(b)
            S.step(s.v, s.st, s.ext, CLK)
            if k >= 0:
                out.append((c.get(sig), s.get(plant)))
        return out
    twin = run("", 0, 0)
    for side in sides:
        for wrong in wrongs:
            for n in (1, 2, 10):
                a = run(side, wrong, n)
                d = [x[0] - y[0] for x, y in zip(a, twin)]
                t = [x[1] - y[1] for x, y in zip(a, twin)]
                lag = int(autsim.SHR_DELAY and "= SHR" in open(os.path.join(EX, ctl + ".aut"), encoding="utf-8").read())      # seen one cycle later
                late = d[n + lag:] if side == "after" else d[lag:]        # not the P part of the wrong reading itself
                print(f"{title:36s} {side:6s} {wrong:+4d} {n:6d}  {max(late, key=abs):+12.1f}  {sum(abs(x) > 1 for x in d):9d}"
                      f"  {max(t, key=abs):+9.1f} {unit}", flush=True)


def wild(title, ctl, sim, to_sim, to_ctl, ctl_in, sim_in, sig, plant, pin, unit, bad, warm, wrongs):
    """One wrong reading, then the sensor out of range (`bad`) for 3 or 600 s; bad None: the door of the stair open instead"""
    C, S = (Code(os.path.join(EX, f + ".aut")) for f in (ctl, sim))
    pc, ps = ({x.name[i].split("/")[-1]: i for i in x.inputs} for x in (C, S))

    def run(wrong, last):
        c, s, out = Instance(C, "ctl"), Instance(S, "sim"), []
        for x, pins, values in ((c, pc, ctl_in), (s, ps, sim_in)):
            for k, v in values.items():
                x.ext[pins[k]] = float(v)
        for k in range(-warm, last + AFTER):
            for a, b in to_ctl.items():
                c.ext[pc[a]] = s.get(b)
            if k == -1:
                c.ext[pc[pin]] += wrong
            if bad is None:                                   # the program sees the door one cycle later
                s.set("Test/Door_Open", 1 if -1 <= k < last - 1 else 0)
            elif 0 <= k < last:
                c.ext[pc[pin]] = float(bad)
            C.step(c.v, c.st, c.ext, CLK)
            for a, b in to_sim.items():
                s.ext[ps[a]] = c.get(b)
            S.step(s.v, s.st, s.ext, CLK)
            if k >= 0:
                out.append((c.get(sig), s.get(plant)))
        return out
    for last in (3, 600):
        twin = run(0, last)
        for wrong in wrongs:
            a = run(wrong, last)
            d, t = ([x[i] - y[i] for x, y in zip(a, twin)] for i in (0, 1))
            print(f"{title:28s} {wrong:+4d} {last:9d} {twin[0][0]:8.0f}  {max(d, key=abs):+12.1f} {d[last - 1]:+14.1f}  "
                  f"{sum(abs(x) > 1 for x in d):9d}  {max(t, key=abs):+9.1f} {unit}", flush=True)


def outdoor():
    """The heat pump plant keeps the last good outdoor value while the sensor is lost: here that value is a wrong one."""
    C = Code(os.path.join(EX, "heatpump", "Ctl.aut")); p = {C.name[i].split("/")[-1]: i for i in C.inputs}
    base = dict(Warp=1, Hf=12, Wday=2, T_Sup=38, B1=45, B2=43, B3=41, B4=40, D1=60, D2=55, HP01_Avail=1, HP02_Avail=1,
                HP01_TCi=35, HP02_TCi=35, **{"Ok_" + k: 1 for k in ("B1", "B2", "B3", "B4", "D1", "D2", "Out")})
    print("\nHeat pump plant, outdoor 0 degC, sensor lost for an hour right after one wrong reading: heating curve then")
    for wrong in (0, 3, 10, -10):
        x = Instance(C, "Ctl")
        for k, v in base.items():
            x.ext[p[k]] = float(v)
        for k in range(3700):
            x.ext[p["T_Out"]] = float(0 if k < 99 else wrong if k == 99 else -99)
            C.step(x.v, x.st, x.ext, CLK)
        print(f"  wrong by {wrong:+4d} K: {x.get('Curve/T_Curve'):5.1f} degC")


def pida_kept(full):
    """PIDA that keeps the error of the last cycle in mode 1 while it is forced"""
    def f(s, i, mv, sp, mode, *rest):
        old = s["pid"].get(i); y = full(s, i, mv, sp, mode, *rest)
        if int(mode) != 1 and old is not None:
            s["pid"][i] = old
        return y
    return f


if __name__ == "__main__":
    K, both, first = (3, 10, -3, -10), ("after", "before"), ("after",)
    print("One wrong reading at the release of a loop, beside an undisturbed twin. Offline interpreter, not EBO.")
    print("loop, release                        when   wrong  cycles  output off %  > 1 % for s  plant off")
    room = ("confroom/Room", "confroom/RoomSim", {"VAV_SP": find(Code(os.path.join(EX, "confroom", "Room.aut")), "VAV_Cmd"),
            "HV": "Ctrl/HV_Cmd", "CV": "Ctrl/CV_Cmd"}, {k: "Model/" + k for k in ("T", "RH", "CO2", "Flow", "Damper")},
            dict(PIR=1, Sched=1, AHU_Run=1, T_Sup=18, P_Duct=80), dict(T_Sup=18, P_Duct=80, OT=-15, RH_Base=30, CO2_Out=420),
            "Ctrl/HV_Cmd", "Model/T_Room", "T")
    case("room heating, sensor back", *room, "K", {"T": -40}, {}, K, 20000, 60, first)
    case("room heating, manual to auto", *room, "K", {"#Set/HV_Man": 30}, {"#Set/HV_Man": -1}, K, 20000, 60, both)
    sub = ("apartments/Sub", "apartments/SubSim", dict(TV1="TV1/TV1_Cmd", TV2="DHW/TV2_Cmd", P1="TV1/P1_Cmd", P2="DHW/P2_Cmd"),
           {k: "Model/" + k for k in "TS TR TRP TDHW Main_M DHW_M R_AN R_AS R_BN R_BS R_CN R_CS".split()},
           dict(OT=-5, Hour=12, WDay=2, Day_Num=1, Month_Num=1, Hour_Num=1, Warp=1), dict(Warp=1, T_A11=21, F_A11=2, H_A11=1))
    tv1 = sub + ("TV1/TV1_Cmd", "Model/TS_True", "TS", "K")
    case("apartments supply, sensor back", *tv1, {"TS": -50}, {}, K, 30000, 60, first)
    case("apartments supply, manual to auto", *tv1, {"#TV1/TV1_Man": 30}, {"#TV1/TV1_Man": -1}, K, 30000, 60, both)
    case("apartments hot water, sensor back", *sub, "DHW/TV2_Cmd", "Model/TDHW", "TDHW", "K", {"TDHW": -50}, {}, K, 9000, 60, first)
    case("apartments fan, sensor back", "apartments/Fan", "apartments/FanSim", {"Speed": "Ctrl/Speed_Cmd", "Run": "Ctrl/Run_Cmd"},
         {"P": "Model/P"}, dict(Hour=12, Warp=1), {}, "Ctrl/Speed_Cmd", "Model/P", "P", "Pa", {"P": -100}, {}, (20, 50, -20, -50),
         900, 60, first)
    case("stair fan, door closes", "firematrix/Stair", "firematrix/StairSim", {"Speed": "Ctrl/Speed"},
         {"DP": "Model/DP", "Door": "Model/Door"}, {"Run": 1}, {"Fan_Fb": 1}, "Ctrl/Speed", "Model/DP", "DP", "Pa",
         {"@Test/Door_Open": 1}, {"@Test/Door_Open": 0}, (10, 30, -10, -30), 900, 60, both)
    dc, ds = (Code(os.path.join(EX, DH, f)) for f in ("DH-ex2.aut", "DH-ex2-SIM.aut"))
    to_ctl = {a: find(ds, b) for a, b in dict(TE1_IN="TE1", TE2A_IN="TE2A", TE2B_IN="TE2B", P1_FLT_IN="P1_TRIP",
                                             P2_FLT_IN="P2_TRIP").items()}
    to_sim = {a: find(dc, b) for a, b in dict(TV1_IN="TV1", TV2_IN="TV2", P1_IN="P1_RUN", P2_IN="P2_RUN").items()}
    full = autsim._pida
    for memory, law in (("yes", full), ("no", pida_kept(full))):
        autsim._pida = law
        for name, en, tv, te, te_in in (("heating", "HEAT_ENABLE", "TV2", "TE2A", "TE2A_IN"),
                                        ("hot water", "DHW_ENABLE", "TV1", "TE1", "TE1_IN")):
            case(f"dh-ex2 {name} on, memory {memory}", DH + "/DH-ex2", DH + "/DH-ex2-SIM", to_sim, to_ctl, {}, {}, find(dc, tv),
                 find(ds, te), te_in, "K", {"#" + find(dc, en): 0}, {"#" + find(dc, en): 1}, K, 9000, 600, both)
    autsim._pida = full
    print("\nOne wild reading in the last cycle before the sensor leaves its range (stair fan: before a door opens)")
    print("loop                         wild  outage s   twin %  output off %  at its end %  > 1 % for s  plant off")
    wild("room heating", *room, "K", -40, 20000, (10, -10))
    wild("apartments supply", *sub, "TV1/TV1_Cmd", "Model/TS_True", "TS", "K", -50, 30000, (10, -10))
    wild("apartments hot water", *sub, "DHW/TV2_Cmd", "Model/TDHW", "TDHW", "K", -50, 9000, (10, -10))
    wild("apartments fan", "apartments/Fan", "apartments/FanSim", {"Speed": "Ctrl/Speed_Cmd", "Run": "Ctrl/Run_Cmd"},
         {"P": "Model/P"}, dict(Hour=12, Warp=1), {}, "Ctrl/Speed_Cmd", "Model/P", "P", "Pa", -100, 900, (50, -50))
    wild("stair fan, door open", "firematrix/Stair", "firematrix/StairSim", {"Speed": "Ctrl/Speed"},
         {"DP": "Model/DP", "Door": "Model/Door"}, {"Run": 1}, {"Fan_Fb": 1}, "Ctrl/Speed", "Model/DP", "DP", "Pa", None, 900,
         (30, 10, -10, -30))
    outdoor()
