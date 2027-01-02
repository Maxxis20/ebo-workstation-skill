#!/usr/bin/env python3
"""autsim.py - run generated .aut program files offline, bound together, as a stand-in for the Enterprise Server.

Copied from ../apartments/autsim.py and extended for this example: programs with different cycle times
(the dampers at 100 ms, the engine at 1 s) on one base tick; TCYC gives the program's own cycle in seconds; the
clock blocks read a simulated clock that runs with the bench (Bench.clk, set by the test).

NOT EBO. A small interpreter of the block types these generators use, written from the editor help and the
findings of the ebo-workstation skill, so that the logic of the programs (and the binding list) can be exercised
by the same tests before a server session loads them. It reads the .aut text itself (block lines, wires with their
pin numbers, constants), so a wrong pin or parameter in a file shows here too. What it cannot show: compiler
rules, the real PIDA algorithm, execution order chosen by the editor, binding latency, 32-bit rounding.

Semantics assumed (each a point to confirm on the server; README "Offline model check"):
  - every program runs once per cycle of 1 s; blocks in data-flow order; DELR / DELB / DELI give last cycle's
    input; a PIDA's own output wired back to TSg is last cycle's output;
  - expressions: C precedence (?: lowest, then | ^ & , = != , < > <= >= , + - , * / % , unary ! -), true = 1,
    X/0 = X (measured on a server); XPI truncates;
  - PIDA: velocity form u += G * (de + e * dt / Ti), e = SP - MV, limits UMin..UMax; mode 0 follows TSg,
    2 UMax, 3 UMin;
  - FILT: first order, y += (x - y) * dt / T, from 0; SR: set / reset, both together stops the run; DELAY: on / off delay;
  - SHR takes D while c is true, holds otherwise, and shows a new sample one cycle later (measured on a server). Until 2027-01-01
    it showed it in the same cycle here; EBO_SHR_DELAY=0 in the environment gives that back; CURVE interpolates and clamps; ALARM passes its input;
  - a wire loop through an SR latch, a PIDA or a FILT is cut where the search closes it: one block in it reads the cycle before;
  - a hierarchical function block is laid flat; PIDP is taken as a PIDA, RAMP as a rate limit both ways; HYST, TRIG and ACCUM as the
    editor help describes them (none of these five compared with the server);
  - a binding delivers the source's value of the cycle before.
"""
import math, multiprocessing, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "scripts"))
from ebox import parse_aut                                    # noqa: E402
from aut import expr_inputs                                   # noqa: E402

DELAY = {"DELR", "DELB", "DELI"}
SHR_DELAY = os.environ.get("EBO_SHR_DELAY") != "0"
if not SHR_DELAY and multiprocessing.parent_process() is None:
    print("WITHOUT THE DELAY OF THE HOLD BLOCK (EBO_SHR_DELAY=0): an SHR shows a new sample in the same cycle; a server shows it one cycle later\n")


# ---- expressions ---------------------------------------------------------------------------------------------------
TOK = re.compile(r"\s*(\d+\.\d*|\.\d+|\d+|[A-Za-z_][A-Za-z_0-9]*|\*\*|<=|>=|!=|<<|>>|[-+*/%()?:<>=!&|^,@])")
FUNCS = {"ABS": "abs", "INT": "_int", "EXP": "_exp", "SQRT": "_sqrt", "SIN": "math.sin", "COS": "math.cos",
         "TAN": "math.tan", "LN": "_ln", "LOG": "_log", "ACOS": "math.acos", "ASIN": "math.asin", "ATAN": "math.atan"}


