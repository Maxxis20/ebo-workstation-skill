#!/usr/bin/env python3
"""aut.py - write an EBO / Menta Function Block program text file (.aut) from a description in Python.

    from aut import Program
    p = Program("Blink")
    osc = p.block("OSC", "Blink", params=[4, 2])
    out = p.block("BO", "BlinkOut")
    p.wire(osc, out)
    p.save("blink.aut")

Format facts are in ../reference/findings.md. Block names, pin counts and parameter counts are checked
against the editor's own catalogue (reference/MentaBlocks.xml) where the block is listed there.
"""
import math, os, re, sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
CATALOGUE = os.path.join(HERE, "..", "reference", "MentaBlocks.xml")

# flag = last number in [x,y,0,flag] = the three check boxes of the block dialog: 1 Public, 2 R/W, 4 Backup
# (editor help, "Configure a Function Block"; confirmed on production programs: PVR 7 or 3, SR 4 or 5, ALARM 5).
# These are the R/W and Backup bits a block gets when block() is not told otherwise.
BASE_FLAG = {"PVR": 6, "PVB": 6, "PVI": 6, "SR": 4, "ALARM": 4, "SHR": 4, "SHB": 4, "SHI": 4, "DELI": 4,
             "ACCUM": 6, "RAMP": 6, "DELB": 6, "PIDP": 2}
# Unit codes EBO writes in place of a unit text (seen in production programs). A unit given by one of these
# names is written as the code; anything else goes out as typed.
UNITS = {"": "", "none": "0x10001", "°C": "0x280001", "degC": "0x280001", "%": "0x200001", "ppm": "0x200002",
         "Pa": "0x230002", "s": "0x2e0007"}
# Connection blocks as the editor writes them on an Enterprise Server. A BI without its parameter list
# compiles alone, but two of them fail with "I/O terminal reused in I/O block".
IO_DEFAULT = {"RI": ["0", "3", "", "0", "0.5", "60", "0", "", "0", "0", "100", "0", "0", "0", "0", "0", "40", "0", ""],
              "BI": ["4", "", "0", "0", ".5", "0", "", "", "0", "0", "100", "0", "0", "0", "0", "0"]}
# Pin numbers in the file are not always the order drawn on the block. PIDA: taken from the shipped macro
# Heating/Control/HOTWATER.AUT (gain on 4, integral time on 5, tracking signal on 3) and its wire end points.
# PIDP numbers its pins in the order drawn (tracking signal last), seen on production programs.
PINS = {"PIDA": {"MV": 0, "SP": 1, "Mode": 2, "TSg": 3, "G": 4, "Ti": 5, "Td": 6, "DZ": 7},
        "PIDP": {"MV": 0, "SP": 1, "Mode": 2, "G": 3, "Ti": 4, "Td": 5, "DZ": 6, "TSg": 7},
        "SR": {"s": 0, "r": 1}, "SHR": {"D": 0, "c": 1}, "ACCUM": {"i": 0, "rs": 1, "rv": 2}}
SLOT = {"PIDA": {0: 0, 1: 1, 2: 2, 3: 7, 4: 3, 5: 4, 6: 5, 7: 6}}   # pin number -> position on the block, from the top
EXPR = {"XPR", "XPB", "XPI"}                      # one parameter in braces, inputs = letters used
OPERATOR = re.compile(r"^Op")                     # operator blocks (OpR, OpW, Op?:, Op- ...): not in the catalogue


