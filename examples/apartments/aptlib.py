"""aptlib.py - a thin layer over aut.Program for the apartment block programs (same idea as confroom/roomlib.py).

Rules enforced before aut.py sees an expression (findings, "The .aut format" and "Step chain"):
  - at most 60 characters and 8 inputs;
  - capital letter = analog input, lower case = binary input;
  - the letters must sort the same with and without case: every capital comes before every lower-case letter in
    the alphabet (A B C ... p q s t), else the editor wires the pins in another order than meant;
  - a negative number only where a compiled program already had one: after `?` `:` `<` (confroom, spot-price,
    dh-ex2) and after `(` (ahu01 `EXP(-A/20)`). After `>`, `>=`, `<=`, `=`, `!=` it is written `(-50)` (never seen
    compiled otherwise); a unary minus at the very start or on a signal elsewhere is refused.

Time: every slow timer, lag and accumulator runs on the WARPED clock, dt = cycle time (TCYC) x Warp, where Warp is
an input bound to the Site program (1 = real time, 60 = one minute per second). Fast loops (supply PI, valve, fans)
run on real time (PIDA blocks know nothing of the warp).
"""
import os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "..", "scripts")
sys.path.insert(0, SCRIPTS)
import aut                                            # noqa: E402
from aut import Program, expr_inputs                  # noqa: E402

RH = "0x170001"                                        # % Rh (unit code: findings, "Unit codes")
UNITS = {"degC": "°C", "C": "°C", "%": "%", "ppm": "ppm", "Pa": "Pa", "s": "s", "%Rh": RH, "": ""}
# Units without a known EBO code (l, l/h, l/min, K, h, m3) go into the block description instead of the unit field:
# a unit text that is not a code was never tried on 7.1.
NOCODE = {"l", "l/h", "l/min", "l/s", "K", "h", "m3", "g/m3", "W", "kW", "kWh", "d", "K/h"}
SENT = -99                                             # "no valid value" sentinel carried in one analog signal


def num(v):
    """A number as expression text: never in exponent form."""
    return str(int(v)) if float(v) == int(v) else repr(float(v))


def unary_safe(expr):
    """Negative numbers only in forms a compiled program has shown (module docstring): `A>-50` -> `A>(-50)`."""
    out = re.sub(r"(>=|<=|!=|>|(?<![<>!])=)-(\d+(?:\.\d+)?)", r"\1(-\2)", expr)
    # a negative decimal is written (0-0.5): harmless; first suspected for a 7-day mean that never filled, which was
    # in fact the SHR one-cycle lag (period_change)
    out = re.sub(r"\(-(\d+\.\d+)\)", r"(0-\1)", out)
    bad = re.search(r"(^|[^A-Za-z0-9_).?:<(])-", out)
    if bad:
        raise ValueError(f"{expr!r}: unary minus after {bad.group(1)!r} was never seen compiled; write it as (0-x)")
    return out


def letters_ok(expr):
    letters = expr_inputs(expr)
    return letters == sorted(letters), letters