def to_python(expr, names):
    """Menta expression -> Python expression text; names: letter -> python variable."""
    toks = [t for t in TOK.findall(expr.replace("@", "")) if t]
    pos = [0]
    peek = lambda: toks[pos[0]] if pos[0] < len(toks) else None

    def take(t=None):
        tok = peek()
        if t is not None and tok != t:
            raise SyntaxError(f"{expr!r}: expected {t} at {tok}")
        pos[0] += 1
        return tok

    def tern():
        c = bor()
        if peek() == "?":
            take("?"); a = tern(); take(":"); b = tern()
            return f"(({a}) if _t({c}) else ({b}))"
        return c

    def binop(sub, ops, fmt):
        def f():
            x = sub()
            while peek() in ops:
                op = take(); y = sub(); x = fmt(op, x, y)
            return x
        return f
    logic = lambda op, x, y: {"|": f"_or({x},{y})", "&": f"_and({x},{y})", "^": f"_xor({x},{y})"}[op]
    cmp_ = lambda op, x, y: f"_c(({x}){'==' if op == '=' else op}({y}))"
    arith = lambda op, x, y: f"_div({x},{y})" if op == "/" else (f"_mod({x},{y})" if op == "%" else f"(({x}){op}({y}))")

    def unary():
        if peek() == "!":
            take(); return f"_not({unary()})"
        if peek() == "-":
            take(); return f"(-({unary()}))"
        if peek() == "+":
            take(); return unary()
        return power()

    def power():
        x = prim()
        if peek() == "**":
            take(); y = unary(); x = f"_pow({x},{y})"
        return x

    def prim():
        t = take()
        if t == "(":
            x = tern(); take(")"); return f"({x})"
        if re.match(r"^[\d.]", t):
            return t
        if t in FUNCS and peek() == "(":
            take("("); x = tern(); take(")"); return f"{FUNCS[t]}({x})"
        if t in names:
            return names[t]
        raise SyntaxError(f"{expr!r}: unknown name {t}")
    mul = binop(unary, ("*", "/", "%"), arith)
    add = binop(mul, ("+", "-"), arith)
    rel = binop(add, ("<", ">", "<=", ">="), cmp_)
    eq = binop(rel, ("=", "!="), cmp_)
    band = binop(eq, ("&",), logic)
    bxor = binop(band, ("^",), logic)
    bor = binop(bxor, ("|",), logic)
    out = tern()
    if pos[0] != len(toks):
        raise SyntaxError(f"{expr!r}: left over at {peek()}")
    return out


def _t(x): return x != 0
def _c(b): return 1.0 if b else 0.0
def _and(x, y): return 1.0 if (x != 0 and y != 0) else 0.0
def _or(x, y): return 1.0 if (x != 0 or y != 0) else 0.0
def _xor(x, y): return 1.0 if ((x != 0) != (y != 0)) else 0.0
def _not(x): return 0.0 if x != 0 else 1.0
def _div(x, y): return x / y if y != 0 else x      # EBO 7.1.1 gives X for X/0 (measured on a server)
# assumed, not measured on a server: MOD by zero = 0, LN(0) and LOG of zero or less = -1e9, EXP held at 80, a power without a result = 0
def _mod(x, y): return math.fmod(x, y) if y != 0 else 0.0
def _int(x): return float(math.trunc(x))
def _exp(x): return math.exp(min(x, 80))
def _sqrt(x): return math.sqrt(x) if x > 0 else 0.0
def _ln(x): return math.log(x) if x > 0 else (-1e9 if x == 0 else math.nan)      # LN of a negative number is not-a-number on a server (measured); LN(0) is assumed, not measured
def _log(x): return math.log10(x) if x > 0 else -1e9
def _pow(x, y):
    try:
        return float(x ** y)
    except (ValueError, OverflowError, ZeroDivisionError):
        return 0.0


ENV = {k: v for k, v in globals().items() if k.startswith("_")}
ENV["math"] = math


def _flat(top):
    """A program with hierarchical function blocks as one level: the pins become plain connections, blocks inside get new ids."""
    if not any(b.typ == "HFB" for b in top.blocks.values()):
        return top
    out, n = type(top)(), [0]

    def level(sc):
        ids, pins, res = {}, {}, {}
        for b in sc.blocks.values():
            if b.typ == "HFB":
                pins[b.id], res[b.id] = level(b.sub)
            else:
                n[0] += 1; ids[b.id] = n[0]
        for src, opin, branches in sc.wires:
            frm = (res[src][opin], 0) if src in res else (ids[src], opin)
            out.wires.append((*frm, [(p, *((pins[d][pin], 0) if d in pins else (ids[d], pin))) for p, d, pin in branches if d is not None]))
        ends = {"HFAI": [], "HFDI": [], "HFAO": [], "HFDO": []}
        for b in sc.blocks.values():
            if b.typ != "HFB":
                old, b.id = b.id, ids[b.id]
                if b.typ in ends:
                    b.name = ""                                     # a pin may be named as a block outside
                    ends["HFAI" if b.typ == "HFDI" else "HFAO" if b.typ == "HFDO" else b.typ].append((old, b.id))
                out.blocks[b.id] = b
        return [i for _o, i in sorted(ends["HFAI"])], [i for _o, i in sorted(ends["HFAO"])]
    level(top)
    return out