class Block:
    def __init__(self, prog, typ, name, params, unit, desc, public, module, n_in, rw=None, backup=None):
        self.prog, self.typ, self.name, self.params = prog, typ, name, params
        self.unit, self.desc, self.public, self.module = unit, desc, public, module
        self.rw, self.backup = rw, backup
        self.n_in = n_in
        self.id = None; self.x = self.y = 0

    @property
    def full_name(self):
        return f"{self.module}\\{self.name}" if self.module and self.name else self.name

    # Geometry in grid cells, measured off the editor with a calibration sheet (reference/findings.md).
    TWO_PARAM = {"DELAY", "LIMIT", "HYST", "OSC", "CURVE"}        # 10 wide, 14 high, pin and output at 7
    SATELLITE = {"OpR", "OpW", "OpB"}                              # constant operators: 9 x 3, output at the top

    def size(self):
        t = self.typ
        if t in EXPR:
            n = self.n_in
            return max(10, math.ceil(1.5 * len(str(self.params[0])) + 2.5)), (10 if n <= 3 else 3 * n - 1)
        if t in ("RI", "BI", "II"):
            return 18, (10 if t == "RI" else 6)                    # 8 cells of input stub, then the body
        if t in ("RO", "BO", "IO"):
            return 16, 6                                           # body 10, then the output stub
        if t == "PIDA":
            return 15, 27
        if t == "SR":
            return 12, 10
        if t in self.TWO_PARAM:
            return 10, 14
        if t in self.SATELLITE:
            return 9, 3
        if t in ("AND", "OR", "XOR"):
            return 6, 6
        g = self.prog.geo.get(t)                                   # the editor's own shape, 5 px per cell
        return (g[0], g[1]) if g else (10, 10)

    def out_xy(self, idx=0):
        w, h = self.size()
        g = self.prog.geo.get(self.typ)
        if g and g[3] is not None and not self._special():
            return self.x + w, self.y + g[3]
        return self.x + w, self.y + (h + 1) // 2

    def _special(self):
        """Types whose geometry is worked out here and not taken from the catalogue."""
        t = self.typ
        return (t in EXPR or t in ("RI", "BI", "II", "RO", "BO", "IO", "PIDA", "SR", "AND", "OR", "XOR")
                or t in self.TWO_PARAM or t in self.SATELLITE)

    def in_xy(self, pin):
        w, h = self.size()
        n = max(1, self.n_in)
        if self.typ == "PIDA":
            dy = 3 + 3 * SLOT["PIDA"][pin]
        elif not self._special() and self.typ in self.prog.geo and pin < len(self.prog.geo[self.typ][2]):
            dy = self.prog.geo[self.typ][2][pin]
        elif self.typ in ("AND", "OR", "XOR"):
            dy = 1 + 4 * pin
        elif n == 1:
            dy = (h + 1) // 2
        elif n == 2:
            dy = (2, 8)[pin]
        elif n == 3:
            dy = (1, 5, 9)[pin]
        else:
            dy = 1 + 3 * pin
        return self.x, self.y + dy

    def line(self):
        flag = BASE_FLAG.get(self.typ, 0)
        if self.rw is not None:
            flag = flag & ~2 | (2 if self.rw else 0)
        if self.backup is not None:
            flag = flag & ~4 | (4 if self.backup else 0)
        flag |= 1 if self.public else 0
        unit = UNITS.get(self.unit, self.unit)
        if self.typ in EXPR:
            par = "{" + str(self.params[0]) + "}"
        elif self.typ == "CURVE":
            lim, pts = self.params[0], self.params[1:]
            pairs = [f"{fmt(pts[i])},{fmt(pts[i + 1])}" for i in range(0, len(pts), 2)]
            par = "(" + fmt(lim) + "," + ", ".join(pairs) + ")"
        elif self.typ == "COMENT":
            return f'#{self.id} "" [{self.x},{self.y},0,0] \'\',\'\' = COMENT {{Arial,-13,700,0,0,0,0,0,0 :{self.params[0]}}},5'
        elif self.typ == "ALARM":
            on, off, prio, text = self.params
            par = f"({fmt(on)},{fmt(off)},{fmt(prio)},'','','{text}','{text}')"
        else:
            par = "(" + ",".join(fmt(v) for v in self.params) + ")"
        return f'#{self.id} "{self.full_name}" [{self.x},{self.y},0,{flag}] \'{unit}\',\'{self.desc}\' = {self.typ} {par}'


class Port:
    """One output of a block that has several (an HFB): what wire() takes as a source."""
    def __init__(self, block, idx):
        self.block, self.idx = block, idx

    def out_xy(self):
        return self.block.out_xy(self.idx)


def _b(s):
    """The block behind a wire source (a Block, or a Port of one)."""
    return s.block if isinstance(s, Port) else s


def _k(s):
    """Key of the net a wire source starts: block and output number."""
    return (id(_b(s)), s.idx if isinstance(s, Port) else 0)


