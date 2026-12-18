"""firelib.py - a thin layer over the skill's aut.Program for the fire matrix programs (same idea as
../apartments/aptlib.py and ../confroom/roomlib.py, rewritten for this example).

Rules enforced before aut.py sees an expression (skill findings, "The .aut format" and "Step chain"):
  - at most 60 characters and 8 inputs;
  - capital letter = analog input, lower case = binary input;
  - capitals before lower case in the alphabet (A B C ... p q s t), else the editor wires the pins in another order;
  - no unary minus: a negative number is written (0-1).
Timers count the program's own cycle time (TCYC), so the same logic runs at 1 s (engine) and 0.1 s (dampers).
Every timer counts on to a fixed cap, never stops at its delay: an operator who raises a delay must not re-trigger
anything (confroom lesson: an off-delay stopped at its delay re-occupied an empty room when the delay was raised).
"""
import json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "..", "scripts")
sys.path.insert(0, SCRIPTS)
from aut import Program, expr_inputs                  # noqa: E402

CAP = 99999                                            # timer cap, s (zone state packs time below 100000)
UNITS = {"%": "%", "Pa": "Pa", "s": "s", "": ""}


def load(name):
    return json.load(open(os.path.join(HERE, name)))


def num(v):
    return str(int(v)) if float(v) == int(v) else repr(float(v))