# ---- one program file -> compiled step function --------------------------------------------------------------------
class Code:
    """A parsed and compiled .aut: shared by every instance of the same file."""

    def __init__(self, path):
        top, consts, _binds, _cyc = parse_aut(open(path, encoding="latin-1").read())
        top = _flat(top)
        self.path = path
        self.const = {n: float(v) for n, v, _u, _p in consts}
        self.blocks = {b.id: b for b in top.blocks.values() if b.typ not in ("COMENT",)}
        self.ins = {i: {} for i in self.blocks}                  # id -> {pin: (src id, out pin)}
        for src, opin, branches in top.wires:
            for _pts, dst, pin in branches:
                if dst is not None:
                    self.ins[dst][pin] = (src, opin)
        self.name = {i: b.name.replace("\\", "/") for i, b in self.blocks.items()}
        self.by_name = {n: i for i, n in self.name.items() if n}
        self.public = {n for i, n in self.name.items() if n and self.blocks[i].public}
        self.inputs = {i for i, b in self.blocks.items() if b.typ in ("RI", "BI")}
        self.params = {i for i, b in self.blocks.items() if b.typ in ("PVR", "PVB", "PVI")}
        self._compile()

    def par(self, b):
        txt = b.par.strip()
        if txt.startswith("{"):
            return [txt[1:-1]]
        txt = txt.strip("()")
        return [p.strip() for p in txt.split(",")] if txt else []

    def num(self, s):
        s = s.strip()
        return self.const[s] if s in self.const else float(s)

    def _order(self):
        """Data-flow order. A delay block has no inputs in the order (its output is the stored value) and runs
        before its readers; a PIDA's TSg wired from its own output reads last cycle's output."""
        deps = {}
        for i, b in self.blocks.items():
            d = set()
            for pin, (s, _o) in self.ins[i].items():
                if s == i and (b.typ, pin) in (("PIDA", 3), ("PIDP", 7)):
                    continue                                      # its own output: last cycle's value
                d.add(s)                                          # a delay first too: it gives its stored value
            if b.typ in DELAY:
                d = set()                                         # its output is the stored value
            deps[i] = d
        order, done, temp = [], set(), set()

        def visit(i, chain):
            if i in done:
                return
            if i in temp and any(self.blocks[c].typ in ("SR", "PIDA", "PIDP", "FILT") for c in chain[chain.index(i):]):
                return                                            # a loop through a latch, a PID or a filter: the value of the cycle before is read
            if i in temp:
                raise RuntimeError(f"{self.path}: algebraic loop through " + " -> ".join(self.name[c] or self.blocks[c].typ for c in chain))
            temp.add(i)
            for d in sorted(deps[i]):
                visit(d, chain + [d])
            temp.discard(i); done.add(i); order.append(i)
        for i in sorted(self.blocks):
            visit(i, [i])
        return order

    def _compile(self):
        L = ["def step(v, s, ext, clk):"]
        src = lambda i, pin: (f"v[{self.ins[i][pin][0]}]" if pin in self.ins[i] else "0.0")
        tail = []
        for i in self._order():
            b = self.blocks[i]; t = b.typ; P = self.par(b)
            if t in ("RI", "BI"):
                L.append(f"  v[{i}] = ext.get({i}, 0.0)")
            elif t in ("PVR", "PVB", "PVI"):
                L.append(f"  v[{i}] = s['p'][{i}]")
            elif t in ("OpR", "OpW", "OpB"):
                L.append(f"  v[{i}] = {self.num(P[0])}")
            elif t == "TCYC":
                L.append(f"  v[{i}] = clk['TCYC']")
            elif t in ("HOUR", "MINUTE", "SECOND", "WDAY", "DATE", "MONTH"):
                L.append(f"  v[{i}] = clk['{t}']")
            elif t in ("XPR", "XPB", "XPI"):
                ex = P[0]
                names = {c: src(i, k) for k, c in enumerate(expr_inputs(ex))}
                names.update({c: f"({v!r})" for c, v in self.const.items() if len(c) > 1})
                py = to_python(ex, names)
                if t == "XPB":
                    py = f"(1.0 if _t({py}) else 0.0)"
                elif t == "XPI":
                    py = f"_int({py})"
                L.append(f"  v[{i}] = {py}")
            elif t in DELAY:
                L.append(f"  v[{i}] = s['d'][{i}]")
                tail.append(f"  s['d'][{i}] = {src(i, 0)}")
            elif t in ("SHR", "SHB", "SHI"):
                take = f"  if _t({src(i, 1)}): s['h'][{i}] = {src(i, 0)}"
                if SHR_DELAY:                                     # as on a server: the output shows what was held before this cycle's take
                    L.append(f"  v[{i}] = s['h'][{i}]"); tail.append(take)
                else:
                    L.append(take); L.append(f"  v[{i}] = s['h'][{i}]")
            elif t in ("MIN", "MAX"):
                L.append(f"  v[{i}] = {t.lower()}({src(i, 0)}, {src(i, 1)})")
            elif t in ("RO", "BO", "ALARM", "HFAI", "HFDI", "HFAO", "HFDO"):
                L.append(f"  v[{i}] = {src(i, 0)}")
            elif t == "LIMIT":
                L.append(f"  v[{i}] = min(max({src(i, 0)}, {self.num(P[0])}), {self.num(P[1])})")
            elif t == "CURVE":
                pts = [self.num(x) for x in P[1:]]
                xs, ys = pts[0::2], pts[1::2]
                L.append(f"  v[{i}] = _curve({src(i, 0)}, {xs!r}, {ys!r})")
            elif t == "PIDP":                                     # taken as a PIDA; its pins in the order drawn
                L.append(f"  v[{i}] = _pida(s, {i}, {src(i, 0)}, {src(i, 1)}, {src(i, 2)}, {src(i, 7)}, {src(i, 3)}, "
                         f"{src(i, 4)}, {self.num(P[1])}, {self.num(P[2])})")
            elif t == "HYST":
                L.append(f"  s['h'][{i}] = _hyst({src(i, 0)}, s['h'][{i}], {self.num(P[0])}, {self.num(P[1])})")
                L.append(f"  v[{i}] = s['h'][{i}]")
            elif t == "TRIG":                                     # one cycle at the rising edge (mode 0 / 1), falling (2), both (3)
                L.append(f"  v[{i}] = _trig({src(i, 0)}, s['h'][{i}], {int(self.num(P[0]))})")
                L.append(f"  s['h'][{i}] = {src(i, 0)}")
            elif t == "ACCUM":
                L.append(f"  s['h'][{i}] = {src(i, 2)} if _t({src(i, 1)}) else s['h'][{i}] + {src(i, 0)}")
                L.append(f"  v[{i}] = s['h'][{i}]")
            elif t == "RAMP":                                     # at most `rate` per second, both ways, from 0
                L.append(f"  s['h'][{i}] += min(max({src(i, 0)} - s['h'][{i}], -{self.num(P[0])} * clk['TCYC']), {self.num(P[0])} * clk['TCYC'])")
                L.append(f"  v[{i}] = s['h'][{i}]")
            elif t == "PIDA":
                umin, umax = self.num(P[1]), self.num(P[2])
                L.append(f"  v[{i}] = _pida(s, {i}, {src(i, 0)}, {src(i, 1)}, {src(i, 2)}, {src(i, 3)}, {src(i, 4)}, "
                         f"{src(i, 5)}, {umin}, {umax})")
            elif t == "DELAY":
                L.append(f"  v[{i}] = _delay(s, {i}, {src(i, 0)}, {self.num(P[0])}, {self.num(P[1])}, clk['TCYC'])")
            elif t == "FILT":
                L.append(f"  s['h'][{i}] += ({src(i, 0)} - s['h'][{i}]) * min(1.0, clk['TCYC'] / max({self.num(P[0])}, 1e-9))")
                L.append(f"  v[{i}] = s['h'][{i}]")
            elif t == "SR":                                       # set and reset both true toggles on EBO: refused here
                L.append(f"  if _t({src(i, 0)}) and _t({src(i, 1)}): raise RuntimeError('SR: set and reset together')")
                L.append(f"  s['h'][{i}] = 1.0 if _t({src(i, 0)}) else (0.0 if _t({src(i, 1)}) else s['h'][{i}])")
                L.append(f"  v[{i}] = s['h'][{i}]")
            elif t == "NOT":
                L.append(f"  v[{i}] = _not({src(i, 0)})")
            elif t in ("AND", "OR"):
                L.append(f"  v[{i}] = _{t.lower()}({src(i, 0)}, {src(i, 1)})")
            else:
                raise NotImplementedError(f"{self.path}: block type {t} not simulated")
        L += tail + ["  return v"]
        self.src = "\n".join(L)
        env = dict(ENV); env["_curve"] = _curve; env["_pida"] = _pida; env["_delay"] = _delay; env["_hyst"] = _hyst; env["_trig"] = _trig
        exec(compile(self.src, self.path, "exec"), env)
        self.step = env["step"]

    def new_state(self):
        st = {"p": {}, "d": {}, "h": {}, "pid": {}}
        for i, b in self.blocks.items():
            P = self.par(b)
            if b.typ in ("PVR", "PVB", "PVI"):
                st["p"][i] = self.num(P[0])
            elif b.typ in DELAY:
                st["d"][i] = self.num(P[0]) if P else 0.0
            elif b.typ in ("SHR", "SHB", "SHI"):
                st["h"][i] = self.num(P[0]) if P else 0.0
            elif b.typ in ("FILT", "HYST", "TRIG", "RAMP"):
                st["h"][i] = 0.0
            elif b.typ == "ACCUM":
                st["h"][i] = self.num(P[0])
            elif b.typ == "SR":
                st["h"][i] = self.num(P[0]) if P and P[0] else 0.0
        return st


