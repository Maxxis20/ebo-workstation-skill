#!/usr/bin/env python3
"""judge.py - the twin run of the apartment block's loops judged against the plain law.

    python3 judge.py <trace.txt>            the server's trace
    python3 judge.py --offline <dir>        the same programs and bindings (out dir of make_twin.py) in ../../heatpump/autsim.py, NOT EBO
"""
import json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "heatpump")]
from events import EVENTS, END, FAN                                  # noqa: E402
PT = {k: ({"TV1": "Plain/Ctrl/TV1", "TV2": "Plain/Ctrl/TV2", "Fan": "Plain/Ctrl/Speed"} if k == "P" else
          {"TV1": "Sub/TV1/TV1_Cmd", "TV2": "Sub/DHW/TV2_Cmd", "Fan": "Fan/Ctrl/Speed_Cmd", "HL": "Sub/TV1/HL_Trip"}) for k in "NOP"}
for v in PT.values():
    v.update(TS="SubSim/Model/TS_True", TDHW="SubSim/Model/TDHW", Pa="FanSim/Model/P")
ROWS = lambda get: {f"{k}{n}": get(f"{k}/{p}") for k in PT for n, p in PT[k].items()}


def hole(times, a, b, limit=25):
    """The first stretch longer than limit s of the program's own clock without a row that touches a..b, or None. A row comes every 10 s: one lost
    row is allowed, two are not. A hole can hide a fault as well as make one, so such a window is not judged. A late row is no hole here."""
    t = sorted(times)
    return next(((x, y) for x, y in zip([a] + t, t + [b]) if y - x > limit and y > a and x < b), None)


def server(path):
    rows, cur = [], {}
    for line in open(path, encoding="utf-8", errors="replace"):
        m = re.match(r"\S* ?\S*?AT/(\S+) (\S+)\s*$", line)
        if not m:
            continue
        n, v = m[1], m[2]
        if n in cur:                                      # the next round has begun (some values come before Time)
            rows.append(cur); cur = {}
        cur[n] = {"true": 1.0, "false": 0.0}.get(v.lower()) if v.lower() in ("true", "false") else float(v)
    rows.append(cur)
    need = {f"{k}/{p}" for k in PT for p in PT[k].values()} | {"Drv/Out/Time"}
    good = [r for r in rows if need <= set(r)]
    print(f"{len(rows)} rounds, {len(rows) - len(good)} incomplete and dropped")
    return [dict(ROWS(r.get), t=r["Drv/Out/Time"]) for r in good]


def offline(d, phase=0):
    from autsim import Code, Instance
    clk = dict.fromkeys(("HOUR", "MINUTE", "SECOND", "WDAY", "DATE", "MONTH"), 1.0); clk["TCYC"] = 1.0
    code = {n: Code(os.path.join(d, n + ".aut")) for n in ("Drv", "SubN", "SubO", "FanN", "FanO", "Plain", "SubSim", "FanSim")}
    prog = {"Drv": Instance(code["Drv"], "Drv")}
    for k in "NOP":
        for n in (("Plain",) if k == "P" else ("Sub", "Fan")) + ("SubSim", "FanSim"):
            prog[f"{k}/{n}"] = Instance(code[n + k if n in ("Sub", "Fan") else n], n)
    link = []
    for mod, pin, src in json.load(open(os.path.join(d, "binds.json"))):
        dst = "/".join(mod.split("/")[1:-1]); s = src.split("/AT/")[1]
        sp = next(p for p in prog if s.startswith(p + "/"))
        c = prog[dst].code if hasattr(prog[dst], "code") else code[dst.split("/")[-1] + (dst[0] if dst.split("/")[-1] in ("Sub", "Fan") else "")]
        link.append((prog[dst], c.by_name["Inputs/" + pin], prog[sp], s[len(sp) + 1:]))
    step = {p: (code[p.split("/")[-1] + (p[0] if p.split("/")[-1] in ("Sub", "Fan") else "")], i) for p, i in prog.items()}
    out = []
    for t in range(1, END + 1):
        for a, mode in FAN:
            if t == a:
                for k in "NO":
                    prog[f"{k}/Fan"].set("Set/Mode_Ovr", mode)
        vals = [(i, pin, s.get(n)) for i, pin, s, n in link]
        for i, pin, v in vals:
            i.ext[pin] = v
        for c, i in step.values():
            c.step(i.v, i.st, i.ext, clk)
        if t % 10 == phase:
            get = lambda n: next(prog[p].get(n[len(p) + 1:]) for p in prog if n.startswith(p + "/"))
            out.append(dict(ROWS(get), t=float(t)))
    return out


def report(rows):
    t = [r["t"] for r in rows]
    print(f"plant time {t[0]:.0f} to {t[-1]:.0f} s, longest gap {max(b - a for a, b in zip(t, t[1:])):.0f} s")
    print("N = this program, O = the older one, P = the plain law. Differences to P from 3 s after a wrong reading of up to 10 s (events, sensor lost: from the start) to 30 s before the next one of the same loop (fan off: from 3 s after it runs again), lowest .. highest.")
    print(f"{'event':42s} {'N valve/fan %':>17s} {'N plant':>17s}    {'O valve/fan %':>17s} {'O plant':>17s}   high limit latched N / O at the end")
    loop = {"TS": ("TV1", "TS"), "Shift": ("TV1", "TS"), "TDHW": ("TV2", "TDHW"), "P": ("Fan", "Pa"), "Fan": ("Fan", "Pa")}
    ev = [(4800, 2400, s, None, f"settled, {n}, 80 to 120 min") for s, n in (("TS", "supply"), ("TDHW", "hot water"), ("P", "fan"))] + [e for e in EVENTS if e[4]]
    for a, d, sig, _v, text in ev:
        same = [x[0] for x in EVENTS if x[4] and loop[x[2]] == loop[sig] and x[0] > a]
        end = min(min(same, default=END) - 30, a + d + 3000)
        w = [r for r in rows if a <= r["t"] <= end and not ((d <= 10 or sig == "Fan") and r["t"] < a + d + 3)]
        if not w:
            print(f"{text:42s} no rows"); continue
        h = hole(t, a, end)
        if h:
            print(f"{text:42s} NOT JUDGED: hole in the trace from {h[0]:.0f} to {h[1]:.0f} s"); continue
        c = []
        for k in "NO":
            for n in loop[sig]:
                x = [r[k + n] - r["P" + n] for r in w]; c.append(f"{min(x):+7.1f} .. {max(x):+6.1f}")
        print(f"{text:42s} {c[0]:>17s} {c[1]:>17s}    {c[2]:>17s} {c[3]:>17s}   " + (f"{w[-1]['NHL']:.0f} / {w[-1]['OHL']:.0f}" if sig == "TS" else ""))
    for k in "NO":
        x = next((r["t"] for r in rows if r[k + "HL"]), None)
        print(f"{k}: high limit first latched", "never" if x is None else f"at {x:.0f} s")


if __name__ == "__main__":
    report(offline(sys.argv[2]) if sys.argv[1] == "--offline" else server(sys.argv[1]))