def no_mod(expr):
    """`x%n` -> `(x-INT(x/n)*n)`. On the server `%` works in 16-bit signed integers (probe: 100973 % 100000 =
    -30099, 65535 % 10 = -1) while INT() of a real is exact, so every remainder is written with INT."""
    while "%" in expr:
        i = expr.index("%")
        j = i
        if expr[j - 1] == ")":                                   # (..) or INT(..) before the %
            depth = 0
            while True:
                j -= 1
                depth += expr[j] == ")"
                depth -= expr[j] == "("
                if depth == 0:
                    break
            while j > 0 and expr[j - 1].isalpha():
                j -= 1
        else:
            while j > 0 and (expr[j - 1].isalnum() or expr[j - 1] == "_"):
                j -= 1
        k = i + 1
        while k < len(expr) and expr[k].isdigit():
            k += 1
        x, n = expr[j:i], expr[i + 1:k]
        if not n:
            raise ValueError(f"{expr!r}: % needs a constant divisor")
        expr = expr[:j] + f"({x}-INT({x}/{n})*{n})" + expr[k:]
    return expr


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

    def blk(self, typ, name="", params=(), ins=(), module="", public=None, unit="", desc="", **kw):
        if public is None:
            public = bool(name)
        b = self.p.block(typ, name, params=list(params), unit=UNITS.get(unit, unit), desc=desc, public=public,
                         module=module, **kw)
        for pin, src in ins:
            self.p.wire(src, b, pin)
        return b

    def x(self, typ, expr, ins, name="", module="", public=None, unit=""):
        expr = no_mod(expr)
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

    def prev(self, sig, init=0, module="", binary=False):
        d = self.blk("DELB" if binary else "DELR", "", [init], module=module, public=False)
        self.p.wire(sig, d)
        return d

    # --- time ------------------------------------------------------------------------------------------------
    def timer(self, run, name, module, init=0, public=None):
        """Seconds the binary `run` has been true (0 while false), counting on to CAP."""
        prev = self.blk("DELR", "", [init], module=module, public=False)
        t = self.xr(f"s?(B<{CAP}?B+C:B):0", {"s": run, "B": prev, "C": self.tcyc(module)}, name, module, "s",
                    public=bool(name) if public is None else public)
        self.p.wire(t, prev)
        return t

    def since(self, changed, name, module, init=CAP, public=None):
        """Seconds since the binary pulse `changed` (0 in that cycle), counting on to CAP."""
        prev = self.blk("DELR", "", [init], module=module, public=False)
        t = self.xr(f"s?0:(B<{CAP}?B+C:B)", {"s": changed, "B": prev, "C": self.tcyc(module)}, name, module, "s",
                    public=bool(name) if public is None else public)
        self.p.wire(t, prev)
        return t

    def on_delay(self, cond, delay, name, module, public=True):
        """`cond` held true longer than `delay` (a number or a signal) -> true. The timer counts on to CAP."""
        t = self.timer(cond, f"{name}_T" if name and public else "", module)
        if isinstance(delay, (int, float)):
            return self.xb(f"k&(A>{num(delay)})", {"k": cond, "A": t}, name, module, public=public)
        return self.xb("k&(A>B)", {"k": cond, "A": t, "B": delay}, name, module, public=public)

    def changed(self, sig, module, binary=False):
        p = self.prev(sig, 0, module, binary=binary)
        if binary:
            return self.xb("s^t", {"s": sig, "t": p}, "", module, public=False)
        return self.xb("A!=B", {"A": sig, "B": p}, "", module, public=False)

    def edge(self, sig, module):
        p = self.prev(sig, 0, module, binary=True)
        return self.xb("s&!t", {"s": sig, "t": p}, "", module, public=False)

    def pulse_hold(self, trig, hold, name, module):
        """True for `hold` s after a rising edge of `trig` (a refused reset shown long enough to be seen)."""
        t = self.since(self.edge(trig, module), "", module, public=False)
        return self.xb(f"A<{num(hold)}", {"A": t}, name, module)

    def latch(self, setc, reset, name, module, public=None):
        """(set | before) & !reset; set wins."""
        p = self.blk("DELB", "", [0], module=module, public=False)
        y = self.xb("s|(p&!t)", {"s": setc, "p": p, "t": reset}, name, module, public)
        self.p.wire(y, p)
        return y

    def hold(self, value, take, name, module, init=0, unit="", public=None):
        return self.blk("SHR", name, [init], [("D", value), ("c", take)], module=module,
                        public=bool(name) if public is None else public, unit=unit)

    # --- many inputs ------------------------------------------------------------------------------------------
    def any_of(self, srcs, test, module, name=""):
        """Binary OR over analog signals compared with `test` (e.g. '=1', '>0'), or over binaries (test None)."""
        if not srcs:
            raise ValueError("any_of: nothing")
        L = "ABCDEFGH" if test else "pqrstuvw"
        level, first = list(srcs), True
        while True:
            parts = [level[i:i + 8] for i in range(0, len(level), 8)]
            last = len(parts) == 1
            nxt = []
            for p in parts:
                ls = L if first else "pqrstuvw"
                e = "|".join(f"{c}{test}" if (first and test) else c for c in ls[:len(p)])
                nxt.append(self.xb(e, dict(zip(ls, p)), name if last else "", module, public=bool(name) and last))
            level, first = nxt, False
            if last:
                return level[0]

    def tree(self, srcs, op, module, name="", unit=""):
        """Sum ('+') or max ('max') or min ('min') of any number of analog signals, <= 4 or 8 per block."""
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

    def mux(self, sel, values, module, name="", base=1):
        """values[i] where the analog `sel` = base + i (last value otherwise); values are signals."""
        if len(values) > 7:
            raise ValueError("mux: at most 7 values")
        L = "BCDEFGH"
        e = L[len(values) - 1]
        for i in range(len(values) - 2, -1, -1):
            e = f"A={base + i}?{L[i]}:({e})" if i < len(values) - 2 else f"A={base + i}?{L[i]}:{e}"
        return self.xr(e, dict([("A", sel)] + list(zip(L, values))), name, module, public=bool(name))

    def retype(self):
        """No integer through a one-cycle delay or sample. An XPI wired into a DELR / SHR reaches it as raw bits
        (1 -> 1.4e-45, seen live); every real loop (XPR -> DELR, the timers) works, DELI was not proven. So an XPI feeding a DELR / SHR becomes an XPR (its values are small codes,
        exact in a real), and a DELI / SHI made earlier becomes DELR / SHR again."""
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