def _curve(x, xs, ys):
    if x <= xs[0]:
        return ys[0]
    for k in range(1, len(xs)):
        if x <= xs[k]:
            return ys[k - 1] + (ys[k] - ys[k - 1]) * (x - xs[k - 1]) / (xs[k] - xs[k - 1])
    return ys[-1]


def _hyst(x, y, on, off):
    """On past `on`, off past `off`; on may lie above off or below it"""
    if on >= off:
        return 1.0 if x > on else 0.0 if x < off else y
    return 1.0 if x < on else 0.0 if x > off else y


def _trig(x, before, mode):
    up, down = x != 0 and before == 0, x == 0 and before != 0
    return _c(down if mode == 2 else up or down if mode == 3 else up)


def _delay(s, i, x, on, off, dt):
    y, t = s["h"].get(i, (0.0, 0.0))                              # output, time the input has differed from it
    x = _c(x != 0)
    t = t + dt if x != y else 0.0
    if x != y and t >= (on if x else off):
        y, t = x, 0.0
    s["h"][i] = (y, t)
    return y


def _pida(s, i, mv, sp, mode, tsg, g, ti, umin, umax):
    e = sp - mv
    ep = s["pid"].get(i, e)
    s["pid"][i] = e
    m = int(mode)
    if m == 0:
        return tsg
    if m == 2:
        return umax
    if m == 3:
        return umin
    u = tsg + g * ((e - ep) + (e / ti if ti > 0 else 0.0))
    return min(max(u, umin), umax)