class HFB(Block):
    """Hierarchical function block: a diagram of its own, shown as one block on the level above.

        f = p.hfb("Fan_Control", module="FAN")
        pr = f.inp("Pressure"); run = f.inp("Run", binary=True)     # pins in, usable as sources inside
        ... f.block(...), f.wire(...), f.alarm(...), f.hfb(...)      # the same calls as on the program
        f.out("Ctrl", pid)                                          # pin out, fed by a block inside
        p.wire(te, f, "Pressure"); p.wire(f.o("Ctrl"), ro)          # outside: pins by name

    Pins are numbered in the order they are made (the editor numbers them by the block ids inside). Blocks
    inside keep their own module names; constants are those of the program."""
    def __init__(self, prog, name, module):
        Block.__init__(self, prog, "HFB", name, [], "", "", False, module, 0)
        self.inner = Program(_parent=prog)
        self.inner._is_inner = True
        self.in_names, self.out_names = [], []

    n_in = property(lambda self: len(self.in_names), lambda self, v: None)

    def __getattr__(self, k):                                     # block, wire, const, alarm, hfb ... of the inside
        if k in ("block", "wire", "const", "alarm", "hfb", "blocks", "wires"):
            return getattr(self.inner, k)
        raise AttributeError(k)

    def inp(self, name, binary=False):
        self.in_names.append(name)
        return self.inner.block("HFDI" if binary else "HFAI", name)

    def out(self, name, src, binary=False):
        self.out_names.append(name)
        o = self.inner.block("HFDO" if binary else "HFAO", name)
        self.inner.wire(src, o)
        return self.o(name)

    def o(self, name):
        return Port(self, self.out_names.index(name))

    # Seen on production programs: height 3 N + 7 cells for N = the larger pin count, made even; the pins of a
    # side are spread at floor((H - 2) / (n - 1)) cells, centred. Exception seen in the editor (heights 14 and 20):
    # a side with exactly two pins has them at rows 2 and H - 2. Three pins on a side: not seen yet.
    def size(self):
        n = max(len(self.in_names), len(self.out_names), 1)
        h = 3 * n + 7
        return 12, h + h % 2

    def _row(self, i, n):
        h = self.size()[1]
        if n <= 1:
            return h // 2
        if n == 2:
            return 2 if i == 0 else h - 2
        step = (h - 2) // (n - 1)
        return (h - step * (n - 1)) // 2 + step * i

    def in_xy(self, pin):
        return self.x, self.y + self._row(pin, len(self.in_names))

    def out_xy(self, idx=0):
        return self.x + self.size()[0], self.y + self._row(idx, len(self.out_names))

    def line(self):
        return f'#{self.id} "{self.full_name}" [{self.x},{self.y},0,0] \'\',\'\' = HFB {{}}'


def fmt(v):
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, float):
        return repr(v) if v != int(v) else str(int(v))
    return str(v)


def expr_inputs(expr):
    """Input letters of an expression, in pin order: alphabetical with capitals and lower case mixed
    (a, B, C, d), which is how production programs are wired. Capital = analog input, lower case =
    binary. Names of constants (two letters or more) are not inputs."""
    letters = sorted(set(re.findall(r"(?<![A-Za-z0-9_])([A-Za-z])(?![A-Za-z0-9_])", expr)), key=str.lower)
    if len({c.lower() for c in letters}) != len(letters):
        raise ValueError(f"expression {expr!r} uses one letter in both cases")
    return letters