class P:
    """Program with helpers. Every helper returns the block it made."""

    def __init__(self, title):
        self.p = Program(title)
        self._tcyc = {}
        self.dt = None                                 # warped cycle time, made by warp()

    # --- plumbing ------------------------------------------------------------------------------------------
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
        expr = unary_safe(expr)
        ok, letters = letters_ok(expr)
        if not ok:
            raise ValueError(f"{expr!r}: letters {letters} sort differently with case (capitals first, then lower case)")
        if sorted(letters) != sorted(ins):
            raise ValueError(f"{expr!r}: letters {letters}, given {sorted(ins)}")
        if len(expr) > 60 or len(letters) > 8:
            raise ValueError(f"{expr!r}: too long ({len(expr)} characters, {len(letters)} inputs)")
        for k, src in ins.items():
            if not hasattr(src, "typ") and not hasattr(src, "block"):
                raise ValueError(f"{expr!r}: input {k} is not a block")
        return self.blk(typ, name, [expr], list(ins.items()), module, public, unit)

    def xr(self, expr, ins, name="", module="", unit="", public=None):
        return self.x("XPR", expr, ins, name, module, public, unit)

    def xb(self, expr, ins, name="", module="", public=None):
        return self.x("XPB", expr, ins, name, module, public)

    def xi(self, expr, ins, name="", module="", public=None):
        return self.x("XPI", expr, ins, name, module, public)

    def k(self, value, module):
        """Private constant operator (OpR): a number as a signal."""
        return self.blk("OpR", "", [value], module=module, public=False)

    # --- inputs, outputs, set values -------------------------------------------------------------------------
    def ri(self, name, unit="", module="Inputs"):
        return self.blk("RI", name, [], module=module, public=True, unit=unit)

    def bi(self, name, module="Inputs"):
        return self.blk("BI", name, [], module=module, public=True)

    def ro(self, name, src, unit="", module="Outputs"):
        return self.blk("RO", name, [], [(0, src)], module=module, public=True, unit=unit)

    def bo(self, name, src, module="Outputs"):
        return self.blk("BO", name, [], [(0, src)], module=module, public=True)

    def pvr(self, name, value, unit="", module="Set"):
        """Operator value: public, writable, kept over a power failure (flag 7)."""
        return self.blk("PVR", name, [value], module=module, public=True, unit=unit, rw=True, backup=True)

    def pvb(self, name, value, module="Set"):
        return self.blk("PVB", name, [1 if value else 0], module=module, public=True, rw=True, backup=True)

    # --- time ------------------------------------------------------------------------------------------------
    def tcyc(self, module):
        if module not in self._tcyc:
            self._tcyc[module] = self.blk("TCYC", "", [], module=module, public=False)
        return self._tcyc[module]

    def warp(self, warp_sig, module="Inputs"):
        """dt = TCYC x Warp (a warp below 1 or not yet bound counts as 1). Every slow helper uses it."""
        self.dt = self.xr("B<1?A:A*B", {"A": self.tcyc(module), "B": warp_sig}, "dt", module, "s")
        return self.dt

    def _dt(self, warped, module):
        return self.dt if (warped and self.dt is not None) else self.tcyc(module)

    def prev(self, sig, init=0, module="", binary=False, backup=None):
        """Value of the cycle before (DELR / DELB)."""
        d = self.blk("DELB" if binary else "DELR", "", [init], module=module, public=False, backup=backup)
        self.p.wire(sig, d)
        return d

    def timer(self, run, name, module, warped=True, cap=1e7):
        """Seconds (warped) that the binary `run` has been true; 0 while false."""
        prev = self.blk("DELR", "", [0], module=module, public=False)
        t = self.xr(f"s?(B<{num(cap)}?B+C:B):0", {"s": run, "B": prev, "C": self._dt(warped, module)},
                    name, module, "s", public=bool(name))
        self.p.wire(t, prev)
        return t

    def on_delay(self, cond, delay, name, module, warped=True):
        """`cond` held true for `delay` seconds (a signal: an operator value, or a number) -> true.
        Timer stops one step above the delay; it restarts from 0 whenever cond goes false."""
        if isinstance(delay, (int, float)):
            delay = self.k(delay, module)
        prev = self.blk("DELR", "", [0], module=module, public=False)
        t = self.xr("k?(B<=D?B+C:B):0", {"k": cond, "B": prev, "C": self._dt(warped, module), "D": delay},
                    f"{name}_T", module, "s", public=True)
        self.p.wire(t, prev)
        return self.xb("k&(A>=B)", {"k": cond, "A": t, "B": delay}, name, module, public=True)

    def on_total(self, cond, delay, name, module):
        """For a protection: `cond` was there for `delay` seconds in all (real time) -> true while `cond` is there. Only `delay` seconds in a
        row without it set the sum `<name>_T` back to 0. on_delay begins again at every good reading, so a reading that dithers across its
        limit holds the trip off for as long as it dithers (high_limit.py)."""
        d, dt = self.k(delay, module), self.tcyc(module)
        cp, tp = (self.blk("DELR", "", [0], module=module, public=False) for _ in range(2))
        clean = self.xr("k?0:(B<D?B+C:B)", {"k": cond, "B": cp, "C": dt, "D": d}, "", module, public=False)
        t = self.xr("k?(B<D?B+C:B):(E>=D?0:B)", {"k": cond, "B": tp, "C": dt, "D": d, "E": clean}, f"{name}_T", module, "s", public=True)
        self.p.wire(clean, cp); self.p.wire(t, tp)
        return self.xb("k&(A>=B)", {"k": cond, "A": t, "B": d}, name, module, public=True)

    def pulse_hold(self, trig, hold, name, module, warped=True):
        """True for `hold` seconds after each rising edge of `trig` (one-shot, retriggered by a new edge)."""
        if isinstance(hold, (int, float)):
            hold = self.k(hold, module)
        tp = self.prev(trig, 0, module, binary=True)
        prev = self.blk("DELR", "", [1e7], module=module, public=False)
        t = self.xr("s&!t?0:(B<=D?B+C:B)", {"s": trig, "t": tp, "B": prev, "C": self._dt(warped, module), "D": hold},
                    f"{name}_T", module, "s", public=True)
        self.p.wire(t, prev)
        return self.xb("A<B", {"A": t, "B": hold}, name, module, public=True)

    def lag(self, src, tau, init, name, module, unit="", warped=True, public=None):
        """First order lag with a start value, stable for any dt (alpha = min(1, dt / tau)).
        tau a number or a signal (seconds)."""
        prev = self.blk("DELR", "", [init], module=module, public=False)
        dt = self._dt(warped, module)
        if isinstance(tau, (int, float)):
            y = self.xr(f"B+(A-B)*(C<{num(tau)}?C/{num(tau)}:1)", {"A": src, "B": prev, "C": dt}, name, module, unit,
                        public=public)
        else:
            y = self.xr("B+(A-B)*(C<D?C/D:1)", {"A": src, "B": prev, "C": dt, "D": tau}, name, module, unit,
                        public=public)
        self.p.wire(y, prev)
        return y

    def three_good(self, now, name, module):
        """True once the last three readings in a row were good; `now` (binary): this reading is bad. Nothing read before a bad one counts."""
        prev = self.blk("DELR", "", [0], module=module, public=False)
        n = self.xr("s?0:(A<3?A+1:3)", {"s": now, "A": prev}, name, module)
        self.p.wire(n, prev)
        return self.xb("A>=3", {"A": n}, "", module, public=False)

    def sensor_fault(self, now, seconds, name, module):
        """(fault, three_good): a fault after `seconds` (real) of bad readings in a row, over with the third good reading in a row."""
        three = self.three_good(now, f"{name}_Good_N", module)
        late = self.on_delay(now, seconds, f"{name}_Late", module, warped=False)
        p = self.blk("DELB", "", [0], module=module, public=False)
        y = self.xb("s|(p&!t)", {"s": late, "p": p, "t": three}, name, module)
        self.p.wire(y, p)
        return y, three

    def middle(self, sig, module):
        """The middle one of the last three readings."""
        b = self.prev(sig, 0, module); c = self.prev(b, 0, module)
        return self.xr("A>B?(B>C?B:(A>C?C:A)):(A>C?A:(B>C?C:B))", {"A": sig, "B": b, "C": c}, "", module, public=False)

    def vpi(self, sp, mv, gain, ti, final_prev, idle, name, module, raw, three, lo=0, hi=100):
        """PI written as expressions (real time): u = G*e + I, clamped lo..hi, with an integral `<name>_I` of its own.
        final_prev: DELR of the FINAL command (after manual, limits, fault position).
        idle (binary) is a NAMED cause for which the loop does not control (manual, high limit, fault, off). Only then the integral
        follows the final command (I = final_prev - G*e), also once more in the cycle in which it ends, so the loop starts from what
        the output really got. A limit alone never touches it: an earlier form that started each cycle from the final command lost its
        integral to one wrong reading that drove the output to a limit for one cycle (loop_check.py).
        The start does not hang on one reading (../confroom/loop_starts.py): its error is that of the middle one of the last three readings
        of `raw`, the input itself, and the loop waits with its output where it stands until `three` of them in a row were good. No reading
        from before a bad one takes part. In the cycle of the start the output stays where it stands.
        Range of the integral: lo..100. It is not moved further into a limit: upwards it stops while u is at `hi`, downwards at `lo`.
        Only a start with a positive error takes it below `lo`: a start offset, so that the P part is no step. It is never lower than
        what puts u at `lo` (else the output stands at `lo` until the integral has climbed there: the fan after a restart, fan_start.py).
        An integral time of 0 or less, or not a number, stops the integral (X/0 = X on a server: 0 gave the fastest one).
        NOT a PIDA: on EBO a PIDA whose TSg is the final command through a DELR swings between its limits every cycle
        (seen: confroom spike test; apartments DHW 0 <-> 100 %)."""
        dt = self.tcyc(module)
        e = self.xr("A-B", {"A": sp, "B": mv}, "", module, public=False)
        em = self.xr("A-B", {"A": sp, "B": self.middle(raw, module)}, "", module, public=False)
        was = self.blk("DELB", "", [1], module=module, public=False)
        off = self.xb("s|(p&!t)", {"s": idle, "p": was, "t": three}, "", module, public=False)
        self.p.wire(off, was)
        ip = self.blk("DELR", "", [0], module=module, public=False)
        part = self.xr("B>0?A/B:0", {"A": dt, "B": ti}, "", module, public=False)
        i1 = self.xr(f"((B>0)&(D*B+A>={num(hi)}))|((B<0)&(D*B+A<={num(lo)}))?A:A+D*B*F", {"A": ip, "B": e, "D": gain, "F": part}, "", module, public=False)
        i2 = self.xr("s|t?C-D*B:A", {"s": off, "t": was, "C": final_prev, "D": gain, "B": em, "A": i1}, "", module, public=False)
        low = self.xr(f"D*B>0?{num(lo)}-D*B:{num(lo)}", {"B": em, "D": gain}, "", module, public=False)
        i_ = self.xr("t&(A<B)?B:(A>100?100:A)", {"A": i2, "B": low, "t": three}, f"{name}_I", module, "%")
        self.p.wire(i_, ip)
        u = self.xr("s|t?C:D*B+A", {"A": i_, "B": e, "C": final_prev, "D": gain, "s": off, "t": was}, "", module, public=False)
        return self.xr(f"A<{num(lo)}?{num(lo)}:(A>{num(hi)}?{num(hi)}:A)", {"A": u}, name, module, "%")

    def outdoor(self, x, lo, hi, tau, name, module, start, unit="degC"):
        """Outdoor temperature for a heating curve: a first order lag (`tau` s, warped time) that does not begin at a made-up value. Fed with the middle
        one of the last three readings. Until `tau` is over it is the plain mean of everything since `start` (binary: the inputs are live), so a wrong
        or dead value at the beginning fades as 1 / time and not with `tau`; then the lag. While the sensor is out of lo..hi the value stands, and its
        age (`<name>_Age`) runs back: after a short loss it goes on, after one of `tau` it begins anew with the first middle of three good readings."""
        bad = self.xb(f"!((A>=({lo}))&(A<={hi}))", {"A": x}, "", module, public=False)
        three = self.three_good(bad, "", module)
        m, dt = self.middle(x, module), self._dt(True, module)
        ap, yp = (self.blk("DELR", "", [0], module=module, public=False) for _ in range(2))
        age = self.xr(f"!s?0:(t?(A+C<{num(tau)}?A+C:{num(tau)}):(A>C?A-C:0))", {"A": ap, "C": dt, "s": start, "t": three}, f"{name}_Age", module, "s")
        self.p.wire(age, ap)
        y = self.xr("!t?B:(s&(D>C)?B+(A-B)*C/D:A)", {"A": m, "B": yp, "C": dt, "D": age, "s": start, "t": three}, name, module, unit)
        self.p.wire(y, yp)
        return y

    def rate_limit(self, target, per_hour, init, name, module, unit="", hold_down=None):
        """Output follows `target` at most `per_hour` units per (warped) hour. hold_down: binary that forbids any
        step down (hold or raise only)."""
        prev = self.blk("DELR", "", [init], module=module, public=False)
        rate = per_hour if not isinstance(per_hour, (int, float)) else self.k(per_hour, module)
        # no unary minus on a signal (not in the editor's operator list): 0-C instead of -C
        mx = self.xr("A*B/3600", {"A": self._dt(True, module), "B": rate}, "", module, public=False)
        step = self.xr("A-B>C?C:(A-B<0-C?0-C:A-B)", {"A": target, "B": prev, "C": mx}, "", module)
        if hold_down is not None:
            y = self.xr("s&(A<0)?B:B+A", {"s": hold_down, "A": step, "B": prev}, name, module, unit)
        else:
            y = self.xr("A+B", {"A": step, "B": prev}, name, module, unit)
        self.p.wire(y, prev)
        return y


    def ready(self, module, seconds=20):
        """True from `seconds` (real) after the program start: inputs read 0 until their bindings deliver, so
        change detectors and meter checks wait for this."""
        prev = self.blk("DELR", "", [0], module=module, public=False)
        up = self.xr(f"B<{num(seconds + 5)}?B+C:B", {"B": prev, "C": self.tcyc(module)}, "Up_T", module, "s")
        self.p.wire(up, prev)
        return self.xb(f"A>={num(seconds)}", {"A": up}, "Ready", module)

    def period_change(self, counter, ready, name, module):
        """One-cycle pulse when an integer period counter (Day_Num, Hour_Num, Month_Num from the Site clock)
        changes. The last counter seen is kept in a DELR (backup), so a restart is not taken as a new period;
        the comparison uses its value of the cycle before (no loop through the SHR)."""
        # the last counter seen is a DELR with the backup flag (kept over a restart). Not an SHR: an SHR's output
        # shows its sample one cycle later on EBO, so a compare against it made the pulse 2..3 cycles long and a
        # period mean was taken again after its reset (-1); seen live at S1: 24 h and 7-day means never filled
        prev_seen = self.blk("DELR", "", [0], module=module, public=False, backup=True)
        newp = self.xb("s&(A>0)&(A!=B)", {"s": ready, "A": counter, "B": prev_seen}, name, module, public=bool(name))
        self.p.wire(counter, prev_seen)
        return newp

    def meter(self, rate_lpm, name, module, res=1, swap=None):
        """Cumulative litres in whole steps of `res` litres (1 = a 1 l pulse meter, 0.1 = a bus meter) from a flow
        in l/min (warped time). The fraction is carried separately so a large count never swallows a small step."""
        dt = self._dt(True, module)
        fprev = self.blk("DELR", "", [0], module=module, public=False)
        cprev = self.blk("DELR", "", [0], module=module, public=False, backup=True)
        k = num(1 / res)
        frac = self.xr(f"B+A/60*C-INT((B+A/60*C)*{k})/{k}", {"A": rate_lpm, "B": fprev, "C": dt}, "", module)
        if swap is None:
            cnt = self.xr(f"D+INT((B+A/60*C)*{k})/{k}", {"A": rate_lpm, "B": fprev, "C": dt, "D": cprev}, name,
                          module, "l")
        else:                                       # swap (binary): a new meter, counting from 0
            cnt = self.xr(f"s?0:D+INT((B+A/60*C)*{k})/{k}", {"A": rate_lpm, "B": fprev, "C": dt, "D": cprev, "s": swap},
                          name, module, "l")
        self.p.wire(frac, fprev); self.p.wire(cnt, cprev)
        return cnt

    def latch(self, setc, reset, name, module):
        """Set / reset latch without an SR block: (set | before) & !reset; set wins over reset."""
        p = self.blk("DELB", "", [0], module=module, public=False)
        y = self.xb("s|(p&!t)", {"s": setc, "p": p, "t": reset}, name, module)
        self.p.wire(y, p)
        return y

    def shift_mean(self, value, tick, n, name, module, init=-1, reset=None, empty_below=None):
        """n-slot shift register of period values (SHR, backup), the newest taken at `tick`; returns
        (mean of the FILLED slots, all n slots filled). A slot still at init is empty (a value below empty_below,
        default init + 0.5). The mean is init while no slot is filled. reset (binary): every slot back to init."""
        lim = num(init + 0.5 if empty_below is None else empty_below)
        slots, src = [], value
        take = tick if reset is None else self.xb("s|t", {"s": tick, "t": reset}, "", module, public=False)
        for i in range(n):
            v = src if reset is None else self.xr(f"s?{num(init)}:A", {"s": reset, "A": src}, "", module, public=False)
            s = self.hold(v, take, "", module, init=init, public=False)
            slots.append(s)
            src = self.prev(s, init, module)
        vals = [self.xr(f"A>={lim}?A:0", {"A": x}, "", module, public=False) for x in slots]
        cnts = [self.xr(f"A>={lim}?1:0", {"A": x}, "", module, public=False) for x in slots]
        total, cnt = self.tree_sum(vals, module), self.tree_sum(cnts, module, f"{name}_N")
        full = self.xb(f"A>={n - 0.5}", {"A": cnt}, f"{name}_Full", module)
        mean = self.xr(f"B>0.5?A/B:{num(init)}", {"A": total, "B": cnt}, name, module)
        return mean, full

    def acc(self, value, cond, reset, module, name=""):
        """Accumulator over warped time since the last reset: sum of value x dt while cond (value None: of dt).
        Returns (the new sum, the sum of the cycle before)."""
        dt = self._dt(True, module)
        p = self.blk("DELR", "", [0], module=module, public=False, backup=True)
        if value is None:
            a = self.xr("u?0:(t?B+C:B)", {"B": p, "C": dt, "t": cond, "u": reset}, name, module, public=bool(name))
        else:
            a = self.xr("u?0:(t?B+A*C:B)", {"A": value, "B": p, "C": dt, "t": cond, "u": reset}, name, module,
                        public=bool(name))
        self.p.wire(a, p)
        return a, p

    def period_mean(self, value, valid, tick, name, module):
        """Mean of `value` over the time `valid` was true since the last `tick` (warped time), sampled at the tick:
        -1 when there was no valid time in the period."""
        dt = self._dt(True, module)
        sp = self.blk("DELR", "", [0], module=module, public=False)
        tp = self.blk("DELR", "", [0], module=module, public=False)
        s = self.xr("u?0:(t?B+A*C:B)", {"A": value, "B": sp, "C": dt, "t": valid, "u": tick}, "", module)
        t = self.xr("u?0:(t?B+C:B)", {"B": tp, "C": dt, "t": valid, "u": tick}, "", module)
        self.p.wire(s, sp); self.p.wire(t, tp)
        return self.xr("B>0?A/B:-1", {"A": sp, "B": tp}, name, module, public=bool(name))

    # --- many inputs ------------------------------------------------------------------------------------------
    def tree_sum(self, srcs, module, name="", unit=""):
        """Sum of any number of signals with expressions of at most 8 inputs."""
        L = "ABCDEFGH"
        level = list(srcs)
        while True:
            parts = [level[i:i + 8] for i in range(0, len(level), 8)]
            last = len(parts) == 1
            level = [self.xr("+".join(L[:len(p)]), dict(zip(L, p)), name if last else "", module, unit,
                             public=bool(name) if last else False) for p in parts]
            if last:
                return level[0]

    def chain(self, kind, srcs, module):
        acc = srcs[0]
        for s in srcs[1:]:
            acc = self.blk(kind, "", [], [(0, acc), (1, s)], module=module, public=False)
        return acc

    def edge(self, sig, module):
        """Rising edge of a binary (one cycle)."""
        p = self.prev(sig, 0, module, binary=True)
        return self.xb("s&!t", {"s": sig, "t": p}, "", module, public=False)

    def changed(self, sig, module, guard=None):
        """True for one cycle when an analog signal changes (and, if given, the binary guard is true)."""
        p = self.prev(sig, 0, module)
        if guard is None:
            return self.xb("A!=B", {"A": sig, "B": p}, "", module, public=False)
        return self.xb("(A!=B)&s", {"A": sig, "B": p, "s": guard}, "", module, public=False)

    def hold(self, value, take, name, module, init=0, unit="", public=None):
        """Sample and hold (SHR, backup flag set by the block type): takes `value` while `take` is true."""
        return self.blk("SHR", name, [init], [("D", value), ("c", take)], module=module,
                        public=bool(name) if public is None else public, unit=unit)

    def save(self, path):
        problems = self.p.check()
        if problems:
            raise SystemExit("check: " + "; ".join(map(str, problems)))
        self.p.save(path)
        return path


def public(prog):
    out = {}
    for b in prog.p.all_blocks():
        if b.public and b.name and b.typ not in ("ALARM",):
            out[b.full_name.replace("\\", "/")] = b.typ
    return out