# ---- many programs, bound ------------------------------------------------------------------------------------------
class Instance:
    def __init__(self, code, path, cycle=1.0):
        self.code, self.path, self.cycle = code, path, cycle
        self.st = code.new_state()
        self.v = [0.0] * (max(code.blocks) + 1)
        self.ext = {}                                            # input block id -> value
        self.links = []                                          # (input block id, source instance, block id)

    def get(self, sig):
        return self.v[self.code.by_name[sig]]

    def set(self, sig, value):
        i = self.code.by_name[sig]
        if i not in self.code.params:
            raise KeyError(f"{self.path}/{sig} is not an operator value")
        self.st["p"][i] = float(value)


class Bench:
    """Programs by absolute path ('/Server 1/Block/Apts/A11/Apt') and the binding list of make_binds.py."""

    def __init__(self, tick=0.1):
        self.inst, self.codes, self.t = {}, {}, 0
        self.tick, self.n = tick, 0                               # base tick (s), ticks done
        self.clk = {"HOUR": 12.0, "MINUTE": 0.0, "SECOND": 0.0, "WDAY": 1.0, "DATE": 1.0, "MONTH": 1.0}
        self.tod = 12 * 3600.0                                    # simulated time of day, s (drives HOUR .. SECOND)

    def add(self, path, aut, cycle=1.0):
        if aut not in self.codes:
            self.codes[aut] = Code(aut)
        self.inst[path] = Instance(self.codes[aut], path, cycle)
        self.inst[path].every = max(1, int(round(cycle / self.tick)))
        return self.inst[path]

    def set_clock(self, tod_s, wday=None, date=None):
        self.tod = float(tod_s)
        if wday is not None:
            self.clk["WDAY"] = float(wday)
        if date is not None:
            self.clk["DATE"] = float(date)
        self._clk()

    def _clk(self):
        s = int(self.tod) % 86400
        self.clk.update(HOUR=float(s // 3600), MINUTE=float(s % 3600 // 60), SECOND=float(s % 60))

    def resolve(self, target):
        """'/Server 1/Block/Site/Clock/Warp' -> (instance, signal name)"""
        for p in sorted(self.inst, key=len, reverse=True):
            if target.startswith(p + "/"):
                return self.inst[p], target[len(p) + 1:]
        raise KeyError(f"no program for {target}")

    def bind(self, server, pairs):
        """pairs from make_binds.binds(): [object below the server, point, absolute target]."""
        missing = []
        for obj, point, target in pairs:
            prog, mod = self.resolve(server + "/" + obj + "/x")
            sig = (mod[:-2] + "/" + point) if mod != "x" else point
            dst = prog.code.by_name.get(sig)
            if dst is None or dst not in prog.code.inputs:
                missing.append(f"{obj} . {point}: no input block {sig}")
                continue
            try:
                src, ssig = self.resolve(target)
            except KeyError as e:
                missing.append(str(e)); continue
            if ssig not in src.code.by_name:
                missing.append(f"{target}: no signal {ssig}")
                continue
            if ssig not in src.code.public:
                missing.append(f"{target}: signal {ssig} is not public")
                continue
            if src.code.blocks[src.code.by_name[ssig]].typ in ("RO", "BO"):
                missing.append(f"{target}: an output block cannot be read as a source")
                continue
            if src.code.blocks[src.code.by_name[ssig]].typ in ("RI", "BI"):
                missing.append(f"{target}: another program's input block (not proven on EBO; bind to its source)")
                continue
            prog.links.append((dst, src, src.code.by_name[ssig]))
        return missing

    def step(self, n=1):
        """n base ticks. A program runs on the ticks that are a multiple of its cycle; its bindings deliver the
        sources' values as they were before this tick (one tick late at most, like a binding on the server)."""
        for _ in range(n):
            due = [ins for ins in self.inst.values() if self.n % ins.every == 0]
            for ins in due:
                for dst, src, sid in ins.links:
                    ins.ext[dst] = src.v[sid]
            for ins in due:
                self.clk["TCYC"] = ins.cycle
                ins.code.step(ins.v, ins.st, ins.ext, self.clk)
            self.n += 1
            self.t = self.n * self.tick
            self.tod += self.tick
            if self.n % int(round(1 / self.tick)) == 0:
                self._clk()

    def get(self, target):
        i, sig = self.resolve(target)
        return i.get(sig)

    def set(self, target, value):
        i, sig = self.resolve(target)
        i.set(sig, value)


if __name__ == "__main__":
    for f in sys.argv[1:]:
        c = Code(f)
        print(f"{f}: {len(c.blocks)} blocks compiled, {len(c.src.splitlines())} lines")
