"""hplib.py - a thin layer over the skill's aut.Program for the heat pump plant programs (same idea as
../firematrix/firelib.py and ../apartments/aptlib.py, rewritten for this example).

Rules enforced before aut.py sees an expression (skill findings, "The .aut format" and "Step chain"):
  - at most 60 characters and 8 inputs;
  - capital letter = analog input, lower case = binary input;
  - capitals before lower case in the alphabet (A B C ... p q s t), else the editor wires the pins in another order;
  - no unary minus in an expression: a negative number is written (0-5). A negative PARAMETER (PVR (-5)) is used:
    production programs carry CURVE (1,-20,...) parameters.

PLANT TIME. Every timer, lag, ramp, integral and counter runs on the warped cycle time dt = TCYC x Warp (Warp an
input bound to the Site program; below 1 or unbound counts as 1). `use_dt(sig)` sets the dt signal of a program;
every helper below takes it. Timers count on to a fixed cap, never stop at their delay: an operator who raises a
delay must not re-trigger anything (confroom lesson).
"""
import json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "..", "scripts")
sys.path.insert(0, SCRIPTS)
from aut import Program, expr_inputs                  # noqa: E402

CAP = 9999999                                          # timer cap, s plant time (115 days)
UNITS = {"degC": "°C", "%": "%", "Pa": "Pa", "s": "s", "": ""}
# Units without a known EBO code go into the block description (a unit text that is not a code was never tried).
NOCODE = {"K", "kW", "kWh", "kg", "kg/s", "l", "l/s", "min", "h", "c/kWh", "EUR", "Kmin", "d", "1"}


def load(name):
    return json.load(open(os.path.join(HERE, name)))


def num(v):
    return str(int(v)) if float(v) == int(v) else repr(float(v))


def checked(expr):
    if re.search(r"(^|[^A-Za-z0-9_)])-", expr):
        raise ValueError(f"{expr!r}: unary minus (write 0-x)")
    letters = expr_inputs(expr)
    if letters != sorted(letters):
        raise ValueError(f"{expr!r}: letters {letters}: capitals must come before lower case in the alphabet")
    if len(expr) > 60 or len(letters) > 8:
        raise ValueError(f"{expr!r}: {len(expr)} characters, {len(letters)} inputs (max 60 / 8)")
    return letters


