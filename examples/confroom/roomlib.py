"""roomlib.py - a thin layer over aut.Program for the conference room programs.

Expressions are checked for their letters (capital = analog input, lower case = binary input), length and input
count before aut.py sees them; timers are made from signals (DELR + TCYC) so that their times are operator values
that can be written while the program runs (a DELAY block's times are fixed parameters).
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "scripts"))
import aut                                            # noqa: E402
from aut import Program, expr_inputs                  # noqa: E402

RH = "0x170001"                                        # % Rh (unit code: findings, "Unit codes")
UNITS = {"degC": "°C", "C": "°C", "%": "%", "ppm": "ppm", "Pa": "Pa", "s": "s", "%Rh": RH, "": ""}


class P:
    """Program with helpers. Every helper returns the block it made."""

    def __init__(self, title):
        self.p = Program(title)
        self._tcyc = {}

    def u(self, unit):
        return UNITS.get(unit, unit)

    def blk(self, typ, name="", params=(), ins=(), module="", public=None, unit="", **kw):
        if public is None:
            public = bool(name)
        b = self.p.block(typ, name, params=list(params), unit=self.u(unit), public=public, module=module, **kw)
        for pin, src in ins:
            self.p.wire(src, b, pin)
        return b

    def x(self, typ, expr, ins, name="", module="", public=None, unit=""):
        letters = expr_inputs(expr)
        if sorted(letters) != sorted(ins):
            raise ValueError(f"{expr!r}: letters {letters}, given {sorted(ins)}")
        if len(expr) > 60 or len(letters) > 8:
            raise ValueError(f"{expr!r}: too long ({len(expr)} characters, {len(letters)} inputs)")
        return self.blk(typ, name, [expr], list(ins.items()), module, public, unit)

    def xr(self, expr, ins, name="", module="", unit="", public=None):
        return self.x("XPR", expr, ins, name, module, public, unit)

    def xb(self, expr, ins, name="", module="", public=None):
        return self.x("XPB", expr, ins, name, module, public)

    # --- inputs, outputs, set values -------------------------------------------------------------------------
    def ri(self, name, unit="", module="Inputs"):
        return self.blk("RI", name, [], module=module, public=True, unit=unit)

    def bi(self, name, module="Inputs"):
        return self.blk("BI", name, [], module=module, public=True)

    def ro(self, name, src, unit="", module="Outputs"):
        return self.blk("RO", name, [], [(0, src)], module=module, public=True, unit=unit)

    def pvr(self, name, value, unit="", module="Set"):
        """Operator value: public, writable, kept over a power failure (flag 7)."""
        return self.blk("PVR", name, [value], module=module, public=True, unit=unit, rw=True, backup=True)

    def pvb(self, name, value, module="Set"):
        return self.blk("PVB", name, [1 if value else 0], module=module, public=True, rw=True, backup=True)

    # --- signal blocks ---------------------------------------------------------------------------------------
    def tcyc(self, module):
        """Cycle time in seconds (one block per module keeps the wires short)."""
        if module not in self._tcyc:
            self._tcyc[module] = self.blk("TCYC", "", [], module=module, public=False)
        return self._tcyc[module]

    def on_delay(self, cond, delay, name, module):
        """Binary `cond` held true for `delay` seconds (a signal: an operator value) -> true.
        Timer t: 0 while cond is false, counts up by the cycle time while true, stops one step above the delay."""
        prev = self.blk("DELR", "", [0], module=module, public=False)
        t = self.x("XPR", "k?(B<=D?B+C:B):0", {"k": cond, "B": prev, "C": self.tcyc(module), "D": delay},
                   f"{name}_T", module, public=True, unit="s")
        self.p.wire(t, prev)
        return self.x("XPB", "k&(A>=B)", {"k": cond, "A": t, "B": delay}, name, module, public=True)

    def off_delay(self, src, delay, name, module, start_off=True):
        """Binary `src` true -> true at once; stays true `delay` seconds (a signal) after `src` went false.
        Timer t: 0 while src is true, counts while false (from a large value after a load: starts off). It counts
        on to a fixed cap, NOT to the delay: a timer stopped at the delay would make an operator who raises the
        delay re-occupy an empty room (seen on the bench: PIR_Delay 1 -> 900 gave mode occupied)."""
        prev = self.blk("DELR", "", [99999 if start_off else 0], module=module, public=False)
        t = self.x("XPR", "s?0:(B<99999?B+C:B)", {"s": src, "B": prev, "C": self.tcyc(module)},
                   f"{name}_T", module, public=True, unit="s")
        self.p.wire(t, prev)
        return self.x("XPB", "s|(A<B)", {"s": src, "A": t, "B": delay}, name, module, public=True)

    def lag(self, src, tau, init, name, module, unit="", lo=None):
        """First order lag with a start value (a FILT block starts at 0): y += (u - y) * dt / tau, optionally
        clamped at a lower bound. tau a number (seconds) or a signal."""
        prev = self.blk("DELR", "", [init], module=module, public=False)
        if isinstance(tau, (int, float)):
            e = f"B+(A-B)*C/{tau}"
            ins = {"A": src, "B": prev, "C": self.tcyc(module)}
        else:
            e = "B+(A-B)*C/D"
            ins = {"A": src, "B": prev, "C": self.tcyc(module), "D": tau}
        y = self.x("XPR", e, ins, "" if lo is not None else name, module, unit=unit,
                   public=lo is None and bool(name))
        if lo is not None:
            y = self.xr(f"Y<{lo}?{lo}:Y", {"Y": y}, name, module, unit)
        self.p.wire(y, prev)
        return y

    def save(self, path):
        problems = self.p.check()
        if problems:
            raise SystemExit("check: " + "; ".join(map(str, problems)))
        self.p.save(path)