class Program:
    def __init__(self, title="", cycle_ms=1000, _parent=None):
        self.title, self.cycle_ms = title, cycle_ms
        self.blocks, self.wires, self.consts, self.binds = [], [], [], []
        self.cat = {}
        self.geo = {}                                           # type -> (width, height, input rows, output row), cells
        self._names = set()                                     # block names of the whole program, HFBs included
        if _parent is not None:                                 # the inside of an HFB shares what is program-wide
            self.consts, self.binds, self._names = _parent.consts, _parent.binds, _parent._names
            self.cat, self.geo = _parent.cat, _parent.geo
        elif os.path.exists(CATALOGUE):
            for b in ET.parse(CATALOGUE).getroot().iter("block"):
                sh, static = b.find("shape"), b.find("inputs") is None or b.find("inputs").get("type") == "static"
                if sh is not None and static and int(sh.get("width", 0)) >= 25:
                    outs = [int(o.get("offset")) // 5 for o in b.findall(".//output")]
                    self.geo[b.get("name")] = (int(sh.get("width")) // 5, int(sh.get("height")) // 5,
                                               [int(i.get("offset")) // 5 for i in b.findall(".//input")],
                                               outs[0] if outs else None)
                self.cat[b.get("name")] = (len(b.findall(".//input")),
                                           b.find("inputs").get("type") if b.find("inputs") is not None else "static",
                                           len(b.findall(".//parameter")))

    # --- content -----------------------------------------------------------------------------------
    def block(self, typ, name="", params=(), unit="", desc="", public=False, module="", inputs=None,
              rw=None, backup=None):
        """rw / backup: the R/W and Backup check boxes; None keeps what the block type usually carries."""
        for what, text in (("unit", unit), ("description", desc), ("name", name)):
            if "'" in text:      # .aut strings are in single quotes: one inside ends it (the check stops at that line)
                raise ValueError(f"block {name}: no single quote (') in the {what}: {text}")
        params = list(params)
        if typ in IO_DEFAULT and len(params) != len(IO_DEFAULT[typ]):
            head, params = params, list(IO_DEFAULT[typ])            # RI: a single value given = filter time constant
            if typ == "RI" and head:
                params[0] = fmt(head[0])
        if typ in EXPR:
            n_in = len(expr_inputs(str(params[0])))
        elif inputs is not None:
            n_in = inputs
        elif typ in self.cat:
            n_in = self.cat[typ][0]
        else:
            n_in = 0
        if typ in self.cat and typ not in EXPR and typ not in ("CURVE", "ALARM") and typ not in IO_DEFAULT:
            want = self.cat[typ][2]
            if len(params) != want:
                raise ValueError(f"{typ} {name!r}: {len(params)} parameters given, catalogue lists {want}")
        elif typ not in self.cat and not OPERATOR.match(typ) and typ != "COMENT":
            raise ValueError(f"{typ}: not in the block catalogue")
        full = f"{module}\\{name}" if module else name
        if name and typ not in ("HFAI", "HFDI", "HFAO", "HFDO"):
            if full in self._names:
                raise ValueError(f"duplicate block name {full!r}")
            self._names.add(full)
        b = Block(self, typ, name, params, unit, desc, public, module, n_in, rw, backup)
        self.blocks.append(b)
        return b

    def hfb(self, name, module=""):
        """A hierarchical function block on this level; see class HFB."""
        h = HFB(self, name, module)
        self.blocks.append(h)
        return h

    def check(self):
        """Wiring faults that the compiler would refuse or that are surely mistakes, as text lines: an input left
        open, a binary signal on an analog pin or the other way round. Looks into HFBs. Empty list = nothing found."""
        kind_out = {"XPB": "b", "XPR": "a", "XPI": "a", "HFAI": "a", "HFDI": "b", "OpB": "b", "OpR": "a", "OpW": "a"}
        if os.path.exists(CATALOGUE) and not hasattr(Program, "_kinds"):
            Program._kinds = {}
            for b in ET.parse(CATALOGUE).getroot().iter("block"):
                k = lambda t: "b" if t == "binary" else "a"
                Program._kinds[b.get("name")] = ([k(i.get("type")) for i in b.findall(".//input")],
                                                 [k(o.get("type")) for o in b.findall(".//output")])
        kinds = getattr(Program, "_kinds", {})
        def out_kind(s):
            blk = _b(s)
            if isinstance(blk, HFB):
                o = [x for x in blk.inner.blocks if x.typ in ("HFAO", "HFDO")][s.idx]
                return "b" if o.typ == "HFDO" else "a"
            if blk.typ in kind_out:
                return kind_out[blk.typ]
            return (kinds.get(blk.typ, ([], []))[1] or [None])[0]
        def in_kinds(d):
            if isinstance(d, HFB):
                return ["b" if x.typ == "HFDI" else "a" for x in d.inner.blocks if x.typ in ("HFAI", "HFDI")]
            if d.typ in EXPR:
                return ["a" if c.isupper() else "b" for c in expr_inputs(str(d.params[0]))]
            if d.typ == "HFDO":
                return ["b"]
            if d.typ in kinds and self.cat.get(d.typ, (0, ""))[1] == "static":
                return kinds[d.typ][0]
            return None
        bad = []
        if not getattr(self, "_is_inner", False):               # program-wide rules, once
            self._demote_shared()
            pub = {n for n, _v, _u, p in self.consts if p}
            for b in self.all_blocks():
                if (b.typ in EXPR or b.typ.startswith("Op")) and b.params:
                    for n in pub:
                        if re.search(r"(?<![A-Za-z0-9_\\])" + re.escape(n) + r"(?![A-Za-z0-9_])", str(b.params[0])):
                            bad.append(f"{b.typ} {b.full_name}: public constant {n} inside an expression or a constant block")
        for b in self.blocks:
            if b.typ == "COMENT":
                continue
            want = in_kinds(b); label = f"{b.typ} {b.full_name or '(no name)'}"
            got = {p: s for s, d, p in self.wires if d is b}
            if want is not None and b.typ not in ("RI", "BI", "II"):     # their input is the terminal, bound outside
                for i, k in enumerate(want):
                    if i not in got:
                        bad.append(f"{label}: input {i} not connected")
                    else:
                        ok = out_kind(got[i])
                        if ok and ok != k:
                            bad.append(f"{label}: input {i} wants {'binary' if k == 'b' else 'analog'}, "
                                       f"gets {'binary' if ok == 'b' else 'analog'} from {_b(got[i]).typ} {_b(got[i]).full_name}")
            # integer vs real on a block that is not an expression: the server passes the raw bits, no conversion
            # (seen live: XPI 1 -> DELR read 1.4e-45, so a latch through it fell back to 0; offline models miss it).
            # Feed delays and samples from XPR (real loops are proven live; DELI / SHI were not tried).
            if os.path.exists(CATALOGUE) and b.typ not in EXPR and not isinstance(b, HFB):
                num = getattr(Program, "_num", None)
                if num is None:
                    num = Program._num = {}
                    for blk in ET.parse(CATALOGUE).getroot().iter("block"):
                        num[blk.get("name")] = ([i.get("type") for i in blk.findall(".//input")],
                                                [o.get("type") for o in blk.findall(".//output")])
                ins_t = num.get(b.typ, ([], []))[0]
                for i, s in got.items():
                    sb = _b(s)
                    if isinstance(sb, HFB) or i >= len(ins_t) or sb.typ == "HFAI" or b.typ == "HFAO":     # terminals carry what is wired outside
                        continue
                    o = "integer" if sb.typ == "XPI" else "real" if sb.typ == "XPR" else (num.get(sb.typ, ([], [None]))[1] or [None])[0]
                    if {o, ins_t[i]} == {"integer", "real"}:
                        bad.append(f"{label}: input {i} is {ins_t[i]}, gets {o} from {sb.typ} {sb.full_name or '(no name)'} "
                                   f"(raw bits, no conversion: make the source an XPR and keep DELR / SHR)")
            if b.typ in ("PIDA", "PIDP") and os.path.exists(CATALOGUE):
                # TSg from anything but the block's own output (a DELR of a final command after an interlock /
                # manual level): on EBO the output swings between its limits every cycle (seen: conference room floor,
                # apartment block DHW 0 <-> 100 %). Write such a loop as a velocity PI in
                # expressions (findings, "PIDA with TSg = the FINAL valve command").
                pin = PINS[b.typ]["TSg"]                       # the file's pin number, not the drawn order of the catalogue
                if pin in got and _b(got[pin]) is not b:
                    src = _b(got[pin])
                    bad.append(f"{label}: TSg from {src.typ} {src.full_name or '(no name)'}, not from its own output "
                               f"(swings 0 <-> max on EBO; use a velocity PI in expressions)")
            if isinstance(b, HFB):
                bad += [f"{b.name} / {x}" for x in b.inner.check()]
        return bad

    def _demote_shared(self):
        """The compiler refuses a public constant that is written in more than one place ("Public constant used
        more than once: X", EBO 7.1). Such a constant is made private here: it keeps its value everywhere, but is
        no longer a property of the program object. Names end up in self.demoted; save() says so."""
        uses = {}
        for b in self.all_blocks():
            if b.typ not in EXPR and b.typ not in ("COMENT", "ALARM"):
                for v in b.params:
                    if isinstance(v, str):
                        uses[v] = uses.get(v, 0) + 1
        self.demoted = getattr(self, "demoted", [])
        for i, (n, v, u, pub) in enumerate(self.consts):
            if pub and uses.get(n, 0) > 1:
                self.consts[i] = (n, v, u, False); self.demoted.append(n)

    def all_blocks(self):
        """Every block, those inside HFBs included."""
        for b in self.blocks:
            yield b
            if isinstance(b, HFB):
                yield from b.inner.all_blocks()

    def alarm(self, name, src, text="", delay_on=0, delay_off=0, priority=0, module="", desc=""):
        """ALARM block on a binary signal. On the server it becomes an alarm object below the module, named as the
        block, with `text` as its message."""
        if "'" in text:      # the .aut string is in single quotes: one inside ends it, and the server shows no text
            raise ValueError(f"alarm {name}: no single quote (') in the alarm text: {text}")
        a = self.block("ALARM", name, [delay_on, delay_off, priority, text], desc=desc, public=True, module=module)
        self.wire(src, a)
        return a

    def const(self, name, value, unit="", public=True, bind=None):
        """Named constant, usable as a block parameter (DELAY, FILT, CURVE, LIMIT ...).

        public=True: shows as a property of the program object and can be changed and bound there, but cannot be
        used inside an expression block. public=False: usable in XPR / XPB / XPI by its name, not visible outside.
        bind: path of a value the constant follows ('../Folder/Object/Value'), stored in the file itself."""
        self.consts.append((name, value, unit, public))
        if bind:
            self.binds.append((name, bind))
        return name

    def wire(self, src, dst, pin=0):
        if isinstance(src, HFB):
            raise ValueError(f"HFB {src.name!r}: name the output, wire(hfb.o('Name'), ...)")
        if _b(src) not in self.blocks or dst not in self.blocks:
            raise ValueError(f"wire {_b(src).name!r} -> {dst.name!r}: both ends must be on the same diagram level")
        if isinstance(dst, HFB):
            pin = dst.in_names.index(pin) if isinstance(pin, str) else pin
        elif isinstance(pin, str) and dst.typ in PINS:          # named pin
            pin = PINS[dst.typ][pin]
        elif isinstance(pin, str):                              # letter of an expression block
            pin = expr_inputs(str(dst.params[0])).index(pin)
        if dst.n_in and pin >= dst.n_in and (isinstance(dst, HFB) or self.cat.get(dst.typ, (0, "static"))[1] == "static"):
            raise ValueError(f"{dst.typ} {dst.name!r} has no input {pin}")
        if any(w[1] is dst and w[2] == pin for w in self.wires):
            raise ValueError(f"{dst.typ} {dst.name!r} input {pin} wired twice")
        self.wires.append((src, dst, pin))

    # --- layout and routing -------------------------------------------------------------------------
    def layout(self, x0=8, y0=4, gap_y=6, band_gap=8, pitch=2):
        """Lay out and route; when wires still share a row (a ring of outputs and foreign pins that no track order
        can untangle), push the source block of one of them a row down and try again."""
        self._nudge = {}
        for _ in range(40):
            self._layout(x0, y0, gap_y, band_gap, pitch)
            bad = self.overlaps()
            if not bad:
                return
            b = next(_b(r[2]) for r in self.routes.values() if (_b(r[2]).full_name or "?") == bad[0][0])
            self._nudge[id(b)] = self._nudge.get(id(b), 0) + 1

    def _layout(self, x0, y0, gap_y, band_gap, pitch):
        """Columns by signal depth, shared by all modules; one band per module; wires in free channels.

        Between two columns is a vertical channel, clear of blocks from top to bottom of the sheet, with
        one track per net. A wire to the next column of the same band goes out to its track, along it and
        into the pin. Any other wire climbs its track to a lane above the destination band, runs along
        the lane to a track in the channel left of the destination column and drops to the pin. So no
        wire crosses a block. Set values sit one column before the first block that reads them, and
        constant operators sit directly left of the pin they feed."""
        self.blocks = [b for b in self.blocks if not (b.typ == "COMENT" and b.module is None)]   # titles of a former pass
        B = [b for b in self.blocks if b.typ != "COMENT"]
        order = {id(b): i for i, b in enumerate(B)}
        sat = {id(b) for b in B if b.typ in Block.SATELLITE}
        fwd = [(_b(s), d, p) for s, d, p in self.wires if order[id(_b(s))] < order[id(d)]]
        depth = {id(b): 0 for b in B}
        for _ in range(len(B)):
            ch = False
            for s, d, _p in fwd:
                if id(s) in sat:
                    continue
                if depth[id(d)] < depth[id(s)] + 1:
                    depth[id(d)] = depth[id(s)] + 1; ch = True
            if not ch:
                break
        has_in = {id(d) for _s, d, _p in self.wires}
        for b in B:                                             # sources as late as possible
            if id(b) not in has_in and b.typ not in ("RI", "BI", "II", "HFAI", "HFDI") and id(b) not in sat:
                use = [depth[id(d)] for s, d, _p in self.wires if _b(s) is b]
                if use:
                    depth[id(b)] = max(0, min(use) - 1)
        modules = []
        for b in B:
            if b.module not in modules:
                modules.append(b.module)
        ncol = max(depth.values()) + 1
        col = lambda b: depth[id(_b(b))]
        # nets: source -> destinations; classify each destination as adjacent or by lane
        nets = {}
        for s, d, p in self.wires:
            if id(_b(s)) in sat:
                continue
            nets.setdefault(_k(s), (s, []))[1].append((d, p))
        adjacent = lambda s, d: col(d) == col(s) + 1 and d.module == _b(s).module
        tracks = [dict() for _ in range(ncol + 1)]              # tracks[c + 1] = channel right of column c
        lanes = {m: dict() for m in modules}
        for sid, (s, dst) in nets.items():
            tracks[col(s) + 1].setdefault(sid, len(tracks[col(s) + 1]))
            for d, _p in dst:
                if not adjacent(s, d):
                    tracks[col(d)].setdefault(sid, len(tracks[col(d)]))
                    lanes[d.module].setdefault(sid, len(lanes[d.module]))
        feeds_sat = [False] * (ncol + 1)                        # channel left of column c holds satellites
        for s, d, _p in self.wires:
            if id(_b(s)) in sat:
                feeds_sat[col(d)] = True
        colw = [max([b.size()[0] for b in B if col(b) == c and id(b) not in sat] or [10]) for c in range(ncol)]
        chan_x, X, x = [], [], x0
        for c in range(ncol):
            chan_x.append(x + 2)                                # first track of the channel left of column c
            x += 3 + pitch * len(tracks[c]) + (12 if feeds_sat[c] else 0) + (2 if tracks[c] else 0)
            X.append(x); x += colw[c]
        chan_x.append(x + 2)
        y = y0; lane_y = {}
        for m in modules:
            if m:
                self._title(m, x0, y); y += 5
            lane_y[m] = y
            y += pitch * len(lanes[m]) + 4
            bottom = y
            for c in range(ncol):
                yy = y
                for b in B:
                    if b.module == m and col(b) == c and id(b) not in sat:
                        yy += self._nudge.get(id(b), 0)
                        b.x, b.y = X[c], yy; yy += b.size()[1] + gap_y
                bottom = max(bottom, yy)
            y = bottom + band_gap
        for s, d, p in self.wires:
            if id(_b(s)) in sat:
                ix, iy = d.in_xy(p); s.x, s.y = ix - 11, iy - 1
        # Track order inside each channel. A wire leaving a block runs right to its track; a wire entering a pin
        # comes from its track on the left. When an output and a foreign pin sit on the same row, the two pieces
        # share that row, and they lie on top of each other unless the leaving net has the track further left.
        for ch in range(ncol + 1):
            out_row, in_rows = {}, {}
            for sid, (s, dst) in nets.items():
                if sid not in tracks[ch]:
                    continue
                if col(s) == ch - 1:
                    out_row[sid] = s.out_xy()[1]
                in_rows[sid] = {d.in_xy(p)[1] for d, p in dst if col(d) == ch}
            before = {n: {m for m in tracks[ch] if m != n and n in out_row and out_row[n] in in_rows[m]} for n in tracks[ch]}
            todo, done = sorted(tracks[ch], key=tracks[ch].get), []
            while todo:                                         # leftmost first: a net nobody still has to precede
                free = [n for n in todo if not any(n in before[m] for m in todo if m != n)]
                n = free[0] if free else todo[0]                # a ring of such pairs cannot be untangled by order
                todo.remove(n); done.append(n)
            tracks[ch] = {n: i for i, n in enumerate(done)}
        # routes
        self.routes = {}
        for sid, (s, dst) in nets.items():
            ox, oy = s.out_xy(); oy += 1                       # a wire point is drawn one cell above its y
            xs = chan_x[col(s) + 1] + pitch * tracks[col(s) + 1][sid]
            br = []
            for d, p in dst:
                ix, iy = d.in_xy(p); iy += 1
                if adjacent(s, d):
                    br.append([(xs, iy)] if iy != oy else [])
                else:
                    ly = lane_y[d.module] + pitch * lanes[d.module][sid]
                    xd = chan_x[col(d)] + pitch * tracks[col(d)][sid]
                    br.append([(xs, ly), (xd, ly), (xd, iy)])
                br[-1].append((d, p))
            self.routes[sid] = ((xs, oy), br, s)

    def segments(self):
        """Every drawn wire piece as (net id, (x1, y1), (x2, y2)), from the routes of layout()."""
        seg = []
        for sid, ((jx, jy), br, s) in self.routes.items():
            ox, oy = s.out_xy(); seg.append((sid, (ox, oy + 1), (jx, jy)))
            for path in br:
                last = (jx, jy)
                for q in path:
                    if isinstance(q[0], Block):
                        ix, iy = q[0].in_xy(q[1]); q = (ix, iy + 1)
                    seg.append((sid, last, q)); last = q
        return [g for g in seg if g[1] != g[2]]

    def overlaps(self):
        """Pairs of wire pieces of different nets that lie on top of each other (same line, shared length)."""
        seg, bad = self.segments(), []
        name = lambda sid: _b(self.routes[sid][2]).full_name or "?"
        for i, (n1, a1, b1) in enumerate(seg):
            for n2, a2, b2 in seg[i + 1:]:
                if n1 == n2:
                    continue
                for k in (0, 1):                                # k = the axis both pieces are constant on
                    if a1[k] == b1[k] == a2[k] == b2[k]:
                        lo = max(min(a1[1 - k], b1[1 - k]), min(a2[1 - k], b2[1 - k]))
                        hi = min(max(a1[1 - k], b1[1 - k]), max(a2[1 - k], b2[1 - k]))
                        if hi > lo:
                            bad.append((name(n1), name(n2), "xy"[k], a1[k], lo, hi))
        return bad

    def _title(self, text, x, y):
        t = Block(self, "COMENT", "", [text], "", "", False, None, 0)
        t.x, t.y = x, y
        self.blocks.append(t)

    # --- output ------------------------------------------------------------------------------------
    def _body(self):
        """Block and wire lines of this diagram level; an HFB is followed by its own level in braces."""
        if not hasattr(self, "routes"):
            self.layout()
        for i, b in enumerate(self.blocks, 1):
            b.id = i
        L = []
        for b in self.blocks:
            L.append(b.line())
            if isinstance(b, HFB):
                L += ["{"] + b.inner._body() + ["}"]
        def pts(path):
            return ";".join(f"{q[0].id},{q[1]}" if isinstance(q[0], Block) else f"{q[0]},{q[1]}" for q in path)
        for s, d, p in self.wires:                             # constant operators: one direct wire each
            if _k(s) not in self.routes:
                L.append(f">{s.id}:0 = {{{{{d.id},{p}}}}}")
        for sid, ((jx, jy), br, s) in sorted(self.routes.items(), key=lambda kv: (_b(kv[1][2]).id, kv[0][1])):
            head = f">{_b(s).id}:{sid[1]} = "
            if len(br) == 1:
                first = "" if len(br[0]) == 1 else f"{jx},{jy};"
                L.append(head + f"{{{{{first}{pts(br[0])}}}}}")
            else:
                L.append(head + f"{{{{{jx},{jy}" + "".join("{" + pts(x) + "}" for x in br) + "}}")
        return L

    def text(self):
        self._demote_shared()
        L = ["[Aut]", "#1,8,7", "{41,27"] + self._body()
        L += ["}", "[Const]", "{"]
        L += [f"{n}~{fmt(v)}~'{UNITS.get(u, u)}'~{1 if pub else 0}~1~''" for n, v, u, pub in self.consts]
        L += ["}"]
        if self.binds:
            L += ["[InitialBindings]", "{"] + [f"{n};{path}" for n, path in self.binds] + ["}"]
        L += ["[Fin]"]
        return "\r\n".join(L) + "\r\n"

    def all_overlaps(self):
        out = list(self.overlaps())
        for b in self.blocks:
            if isinstance(b, HFB):
                if not hasattr(b.inner, "routes"):
                    b.inner.layout()
                out += b.inner.all_overlaps()
        return out

    def save(self, path):
        with open(path, "w", encoding="latin-1", newline="") as f:
            f.write(self.text())
        if getattr(self, "demoted", None):
            print(f"note: {len(self.demoted)} constants used in more than one place were written private "
                  f"(EBO allows a public constant once): {', '.join(self.demoted)}", file=sys.stderr)
        for n1, n2, axis, at, lo, hi in self.all_overlaps():
            print(f"warning: wires of {n1} and {n2} overlap at {axis} = {at}, {lo} ... {hi}", file=sys.stderr)
        return path

    def expected(self):
        """What an export of the loaded program must show: modules, constants, start values of parameter blocks."""
        par = {}
        for b in self.all_blocks():
            if b.typ in ("PVR", "PVB", "PVI") and b.public and b.name:
                par.setdefault(b.module, {})[b.name] = float(b.params[0])
        return {"modules": sorted({b.module for b in self.all_blocks() if b.module and b.typ != "HFB"}),
                "constants": {n: float(v) for n, v, _u, pub in self.consts if pub}, "parameters": par,
                "stats": self.stats()}

    def stats(self):
        real = [b for b in self.all_blocks() if b.typ not in ("COMENT", "HFB")]
        return {"blocks": len(real), "wires": len(self.wires), "constants": len(self.consts),
                "public": sum(1 for b in real if b.public),
                "modules": sorted({b.module for b in real if b.module}),
                "hfb": sum(1 for b in self.all_blocks() if b.typ == "HFB")}


if __name__ == "__main__":
    p = Program("Blink")
    o = p.block("OSC", "Blink", params=[4, 2]); p.wire(o, p.block("BO", "BlinkOut"))
    sp = p.block("PVR", "SP", params=[21.5], public=True)
    hy = p.block("HYST", "Above20", params=[20, 19]); p.wire(sp, hy); p.wire(hy, p.block("BO", "Above20Out"))
    sys.stdout.write(p.text())