class P:
    """Program with helpers. Every helper returns the block it made."""

    def __init__(self, title):
        self.p = Program(title)
        self._tcyc = {}
        self.dt = None

    def blk(self, typ, name="", params=(), ins=(), module="", public=None, unit="", desc="", **kw):
        if public is None:
            public = bool(name)
        if unit in NOCODE:
            desc, unit = (desc or unit), ""
        b = self.p.block(typ, name, params=list(params), unit=UNITS.get(unit, unit), desc=desc, public=public,
                         module=module, **kw)
        for pin, src in ins:
            self.p.wire(src, b, pin)
        return b

    def x(self, typ, expr, ins, name="", module="", public=None, unit=""):
        letters = checked(expr)
        if sorted(letters) != sorted(ins):
            raise ValueError(f"{expr!r}: letters {letters}, given {sorted(ins)}")
        return self.blk(typ, name, [expr], list(ins.items()), module, public, unit)

    def xr(self, expr, ins, name="", module="", unit="", public=None):
        return self.x("XPR", expr, ins, name, module, public, unit)

    def xb(self, expr, ins, name="", module="", public=None):
        return self.x("XPB", expr, ins, name, module, public)

    def xi(self, expr, ins, name="", module="", public=None):
        return self.x("XPI", expr, ins, name, module, public)

    def ri(self, name, module="Inputs", unit=""):
        return self.blk("RI", name, [], module=module, public=True, unit=unit)

    def bi(self, name, module="Inputs"):
        return self.blk("BI", name, [], module=module, public=True)

    def pvr(self, name, value, module="Set", unit=""):
        return self.blk("PVR", name, [value], module=module, public=True, unit=unit, rw=True, backup=True)

    def pvi(self, name, value, module="Set"):
        return self.blk("PVI", name, [int(value)], module=module, public=True, rw=True, backup=True)

    def pvb(self, name, value, module="Set"):
        return self.blk("PVB", name, [1 if value else 0], module=module, public=True, rw=True, backup=True)

    def k(self, value, module):
        return self.blk("OpR", "", [value], module=module, public=False)

    def tcyc(self, module):
        if module not in self._tcyc:
            self._tcyc[module] = self.blk("TCYC", "", [], module=module, public=False)
        return self._tcyc[module]

    def use_warp(self, warp, module="Inputs"):
        """dt = TCYC x Warp, plant seconds per cycle (Warp below 1 or not yet bound counts as 1)."""
        self.dt = self.xr("B<1?A:A*B", {"A": self.tcyc(module), "B": warp}, "dt", module, "s")
        return self.dt

    def prev(self, sig, init=0, module="", binary=False, backup=None):
        d = self.blk("DELB" if binary else "DELR", "", [init], module=module, public=False, backup=backup)
        self.p.wire(sig, d)
        return d

    # --- time (plant time) --------------------------------------------------------------------------------------
    def timer(self, run, name, module, init=0, public=None):
        """Plant seconds the binary `run` has been true (0 while false), counting on to CAP."""
        prev = self.blk("DELR", "", [init], module=module, public=False)
        t = self.xr(f"s?(B<{CAP}?B+C:B):0", {"s": run, "B": prev, "C": self.dt}, name, module, "s",
                    public=bool(name) if public is None else public)
        self.p.wire(t, prev)
        return t

    def since(self, pulse, name, module, init=CAP, public=None):
        """Plant seconds since the binary pulse (0 in that cycle), counting on to CAP."""
        prev = self.blk("DELR", "", [init], module=module, public=False)
        t = self.xr(f"s?0:(B<{CAP}?B+C:B)", {"s": pulse, "B": prev, "C": self.dt}, name, module, "s",
                    public=bool(name) if public is None else public)
        self.p.wire(t, prev)
        return t

    def on_delay(self, cond, delay, name, module, public=True):
        """`cond` held true at least `delay` plant seconds (a number or a signal) -> true."""
        t = self.timer(cond, f"{name}_T" if name and public else "", module)
        if isinstance(delay, (int, float)):
            return self.xb(f"k&(A>={num(delay)})", {"k": cond, "A": t}, name, module, public=public)
        return self.xb("k&(A>=B)", {"k": cond, "A": t, "B": delay}, name, module, public=public)

    def changed(self, sig, module, binary=False):
        p = self.prev(sig, 0, module, binary=binary)
        if binary:
            return self.xb("s^t", {"s": sig, "t": p}, "", module, public=False)
        return self.xb("A!=B", {"A": sig, "B": p}, "", module, public=False)

    def edge(self, sig, module, falling=False):
        p = self.prev(sig, 0, module, binary=True)
        if falling:
            return self.xb("!s&t", {"s": sig, "t": p}, "", module, public=False)
        return self.xb("s&!t", {"s": sig, "t": p}, "", module, public=False)

    def latch(self, setc, reset, name, module, public=None, init=0):
        """(set | before) & !reset; set wins."""
        p = self.blk("DELB", "", [init], module=module, public=False)
        y = self.xb("s|(p&!t)", {"s": setc, "p": p, "t": reset}, name, module, public)
        self.p.wire(y, p)
        return y

    def hold(self, value, take, name, module, init=0, unit="", public=None):
        return self.blk("SHR", name, [init], [("D", value), ("c", take)], module=module,
                        public=bool(name) if public is None else public, unit=unit)

    def keep(self, value, good, name, module, init=0, unit="", public=None):
        """The value while it is good, else the last good one (kept over a restart). The good value does not go through the
        sample and hold: on the server that block shows its sample a cycle later, and a control loop would get the delay."""
        last = self.blk("SHR", "", [init], [("D", value), ("c", good)], module=module, public=False, backup=True)
        return self.xr("s?A:B", {"A": value, "B": last, "s": good}, name, module, unit, public=public)

    def lag(self, src, tau, init, name, module, unit="", public=None):
        """First-order lag on plant time, stable for any dt (alpha = min(1, dt / tau)); tau a number or a signal."""
        prev = self.blk("DELR", "", [init], module=module, public=False)
        if isinstance(tau, (int, float)):
            y = self.xr(f"B+(A-B)*(C<{num(tau)}?C/{num(tau)}:1)", {"A": src, "B": prev, "C": self.dt}, name, module,
                        unit, public=public)
        else:
            y = self.xr("B+(A-B)*(C<D?C/D:1)", {"A": src, "B": prev, "C": self.dt, "D": tau}, name, module, unit,
                        public=public)
        self.p.wire(y, prev)
        return y

    def acc(self, value, cond, reset, name, module, scale=1.0, unit="", backup=True, public=None):
        """Integral over plant time: sum of value x dt x scale while cond, 0 on reset (a binary or None)."""
        p = self.blk("DELR", "", [0], module=module, public=False, backup=backup)
        sc = "" if scale == 1 else f"*{num(scale)}"
        ins = {"A": value, "B": p, "C": self.dt}
        if cond is not None:
            ins["t"] = cond
        if reset is not None:
            ins["u"] = reset
        core = f"B+A*C{sc}"
        if cond is not None:
            core = f"(t?{core}:B)"
        e = f"u?0:{core}" if reset is not None else core
        y = self.xr(e, ins, name, module, unit, public=bool(name) if public is None else public)
        self.p.wire(y, p)
        return y

    def pi(self, sp, mv, kp, ti, umin, umax, run, track, name, module, reverse=False, unit="%"):
        """Velocity-form PI on plant time that tracks its FINAL command: u = clamp(u_prev + Kp (de + e dt / Ti)),
        e = SP - MV (reverse: MV - SP). Not running: the output is `track` (a signal), and the next start
        continues from it without a bump. kp, ti, umin, umax are signals. A ti of 0 or less, or not a number, stops the
        integral part (X/0 = X on a server: 0 gave the fastest one)."""
        M = module
        e = self.xr("B-A" if reverse else "A-B", {"A": sp, "B": mv}, f"{name}_E", M, "K", public=False)
        ep = self.prev(e, 0, M)
        up = self.blk("DELR", "", [0], module=M, public=False)
        du = self.xr("A*(B-C+(E>0?B*D/E:0))", {"A": kp, "B": e, "C": ep, "D": self.dt, "E": ti}, "", M, public=False)
        raw = self.xr("A+B", {"A": up, "B": du}, "", M, public=False)
        # written so that a raw value that is not a number gives umin: it would stay in the memory
        y = self.xr("s?(A>B?(A<C?A:C):B):D", {"A": raw, "B": umin, "C": umax, "D": track, "s": run}, name, M, unit)
        self.p.wire(y, up)
        return y

    # --- many inputs ------------------------------------------------------------------------------------------
    def tree(self, srcs, op, module, name="", unit=""):
        """Sum ('+'), max or min of any number of analog signals."""
        level = list(srcs)
        while True:
            n = 8 if op == "+" else 2
            parts = [level[i:i + n] for i in range(0, len(level), n)]
            last = len(parts) == 1
            nxt = []
            for p in parts:
                nm = name if last else ""
                if len(p) == 1:
                    nxt.append(p[0]); continue
                if op == "+":
                    nxt.append(self.xr("+".join("ABCDEFGH"[:len(p)]), dict(zip("ABCDEFGH", p)), nm, module, unit,
                                       public=bool(nm)))
                else:
                    e = "A>B?A:B" if op == "max" else "A<B?A:B"
                    nxt.append(self.xr(e, {"A": p[0], "B": p[1]}, nm, module, unit, public=bool(nm)))
            level = nxt
            if last:
                if name and not getattr(level[0], "name", ""):
                    return self.xr("A", {"A": level[0]}, name, module, unit)
                return level[0]

    def any_of(self, srcs, module, name=""):
        """OR of binaries."""
        L = "pqrstuvw"
        level = list(srcs)
        while True:
            parts = [level[i:i + 8] for i in range(0, len(level), 8)]
            last = len(parts) == 1
            level = [p[0] if len(p) == 1 and not (last and name) else
                     self.xb("|".join(L[:len(p)]), dict(zip(L, p)), name if last else "", module,
                             public=bool(name) and last) for p in parts]
            if last:
                return level[0]

    def retype(self):
        """No integer through a one-cycle delay or sample: an XPI into a DELR / SHR arrives as raw bits on the
        server (1 -> 1.4e-45; skill findings); real loops are proven, DELI was not. So an XPI feeding a
        DELR / SHR becomes an XPR (small codes are exact in a real)."""
        from aut import _b
        for b in self.p.all_blocks():
            if b.typ in ("DELI", "SHI"):
                b.typ = {"DELI": "DELR", "SHI": "SHR"}[b.typ]
        for s, d, _pin in self.p.wires:
            src = _b(s)
            if getattr(src, "typ", "") == "XPI" and d.typ in ("DELR", "SHR"):
                src.typ = "XPR"

    def save(self, path):
        self.retype()
        problems = self.p.check()
        if problems:
            raise SystemExit(f"{path}: check: " + "; ".join(map(str, problems[:10])))
        self.p.save(path)
        return path


def public(prog):
    """{signal path: block type} of the named public blocks (for the harness and the README)."""
    return {b.full_name.replace("\\", "/"): b.typ for b in prog.p.all_blocks()
            if b.public and b.name and b.typ != "ALARM"}
