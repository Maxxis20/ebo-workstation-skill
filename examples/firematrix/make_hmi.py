#!/usr/bin/env python3
"""make_hmi.py - the operator pages of the fire matrix (the task, section 4; PROMPT.md), EBO 7.1 graphics (TGML).

    Matrix.tgml       /Server 1/Fire/Matrix: causes down, effects across, every cell live (letter, waiting with the
                      seconds left and a slow blink, commanded, confirmed, failed, overruled, drill dashed); row
                      headers lit with the zone's state, its time and "1st"; column headers with the effect's state,
                      command and source; the fire mode strip with Restart.
    Overview.tgml     /Server 1/Fire/Overview: building section (4 floors x 2 zones coloured by state, AHUs and fans,
                      risers with every damper as a bow-tie, stairs and their fans, doors, lift shafts with the car,
                      air marks only where air flows), a card (fire mode, first zone, active zones, failed effects,
                      panel, test / drill, restart).
    Popup.tgml        ONE damper pop-up, loaded into every damper folder as /Server 1/Fire/Dampers/<id>/Popup and
                      bound to that folder's programs: state, command source, limit lamps, travel against the limit,
                      last times against commissioning, last test, alarms, acknowledge, "test this damper" (confirm).
    Tests.tgml        /Server 1/Fire/Tests: damper test report (16 rows), schedule, full / zone test, stop, status.
    Firefighter.tgml  /Server 1/Fire/Firefighter: enable, per zone "AHU off" / "extract on", banner; fire drill;
                      the fire panel simulator (bench only: line states, common fault, silenced, reset).
    hmi_binds.json    [[graphic below the server, bind name, absolute target], ...] for `ebox.py bind` (deploy.sh
                      step 8); a target ending in "/" is an object (a Link).
    *_preview*.png    rendered with values of the OFFLINE model (autsim.py) in scripted situations
                      (tgml_live_preview.py: the graphics' own scripts run in node; not screenshots of EBO).

    python3 make_hmi.py [--no-preview]

TGML forms: only those seen working in WorkStation (reference/findings.md "Graphics", the spot-price and step
examples): text, value, text_by, rect_by / fill_by (ConvertValue), lamp, alarm_state, set_button, step_button,
toggle-style button, pump circle, flow marks, Visibility blink, a script that sets Fill / Stroke / Content / Top /
Height of its own element, StrokeDashArray. New here and NOT yet seen in WorkStation: `link()` (page navigation and
the damper pop-ups, from production graphics), the confirm box of "test this damper" (getChild + setValue of two
binds from one click). Every bound signal is checked against the programs' public signals.
"""
import csv, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "scripts"))
from tgml import Graphic, FONT                                                              # noqa: E402
from xml.sax.saxutils import escape                                                         # noqa: E402

load = lambda n: json.load(open(os.path.join(HERE, n)))
EFF = load("effects.json"); SITE = EFF["site"]; EFFS = EFF["effects"]
ZONES = load("zones.json")["zones"]; DAMPERS = load("dampers.json")["dampers"]
SRV, F = SITE["server"], SITE["folder"]
B = f"{SRV}/{F}"
IO = {**load("damper_io.json"), **load("engine_io.json"), **load("plant_io.json"), **load("stair_io.json")}
STAIRS = load("stairs.json")["stairs"]
ALARMS = {"Cause": [f"Alarms/{p}_{z['id']}" for z in ZONES for p in ("Fire", "Line")] +
                   ["Alarms/Panel_Fault", "Alarms/Bus_Lost", "Alarms/Restart_Failed"],
          "Effect": ["Alarms/Effect_Failed", "Alarms/Path_Not_Proven"],
          "Damper": [f"Alarms/{a}" for a in ("Travel", "Mismatch", "LS_Fault", "Power", "Test_Fail")],
          "Stair": ["Alarms/Overpressure", "Alarms/Pressure_Low"]}
ZI = {z["id"]: k for k, z in enumerate(ZONES, 1)}
EI = {e["id"]: e for e in EFFS}
LET = {e["id"]: ({v: k for k, v in e["letters"].items()}) for e in EFFS}        # 0 -> safe letter, 1 -> energise

# --- palette: dark text on light fills; red / yellow only for real alarms and faults; nothing under 11 px ----------
BG = "#EEF0F3"; CARD = "#FFFFFF"; EDGE = "#C9CED6"; INK = "#1F2329"; INK2 = "#3C4043"; GREY = "#5F6368"
MUTE = "#80868B"; VAL = "#0B57D0"; OK_C = "#1E6B34"; ALM = "#D93025"; ALM_T = "#F6CFCB"; LF_T = "#FBE7A1"
AWAIT_T = "#CFD8E3"; DRILL = "#1A73E8"; DRILL_T = "#D6E4F7"; IDLE = "#F1F3F4"; NEUTRAL = "#5F6368"
CMD_F = "#E3E7ED"; FF_C = "#6A1B9A"; DUCT = "#B8C7DA"; AIR = "#2F6DB5"; SMOKE = "#5F6368"
ZSTATE = [(0, "normal", OK_C), (1, "FIRE ALARM", ALM), (2, "LINE FAULT", "#8A5A00"), (3, "awaiting restart", INK2),
          (4, "DRILL", DRILL)]
ZFILL = {0: "#F8F9FA", 1: ALM_T, 2: LF_T, 3: AWAIT_T, 4: DRILL_T}
DSTATE = [(0, "CLOSED", INK2), (1, "OPENING", VAL), (2, "OPEN", OK_C), (3, "CLOSING", VAL), (4, "TRAVEL FAULT", ALM),
          (5, "MISMATCH", ALM), (6, "LIMIT SWITCH FAULT", ALM), (7, "POWER LOSS", ALM)]
DFILL = {0: INK2, 1: "#8AB4F8", 2: "#FFFFFF", 3: "#8AB4F8", 4: ALM, 5: ALM, 6: ALM, 7: ALM}
SOURCE = [(0, "normal BMS", INK2), (1, "damper test", VAL), (2, "live drill", DRILL), (3, "fire matrix", INK),
          (4, "firefighter", FF_C)]
ESTATE = {0: IDLE, 1: "#FFFFFF", 2: "#AECBFA", 3: NEUTRAL, 4: ALM}
VERDICT = [(0, "no test yet", MUTE), (1, "PASS", OK_C), (2, "FAIL", ALM), (3, "ABORTED", "#8A5A00")]
PHASE = [(0, "idle", MUTE), (1, "closing", VAL), (2, "hold", VAL), (3, "opening", VAL), (4, "done", INK2),
         (5, "aborted", "#8A5A00")]
STEPS = [(0, "normal", OK_C), (1, "AWAITING RESTART", INK2)] + [(s["step"], f"step {s['step']}: {s['name']}", VAL)
                                                                for s in EFF["restart"]]
PAGES = ["Overview", "Matrix", "Tests", "Firefighter"]


def signal_ok(target):
    """target '/Server 1/Fire/Effects/AH1/Effect/Out/Cmd' -> is it a public signal of that program?"""
    rel = target[len(B) + 1:]
    parts = rel.split("/")
    if parts[0] in ("Cause", "Plant", "DTest"):
        prog, sig = parts[0], "/".join(parts[1:])
    elif parts[0] == "Effects":
        prog, sig = "Effect", "/".join(parts[3:])
    elif parts[0] == "Dampers":
        prog, sig = {"Damper": "Damper", "Sim": "DamperSim"}[parts[2]], "/".join(parts[3:])
    elif parts[0] == "Stairs":
        prog, sig = {"Stair": "Stair", "Sim": "StairSim"}[parts[2]], "/".join(parts[3:])
    else:
        return False
    return sig in IO[prog] or sig in ALARMS.get(prog, [])


class Page:
    def __init__(self, name, w, h):
        self.name, self.g, self.map = name, Graphic(w, h, background=BG), {}

    def bind(self, name, target):
        if target.startswith("link:"):
            pass
        elif not signal_ok(target):
            raise SystemExit(f"{self.name}: bind {name}: {target} is not a public signal of the programs")
        if self.map.get(name, target) != target:
            raise SystemExit(f"{self.name}: bind {name} used for two targets")
        self.map[name] = target
        return name

    # --- signal shortcuts -------------------------------------------------------------------------------------
    def c(self, sig):
        return self.bind(f"C_{sig.replace('/', '_')}", f"{B}/Cause/{sig}")

    def p(self, sig):
        return self.bind(f"P_{sig.replace('/', '_')}", f"{B}/Plant/{sig}")

    def t(self, sig):
        return self.bind(f"T_{sig.replace('/', '_')}", f"{B}/DTest/{sig}")

    def e(self, eid, sig):
        return self.bind(f"{eid}_{sig.split('/')[-1]}", f"{B}/Effects/{eid}/Effect/{sig}")

    def d(self, did, sig, prog="Damper"):
        return self.bind(f"{did}_{'M' if prog == 'Sim' else ''}{sig.split('/')[-1]}", f"{B}/Dampers/{did}/{prog}/{sig}")

    def s(self, sid, sig, prog="Stair"):
        return self.bind(f"ST{sid}_{'M' if prog == 'Sim' else ''}{sig.split('/')[-1]}", f"{B}/Stairs/{sid}/{prog}/{sig}")

    def link(self, name, path):
        return self.bind(name, f"link:{path}")

    # --- drawing ----------------------------------------------------------------------------------------------
    def text(self, x, y, s, size=12, bold=False, colour=INK, align="Left"):
        assert size >= 11
        self.g.text(x, y, s, size=size, bold=bold, colour=colour, align=align)

    def card(self, x, y, w, h, title=None, sub=None):
        self.g.rect(x, y, w, h, fill=CARD, stroke=EDGE, radius=8)
        if title:
            self.text(x + 14, y + 10, title, size=15, bold=True)
        if sub:
            self.text(x + w - 14, y + 13, sub, size=11, colour=GREY, align="Right")

    def script_text(self, x, y, name, js, size=12, bold=True, colour=INK, align="Left", default="--"):
        """Text whose script computes Content (and Stroke) from one value v (the form of tgml.value())."""
        assert size >= 11
        self.g._bind(name)
        self.g.items.append(
            f'<Text FontFamily="{FONT}" FontSize="{size}" FontWeight="{"Bold" if bold else "Normal"}" '
            f'HorizontalAlign="{align}" Left="{x}" Stroke="{colour}" Top="{y}"><Bind Name="{name}">'
            f'<Script OnSignalChange="signal"><![CDATA[function signal(evt){{var t=evt.getTarget().getParentNode();'
            f'var v=Number(evt.getValue());{js}}}]]></Script></Bind>{escape(default)}</Text>')

    def mmss(self, x, y, name, size=12, colour=INK, align="Left", blank_zero=True):
        js = ('var s=Math.max(0,Math.floor(v));var m=Math.floor(s/60),r=s%60;'
              f't.setAttribute("Content",{"v<=0?" + chr(34) * 2 + ":" if blank_zero else ""}'
              '(m+":"+(r<10?"0":"")+r));')
        self.script_text(x, y, name, js, size=size, colour=colour, align=align, default="")

    def hhmmss(self, x, y, name, size=12, colour=INK, align="Left"):
        """Time of day in seconds -> hh:mm:ss."""
        js = ('var s=Math.max(0,Math.floor(v));var h=Math.floor(s/3600),m=Math.floor(s/60)%60,r=s%60;'
              'function z(n){return (n<10?"0":"")+n;}t.setAttribute("Content",v<=0?"":z(h)+":"+z(m)+":"+z(r));')
        self.script_text(x, y, name, js, size=size, colour=colour, align=align, default="")

    def value(self, x, y, name, decimals=1, unit="", size=13, colour=VAL, align="Left", bold=True):
        assert size >= 11
        self.g.value(x, y, name, decimals=decimals, unit=unit, size=size, colour=colour, align=align, bold=bold)

    def text_by(self, x, y, name, cases, size=12, bold=True, align="Left", default=""):
        assert size >= 11
        self.g.text_by(x, y, name, cases, size=size, bold=bold, align=align, default=default)

    def command(self, x, y, w, h, name, label, colour=VAL):
        """Operator command: each click changes the value 0 <-> 1 once; the program acts on the change (Restart,
        Fault_Reset, Start_*, Stop, drill Start / Stop). The form of tgml.button(); no fill by the value, since
        the value says nothing (the command's effect shows elsewhere on the page)."""
        self.g.button(x, y, w, h, name, label, "setValue(b.getFullBindName(),v>0.5?0:1);")

    def nav(self, here):
        x = self.g.w - 16
        for p in reversed(PAGES):
            w = 12 + 8 * len(p)
            x -= w + 8
            if p == here:
                self.g.rect(x, 16, w, 28, fill="#D2E3FC", stroke=VAL, radius=4)
                self.text(x + w / 2, 22, p, size=13, bold=True, colour=VAL, align="Center")
            else:
                self.g.link(x, 16, w, 28, self.link(f"NAV_{p}", f"{B}/{p}"), p, command="ViewObject", size=13)

    def header(self, title, sub):
        self.g.rect(0, 0, self.g.w, 60, fill="#FFFFFF", stroke=EDGE)
        self.text(20, 10, title, size=20, bold=True)
        self.text(20, 36, sub, size=11, colour=GREY)
        self.nav(self.name)


def cell_scripts(L0, L1):
    """JS shared by the three elements of a matrix cell. D = disp + 10 drill + 100 code + 1000 delay + 100000 left."""
    dec = ('var d=Math.round(v);var disp=d%10,dr=Math.floor(d/10)%10,code=Math.floor(d/100)%10,'
           'dly=Math.floor(d/1000)%100,left=Math.floor(d/100000);')
    letter = f'var L=code==1?"{L0}":(code==2?"{L1}":"-");'
    return dec, letter


class MatrixPage(Page):
    """Column header: group band 76..94, id 98, state strip 116..124, command 128, source 146; rows from Y0."""
    CW, CH, X0, Y0, RH = 36, 40, 250, 168, 214

    def build(self):
        g = self.g
        self.header("Fire mode: cause and effect matrix", "live from the Effect programs: causes (fire zones) down, "
                    "effects across; a cell's letter is the matrix value held in its Effect copy")
        X0, Y0, CW, CH = self.X0, self.Y0, self.CW, self.CH
        n = len(EFFS); cols = {e["id"]: i for i, e in enumerate(EFFS)}
        self.card(8, 68, X0 + n * CW + 8, Y0 + len(ZONES) * CH - 68 + 10)
        groups = [("AHUs", ("ahu",)), ("supply dampers", ("supply_damper",)), ("extract dampers", ("extract_damper",)),
                  ("smoke", ("extract_fan",)), ("stairs", ("stair_fan",)), ("door magnets", ("door",)),
                  ("lifts, ACR", ("lift", "access"))]
        for label, typ in groups:
            ids = [i for i, e in enumerate(EFFS) if e["type"] in typ]
            x1, x2 = X0 + ids[0] * CW, X0 + (ids[-1] + 1) * CW
            g.rect(x1 + 2, 76, x2 - x1 - 4, 18, fill="#E8EAED", stroke="None", radius=3)
            self.text((x1 + x2) / 2, 78, label, size=11, bold=True, colour=INK2, align="Center")
        for lbl, yy in (("effect", 98), ("state", 114), ("command", 128), ("source", 146)):
            self.text(24, yy, lbl, size=11, colour=GREY)
        for e in EFFS:
            x = X0 + cols[e["id"]] * CW; cx = x + CW / 2
            self.text(cx, 98, e["id"], size=11, bold=True, align="Center")
            g.rect_by(x + 4, 116, CW - 8, 8, self.e(e["id"], "Out/State"), ESTATE, stroke="#9AA0A6", radius=2)
            self.text_by(cx, 128, self.e(e["id"], "Out/Cmd"), [(0, LET[e["id"]][0], INK2), (1, LET[e["id"]][1], VAL)],
                         size=12, align="Center", default="-")
            self.text_by(cx, 146, self.e(e["id"], "Out/Source"), [(1, "drill", DRILL), (3, "FF", FF_C)], size=11,
                         align="Center", default="")
        for z in ZONES:
            k = ZI[z["id"]]; y = Y0 + (k - 1) * CH
            g.rect_by(16, y + 2, self.RH, CH - 4, self.c(f"Zones/V{k}"), ZFILL, stroke=EDGE, radius=4)
            self.text(26, y + 11, z["id"], size=15, bold=True)
            self.text_by(72, y + 5, self.c(f"Zones/V{k}"), [(v, s if v else f"floor {z['floor']}, {'west' if z['side'] == 'A' else 'east'}",
                                                             c if v else GREY) for v, s, c in ZSTATE], size=11,
                         default=f"floor {z['floor']}")
            self.mmss(72, y + 21, self.c(f"Zones/T{k}"), size=11, colour=INK2)
            self.text_by(self.RH - 6, y + 12, self.c("Zones/First"), [(k, "1st", ALM)], size=13, align="Center")
            for e in EFFS:
                self.cell(X0 + cols[e["id"]] * CW, y, e, k)
        ly = Y0 + len(ZONES) * CH + 22
        self.card(8, ly, 520, 112, "Cell legend")
        items = [(0, "not active", "C"), (1, "waiting, s left", "R 4s"), (2, "commanded", "C"), (3, "confirmed", "C"),
                 (4, "failed", "C"), (5, "overruled", "O"), (13, "drill (dashed)", "C")]
        for i, (disp, label, s) in enumerate(items):
            x = 22 + (i % 4) * 126; y = ly + 46 + (i // 4) * 34
            self.static_cell(x, y, disp, s)
            self.text(x + CW + 4, y + 2, label, size=11, colour=INK2)
        x0 = 540
        self.card(x0, ly, X0 + n * CW + 8 - x0 + 8, 112, "Fire mode")
        x = x0 + 16
        g.lamp(x, ly + 44, self.c("Restart/Fire_Mode"), d=18, on=ALM)
        self.text(x + 26, ly + 45, "fire mode", size=13, bold=True)
        self.text(x, ly + 78, "first zone", size=12, colour=GREY)
        self.text_by(x + 70, ly + 76, self.c("Zones/First"), [(0, "none", MUTE)] +
                     [(ZI[z["id"]], z["id"], ALM) for z in ZONES], size=15, default="none")
        self.hhmmss(x + 116, ly + 78, self.c("Zones/First_TOD"), size=12, colour=INK2)
        xr = x + 200
        self.text(xr, ly + 45, "restart", size=12, colour=GREY)
        self.text_by(xr + 52, ly + 44, self.c("Restart/Step"), STEPS, size=13)
        self.command(xr, ly + 70, 100, 28, self.c("Restart/Restart"), "Restart")
        self.text(xr + 112, ly + 72, "confirm the staged restart", size=11, colour=GREY)
        self.text(xr + 112, ly + 86, "after the panel reset", size=11, colour=GREY)
        xa = xr + 330
        g.alarm_state(xa, ly + 44, self.c("Alarms/Restart_Failed"), d=16)
        self.text(xa + 22, ly + 45, "restart failed", size=11, colour=INK2)
        g.lamp(xa, ly + 70, self.c("Panel/Reset_Refused"), d=16, on=ALM)
        self.text(xa + 22, ly + 71, "reset refused", size=11, colour=INK2)

    def cell(self, x, y, e, k):
        """Matrix cell (row k, effect e): ONE bind, Cells/D<k> of the effect's program."""
        name = self.e(e["id"], f"Cells/D{k}")
        L = LET[e["id"]]
        dec, letter = cell_scripts(L[0], L[1])
        w, h = self.CW - 4, self.CH - 6
        fill = (f'var f=["{IDLE}","#FFFFFF","{CMD_F}","{NEUTRAL}","{ALM}","{IDLE}"][disp]||"{IDLE}";'
                f'var s=["#DADCE0","{INK2}","{INK2}","{NEUTRAL}","{ALM}","#BDC1C6"][disp]||"#DADCE0";'
                f'r.setAttribute("Fill",f);r.setAttribute("Stroke",s);r.setAttribute("StrokeWidth",disp==1||disp==2?2:1);')
        self.g._bind(name)
        it = self.g.items
        it.append(f'<Rectangle Fill="{IDLE}" Height="{h}" Left="{x + 2}" RadiusX="3" RadiusY="3" Stroke="#DADCE0" '
                  f'StrokeWidth="1" Top="{y + 3}" Width="{w}"><Bind Name="{name}"><Script OnSignalChange="signal">'
                  f'<![CDATA[function signal(evt){{var r=evt.getTarget().getParentNode();var v=Number(evt.getValue());'
                  f'{dec}{fill}}}]]></Script></Bind></Rectangle>')
        # slow blink while waiting (D >= 100000): Visibility, Discrete, 2 s (form of alarm_lamp)
        it.append(f'<Rectangle Fill="#DADCE0" Height="{h - 4}" Left="{x + 4}" Stroke="None" Top="{y + 5}" '
                  f'Visibility="Hidden" Width="{w - 4}"><Animate Animation="Stop" Attribute="Visibility" '
                  f'AutoReverse="False" CalcMode="Discrete" Duration="2" From="Visible" To="Hidden">'
                  f'<Bind Attribute="Animation" Name="{name}"><ConvertValue AttributeValue="Stop" '
                  f'SignalLessOrEqualTo="99999"/><ConvertValue AttributeValue="Start" SignalMoreOrEqualTo="100000"/>'
                  f'</Bind></Animate></Rectangle>')
        # drill: dashed outline around an active cell
        it.append(f'<Rectangle Fill="None" Height="{h + 2}" Left="{x + 1}" RadiusX="3" RadiusY="3" Stroke="None" '
                  f'StrokeDashArray="4,3" StrokeWidth="2" Top="{y + 2}" Width="{w + 2}"><Bind Name="{name}">'
                  f'<Script OnSignalChange="signal"><![CDATA[function signal(evt){{var r=evt.getTarget().getParentNode();'
                  f'var v=Number(evt.getValue());{dec}r.setAttribute("Stroke",dr==1&&disp>0?"{DRILL}":"None");}}]]>'
                  f'</Script></Bind></Rectangle>')
        ink = (f'var c=["#9AA0A6","{INK}","{INK}","#FFFFFF","#FFFFFF","#9AA0A6"][disp]||"#9AA0A6";'
               f'var s=L+(dly>0?"+"+dly:"");if(disp==1&&left>0)s=L+" "+left+"s";'
               f't.setAttribute("Content",s);t.setAttribute("Stroke",c);')
        self.script_text(x + self.CW / 2, y + 12, name, dec + letter + ink, size=12, align="Center",
                         default=self.static_letter(e, k))

    @staticmethod
    def static_letter(e, k):
        rows = list(csv.reader(open(os.path.join(HERE, "matrix.csv"))))
        head = rows[0]
        return rows[k][head.index(e["id"])]

    def static_cell(self, x, y, disp, s):
        w, h = self.CW - 4, self.CH - 6
        d = disp % 10
        f = [IDLE, "#FFFFFF", CMD_F, NEUTRAL, ALM, IDLE][d]
        st = ["#DADCE0", INK2, INK2, NEUTRAL, ALM, "#BDC1C6"][d]
        self.g.rect(x + 2, y - 4, w, h, fill=f, stroke=st, sw=2 if d in (1, 2) else 1, radius=3)
        if disp >= 10:
            self.g.items.append(f'<Rectangle Fill="None" Height="{h + 2}" Left="{x + 1}" RadiusX="3" RadiusY="3" '
                                f'Stroke="{DRILL}" StrokeDashArray="4,3" StrokeWidth="2" Top="{y - 5}" Width="{w + 2}"/>')
        ink = ["#9AA0A6", INK, INK, "#FFFFFF", "#FFFFFF", "#9AA0A6"][d]
        self.text(x + self.CW / 2, y + 5, s, size=12, bold=True, colour=ink, align="Center")


class Overview(Page):
    """Building section: x 30..900 (stair A, zone A, lift shafts, zone B, stair B), floors 4 (top) .. 1."""
    FX0, FX1, FY0, FH = 40, 900, 150, 116               # building left / right, top of floor 4, floor height
    SA, SB = (40, 110), (830, 900)                       # stairs
    ZA, ZB = (110, 440), (500, 830)                      # zone A, zone B (x)
    LIFT = (440, 500)

    def fy(self, f):                                     # top of floor f
        return self.FY0 + (4 - f) * self.FH

    def build(self):
        g = self.g
        self.header("Fire mode: building section", "4 floors x 2 fire zones; air marks run only where air flows; "
                    "click a damper's name for its pop-up")
        self.card(8, 68, 916, 652)
        FX0, FX1, FY0, FH = self.FX0, self.FX1, self.FY0, self.FH
        gy = self.fy(1) + FH                              # ground line
        # roof plant room
        g.rect(self.ZA[0], 84, self.ZB[1] - self.ZA[0], FY0 - 92, fill="#F8F9FA", stroke=EDGE, radius=4)
        self.text(470, 88, "roof", size=11, colour=GREY, align="Center")
        # floors and zones
        for z in ZONES:
            k = ZI[z["id"]]; f = z["floor"]; y = self.fy(f)
            x1, x2 = self.ZA if z["side"] == "A" else self.ZB
            g.rect_by(x1, y, x2 - x1, FH, self.c(f"Zones/V{k}"), ZFILL, stroke=INK2, radius=0)
            tx = x1 + 150 if z["side"] == "A" else x1 + 14
            self.text(tx, y + 10, z["id"], size=15, bold=True)
            self.text_by(tx + 44, y + 13, self.c(f"Zones/V{k}"), [(v, s, c) for v, s, c in ZSTATE], size=11,
                         default="normal")
            self.text_by(tx, y + 32, self.c("Zones/First"), [(k, "first zone in alarm", ALM)], size=11)
        for f in range(1, 5):
            y = self.fy(f)
            self.text(FX1 + 6, y + FH / 2 - 7, f"F{f}", size=12, bold=True, colour=GREY)
        g.line(FX0 - 10, gy, FX1 + 10, gy, INK, 3)
        # stairs with their fans and doors
        for side, (x1, x2), fan in (("A", self.SA, "PFA"), ("B", self.SB, "PFB")):
            g.rect(x1, FY0, x2 - x1, gy - FY0, fill="#ECEFF3", stroke=INK2)
            for i in range(14):
                yy = FY0 + 8 + i * (gy - FY0 - 16) / 13
                g.line(x1 + 8, yy, x2 - 8, yy, "#C4C9D0", 1)
            self.text((x1 + x2) / 2, gy + 6, f"stair {side}", size=11, colour=INK2, align="Center")
            cx = (x1 + x2) / 2
            g.pump(cx - 18, 96, self.p(f"{fan}/Fb"), d=36, direction="down")
            self.text(cx, 134, fan, size=11, bold=True, align="Center")
            g.flow(cx - 2, FY0 + 4, 60, self.p(f"{fan}/Fb"), vertical=True, colour=AIR, seconds=1.0, thick=4)
            st = next((x for x in STAIRS if x["fan"] == fan), None)
            if st:                                        # stretch: stair pressure and fan speed
                g.rect(x1 + 4, FY0 + 74, x2 - x1 - 8, 50, fill="#FFFFFF", stroke=GREY, radius=4)
                self.value(cx, FY0 + 78, self.s(st["id"], "Inputs/DP"), decimals=0, unit="Pa", size=13, align="Center")
                self.value(cx, FY0 + 98, self.s(st["id"], "Ctrl/Speed"), decimals=0, unit="%", size=11, colour=INK2,
                           align="Center", bold=False)
        for f in range(1, 5):                             # door magnets: the lobby doors at the lift core, per floor
            y = self.fy(f) + FH - 36
            x = self.LIFT[0]
            g.rect_by(x - 5, y, 8, 32, self.p(f"D{f}/Open"), {0: INK2, 1: "#FFFFFF"}, stroke=INK2, radius=1)
            self.text_by(x - 10, y + 10, self.p(f"D{f}/Open"), [(0, f"door D{f} closed", INK2),
                                                                (1, f"door D{f} held open", GREY)],
                         size=11, align="Right", default=f"door D{f}")
        # lift shafts with the car (bottom = recalled to the ground floor)
        lx1, lx2 = self.LIFT
        for j, lift in enumerate(("L1", "L2")):
            x = lx1 + 4 + j * 28
            g.rect(x, FY0, 24, gy - FY0, fill="#E8EAED", stroke=INK2)
            self.text(x + 12, gy + 6, lift, size=11, bold=True, align="Center")
            top_up, top_down = self.fy(3) + 40, gy - 40
            name = self.p(f"{lift}/Fb")
            g._bind(name)
            g.items.append(f'<Rectangle Fill="#9AA0A6" Height="34" Left="{x + 3}" Stroke="{INK2}" StrokeWidth="1" '
                           f'Top="{top_up}" Width="18"><Bind Name="{name}"><Script OnSignalChange="signal"><![CDATA['
                           f'function signal(evt){{var r=evt.getTarget().getParentNode();var v=Number(evt.getValue());'
                           f'r.setAttribute("Top",v>=0.5?{top_down}:{top_up});r.setAttribute("Fill",v>=0.5?"{NEUTRAL}":'
                           f'"#BDC1C6");}}]]></Script></Bind></Rectangle>')
        self.text(470, gy + 22, "car low and dark = recalled", size=11, colour=GREY, align="Center")
        # risers: supply (from the AHU) and extract (to the smoke fan / AHU return), a damper per floor
        for side in ("A", "B"):
            ahu = "AH1" if side == "A" else "AH2"; ef = "EFA" if side == "A" else "EFB"
            xs, xe = (168, 222) if side == "A" else (790, 736)
            # roof units
            g.pump(xs - 20, 92, self.p(f"{ahu}/Fb"), d=40, direction="down")
            self.text(xs, 134, "AHU01" if side == "A" else "AHU02", size=11, bold=True, align="Center")
            g.pump(xe - 20, 92, self.p(f"{ef}/Fb"), d=40, direction="up")
            self.text(xe, 134, ef, size=11, bold=True, align="Center")
            for x, kind in ((xs, "supply"), (xe, "extract")):
                g.rect(x - 7, FY0, 14, gy - FY0 - 10, fill=DUCT, stroke=GREY)
            # air: supply down while the AHU runs; extract up as the AHU return, and as smoke extract while the fan runs
            g.flow(xs - 2, FY0, gy - FY0 - 12, self.p(f"{ahu}/Fb"), vertical=True, colour=AIR, seconds=1.0, thick=4)
            g.flow(xe - 5, FY0, -(gy - FY0 - 12), self.p(f"{ahu}/Fb"), vertical=True, colour=AIR, seconds=1.0, thick=3)
            g.flow(xe + 2, FY0, -(gy - FY0 - 12), self.p(f"{ef}/Fb"), vertical=True, colour=SMOKE, seconds=0.7, thick=3)
            for f in range(1, 5):
                y = self.fy(f) + 56
                for x, did in ((xs, f"S{f}{side}"), (xe, f"X{f}{side}")):
                    self.bowtie(x, y, did)
                    lx = x + 12 if (side == "A") == (did[0] == "X") else x - 48
                    self.g.link(lx, y + 14, 36, 18, self.link(f"POP_{did}", f"{B}/Dampers/{did}/Popup"), did,
                                command="OpenInNewWindow", size=11)
        # legend under the section
        ly = gy + 40
        lx = 24
        for v, s, c in ZSTATE:
            g.rect(lx, ly, 16, 14, fill=ZFILL[v], stroke=INK2)
            self.text(lx + 22, ly + 1, s, size=11, colour=INK2)
            lx += 34 + 7 * len(s)
        lx += 10
        for st, label in ((2, "open"), (1, "moving"), (0, "closed"), (4, "fault")):
            self.bowtie_static(lx + 10, ly + 7, DFILL[st])
            self.text(lx + 24, ly + 1, label, size=11, colour=INK2)
            lx += 34 + 7 * len(label)
        self.card_right()

    def bowtie(self, cx, cy, did):
        r = 9
        name = self.d(did, "State/State")
        self.g.items.append(
            f'<Polygon Fill="{DFILL[2]}" Points="{cx - r},{cy - r} {cx + r},{cy + r} {cx + r},{cy - r} {cx - r},{cy + r}" '
            f'Stroke="{INK}" StrokeWidth="1.5">{self.g.fill_by(name, DFILL)}</Polygon>')

    def bowtie_static(self, cx, cy, fill):
        r = 7
        self.g.polygon([(cx - r, cy - r), (cx + r, cy + r), (cx + r, cy - r), (cx - r, cy + r)], fill=fill, stroke=INK)

    def card_right(self):
        g = self.g
        x0, y0, w = 936, 68, 336
        self.card(x0, y0, w, 652, "Fire mode")
        x = x0 + 16; y = y0 + 44
        g.lamp(x, y, self.c("Restart/Fire_Mode"), d=20, on=ALM)
        self.text_by(x + 30, y + 1, self.c("Restart/Fire_Mode"), [(0, "normal operation", OK_C), (1, "FIRE MODE", ALM)],
                     size=16, default="normal operation")
        y += 34
        self.text(x, y, "first zone", size=12, colour=GREY)
        self.text_by(x + 90, y - 2, self.c("Zones/First"), [(0, "none", MUTE)] + [(ZI[z["id"]], z["id"], ALM) for z in ZONES],
                     size=16, default="none")
        self.hhmmss(x + 150, y, self.c("Zones/First_TOD"), size=12, colour=INK2)
        self.text(x + 216, y, "(time of day)", size=11, colour=GREY)
        y += 30
        self.text(x, y, "zones", size=12, colour=GREY)
        for i, z in enumerate(ZONES):
            k = ZI[z["id"]]; xx = x + 90 + (i % 4) * 54; yy = y - 4 + (i // 4) * 26
            g.rect_by(xx, yy, 48, 22, self.c(f"Zones/V{k}"), ZFILL, stroke=INK2, radius=4)
            self.text(xx + 24, yy + 4, z["id"], size=12, bold=True, align="Center")
        y += 64
        self.text(x, y, "failed effects (red)", size=12, colour=GREY)
        y += 20
        for i, e in enumerate(EFFS):
            xx = x + (i % 8) * 38; yy = y + (i // 8) * 20
            self.text_by(xx, yy, self.e(e["id"], "Out/Failed"), [(0, e["id"], "#9AA0A6"), (1, e["id"], ALM)], size=11,
                         default=e["id"])
        y += 4 * 20 + 14
        self.text(x, y, "fire panel", size=12, colour=GREY)
        for i, (sig, label, on) in enumerate((("Panel/Common_Fault", "common fault", ALM), ("Panel/Silenced", "silenced",
                                              INK2), ("Panel/HB_Lost", "bus lost", ALM), ("Zones/Any_LF", "line fault",
                                              "#E0A800"))):
            xx = x + 90 + (i % 2) * 110; yy = y + (i // 2) * 24
            g.lamp(xx, yy, self.c(sig), d=14, on=on)
            self.text(xx + 20, yy, label, size=11, colour=INK2)
        y += 58
        self.text(x, y, "test, drill", size=12, colour=GREY)
        g.lamp(x + 90, y, self.t("Seq/Test_Run"), d=14, on=VAL)
        self.text(x + 110, y, "damper test", size=11, colour=INK2)
        self.text_by(x + 200, y, self.c("Drill/Drill_St"), [(0, "no drill", MUTE), (1, "DRILL simulated", DRILL),
                                                             (2, "DRILL live", DRILL)], size=12, default="no drill")
        y += 22
        self.text(x + 90, y, "under test", size=11, colour=GREY)
        self.text_by(x + 160, y, self.t("Seq/Test_Idx"), [(0, "-", MUTE)] + [(d["index"], d["id"], VAL) for d in DAMPERS],
                     size=12, default="-")
        g.lamp(x + 200, y, self.c("FF/FF_Active"), d=14, on=FF_C)
        self.text(x + 220, y, "firefighter", size=11, colour=INK2)
        y += 34
        self.text(x, y, "restart", size=12, colour=GREY)
        self.text_by(x + 90, y, self.c("Restart/Step"), STEPS, size=12)
        self.command(x + 90, y + 24, 100, 28, self.c("Restart/Restart"), "Restart")
        g.alarm_state(x + 204, y + 30, self.c("Alarms/Restart_Failed"), d=16)
        self.text(x + 226, y + 31, "failed", size=11, colour=INK2)
        y += 70
        self.text(x, y, "duct pressure", size=12, colour=GREY)
        self.value(x + 110, y - 1, self.p("AH1/P_Duct"), decimals=0, unit="Pa", size=13)
        self.text(x + 110, y + 18, "AHU01", size=11, colour=GREY)
        self.value(x + 200, y - 1, self.p("AH2/P_Duct"), decimals=0, unit="Pa", size=13)
        self.text(x + 200, y + 18, "AHU02", size=11, colour=GREY)


class Popup(Page):
    """ONE pop-up for every damper. Bind names are the same in every copy (prefix "D_"), bound per damper folder."""

    def __init__(self):
        super().__init__("Popup", 560, 600)

    def b(self, sig, prog="Damper"):
        return self.bind(f"{'M' if prog == 'Sim' else 'D'}_{sig.replace('/', '_')}", f"{{DAMPER}}/{prog}/{sig}")

    def bind(self, name, target):                              # targets hold {DAMPER}; checked with S1A
        if not target.startswith("link:") and not signal_ok(target.replace("{DAMPER}", f"{B}/Dampers/S1A")):
            raise SystemExit(f"Popup: bind {name}: {target} is not a public signal")
        if self.map.get(name, target) != target:
            raise SystemExit(f"Popup: bind {name} used for two targets")
        self.map[name] = target
        return name

    def build(self):
        g = self.g
        g.rect(0, 0, 560, 56, fill="#FFFFFF", stroke=EDGE)
        self.text(16, 8, "Smoke damper", size=18, bold=True)
        self.text_by(150, 8, self.b("Set/Index"), [(d["index"], d["id"], INK) for d in DAMPERS], size=18, default="")
        self.text_by(16, 34, self.b("Set/Index"), [(d["index"], f"{d['kind']} damper, zone {d['zone']}, riser "
                                                  f"{d['riser']}, test order no. {d['index']}", GREY) for d in DAMPERS],
                     size=11, bold=False)
        # state card
        self.card(8, 64, 270, 170, "State")
        self.text_by(24, 96, self.b("State/State"), DSTATE, size=20, default="--")
        self.text(24, 128, "command source", size=11, colour=GREY)
        self.text_by(24, 142, self.b("Arb/Source"), SOURCE, size=14)
        self.text(24, 168, "closed by", size=11, colour=GREY)
        self.text_by(24, 182, self.b("State/Closed_By"), [(0, "-", MUTE), (1, "command", INK2),
                                                          (2, "POWER LOSS (spring)", ALM)], size=13, default="-")
        g.lamp(180, 128, self.b("Arb/Cmd_Out"), d=14, on=VAL)
        self.text(200, 128, "open cmd", size=11, colour=INK2)
        # limit switches
        self.card(286, 64, 266, 170, "Limit switches, power")
        for i, (sig, label, on) in enumerate((("Inputs/Open_LS", "open limit", OK_C), ("Inputs/Closed_LS", "closed limit",
                                                                                       INK2),
                                              ("Inputs/Power_OK", "actuator power", OK_C))):
            y = 100 + i * 28
            g.lamp(302, y, self.b(sig), d=18, on=on)
            self.text(328, y + 1, label, size=13, colour=INK)
        self.text(302, 188, "model position", size=11, colour=GREY)
        g.bar(400, 190, self.b("Model/Pos", "Sim"), w=110, h=10, full=100, colour=VAL)
        self.value(400, 204, self.b("Model/Pos", "Sim"), decimals=0, unit="%", size=11, colour=INK2, bold=False)
        # travel
        self.card(8, 242, 544, 132, "Travel supervision")
        self.text(24, 276, "since the command changed", size=11, colour=GREY)
        g.bar(24, 294, self.b("Travel/Cmd_T"), w=300, h=12, full=60, colour=VAL)
        self.text(24, 310, "0", size=11, colour=GREY); self.text(324, 310, "60 s", size=11, colour=GREY, align="Right")
        self.value(340, 290, self.b("Travel/Cmd_T"), decimals=1, unit="s", size=15)
        self.text(420, 276, "limit", size=11, colour=GREY)
        self.value(420, 290, self.b("Travel/Limit"), decimals=1, unit="s", size=15, colour=INK)
        self.text(24, 336, "last open", size=11, colour=GREY)
        self.value(90, 334, self.b("Travel/Last_Open_T"), decimals=1, unit="s", size=13)
        self.text(160, 336, "commissioning", size=11, colour=GREY)
        self.value(250, 334, self.b("Set/T_Open_C"), decimals=1, unit="s", size=13, colour=INK)
        self.text(24, 356, "last close", size=11, colour=GREY)
        self.value(90, 354, self.b("Travel/Last_Close_T"), decimals=1, unit="s", size=13)
        self.text(160, 356, "commissioning", size=11, colour=GREY)
        self.value(250, 354, self.b("Set/T_Close_C"), decimals=1, unit="s", size=13, colour=INK)
        self.text(330, 336, "limit = min(1.5 x commissioning, 60 s)", size=11, colour=GREY)
        # last test
        self.card(8, 382, 270, 132, "Last damper test")
        self.text_by(24, 414, self.b("Test/Verdict"), VERDICT, size=18, default="no test yet")
        self.text(24, 446, "close", size=11, colour=GREY)
        self.value(70, 444, self.b("Test/Test_Close_T"), decimals=1, unit="s", size=13)
        self.text(140, 446, "open", size=11, colour=GREY)
        self.value(180, 444, self.b("Test/Test_Open_T"), decimals=1, unit="s", size=13)
        self.text(24, 474, "now", size=11, colour=GREY)
        self.text_by(70, 472, self.b("Test/Phase"), PHASE, size=13, default="idle")
        self.text(24, 492, "PASS: both <= 1.3 x commissioning and <= 60 s", size=11, colour=GREY)
        # alarms
        self.card(286, 382, 266, 132, "Alarms")
        for i, (a, label) in enumerate((("Travel", "travel fault"), ("Mismatch", "position mismatch"),
                                        ("LS_Fault", "limit switch fault"), ("Power", "power lost"),
                                        ("Test_Fail", "test failed (maint.)"))):
            y = 414 + i * 19
            g.alarm_state(302, y, self.b(f"Alarms/{a}"), d=14)
            self.text(324, y, label, size=11, colour=INK)
        # buttons
        self.card(8, 522, 544, 70)
        self.command(24, 542, 150, 32, self.b("Set/Fault_Reset"), "Acknowledge")
        self.text(184, 538, "clears a latched travel fault", size=11, colour=GREY)
        self.text(184, 554, "and starts the timing anew", size=11, colour=GREY)
        self.test_button(360, 542)

    def test_button(self, x, y):
        """'Test this damper' with a confirm box. New form (not yet seen in WorkStation): the outer component holds a
        hidden text 'idx' (this damper's Set/Index, kept by its own bind script), a hidden text 'one' bound to
        DTest/Set/One, the button and a hidden group 'ask'; 'Yes' writes One = idx and flips Start_One (one
        command), then hides the box. Fallback: write DTest Set/One and Start_One in WorkStation (Tests page)."""
        idx = self.b("Set/Index")
        one = self.bind("T_One", f"{B}/DTest/Set/One")
        start = self.bind("T_Start_One", f"{B}/DTest/Set/Start_One")
        for n in (idx, one, start):
            self.g._bind(n)
        w, h = 176, 32
        box = (f'<Group Name="ask" Visibility="Hidden"><Rectangle Fill="#FFFDE7" Height="86" Left="-30" RadiusX="6" '
               f'RadiusY="6" Stroke="{INK2}" StrokeWidth="1" Top="-92" Width="{w + 30}"/>'
               f'<Text FontFamily="{FONT}" FontSize="12" FontWeight="Bold" Left="-20" Stroke="{INK}" Top="-84">'
               f'Test this damper now?</Text>'
               f'<Text FontFamily="{FONT}" FontSize="11" Left="-20" Stroke="{GREY}" Top="-66">close, hold 10 s, open</Text>'
               f'<Component Clip="False" ContentHeight="26" ContentWidth="70" Height="26" Left="-20" Top="-44" Val="0" '
               f'Width="70"><Bind Name="{start}"/><Rectangle Fill="{VAL}" Height="26" Left="0" RadiusX="4" RadiusY="4" '
               f'Stroke="{VAL}" StrokeWidth="1" Top="0" Width="70"/><Text FontFamily="{FONT}" FontSize="13" '
               f'FontWeight="Bold" HorizontalAlign="Center" Left="35" Stroke="#FFFFFF" Top="5">Yes</Text>'
               f'<Script OnMouseClick="clk" OnSignalChange="sig"><![CDATA[function sig(evt){{'
               f'evt.getCurrentTarget().setAttribute("Val",String(evt.getValue()));}}'
               f'function clk(evt){{evt.preventDefault();var c=evt.getCurrentTarget();var top=c.getParentNode().getParentNode();'
               f'var i=parseInt(top.getChild("idx").getAttribute("Content"));if(!(i>0))return;'
               f'var ob=top.getChild("one").getElementsByTagName("Bind").item(0);setValue(ob.getFullBindName(),i);'
               f'var b=c.getElementsByTagName("Bind").item(0);var v=parseFloat(c.getAttribute("Val"));'
               f'setValue(b.getFullBindName(),v>0.5?0:1);top.getChild("ask").setAttribute("Visibility","Hidden");}}]]>'
               f'</Script></Component>'
               f'<Component Clip="False" ContentHeight="26" ContentWidth="70" Height="26" Left="66" Top="-44" Width="70">'
               f'<Rectangle Fill="#FFFFFF" Height="26" Left="0" RadiusX="4" RadiusY="4" Stroke="{GREY}" StrokeWidth="1" '
               f'Top="0" Width="70"/><Text FontFamily="{FONT}" FontSize="13" FontWeight="Bold" HorizontalAlign="Center" '
               f'Left="35" Stroke="{INK}" Top="5">No</Text><Script OnMouseClick="clk"><![CDATA[function clk(evt){{'
               f'evt.preventDefault();evt.getCurrentTarget().getParentNode().setAttribute("Visibility","Hidden");}}]]>'
               f'</Script></Component></Group>')
        self.g.top.append(
            f'<Component Clip="False" ContentHeight="{h}" ContentWidth="{w}" Height="{h}" Left="{x}" Top="{y}" Width="{w}">'
            f'<Text FontFamily="{FONT}" FontSize="11" Left="0" Name="idx" Stroke="{INK}" Top="0" Visibility="Hidden">'
            f'<Bind Name="{idx}"><Script OnSignalChange="signal"><![CDATA[function signal(evt){{'
            f'evt.getTarget().getParentNode().setAttribute("Content",String(Math.round(Number(evt.getValue()))));}}]]>'
            f'</Script></Bind>0</Text>'
            f'<Text FontFamily="{FONT}" FontSize="11" Left="0" Name="one" Stroke="{INK}" Top="0" Visibility="Hidden">'
            f'<Bind Name="{one}"/>0</Text>'
            f'<Component Clip="False" ContentHeight="{h}" ContentWidth="{w}" Height="{h}" Left="0" Top="0" Width="{w}">'
            f'<Rectangle Fill="#FFFFFF" Height="{h}" Left="0" RadiusX="4" RadiusY="4" Stroke="{GREY}" StrokeWidth="1" '
            f'Top="0" Width="{w}"/><Text FontFamily="{FONT}" FontSize="14" FontWeight="Bold" HorizontalAlign="Center" '
            f'Left="{w / 2}" Stroke="{INK}" Top="{h / 2 - 9}">Test this damper</Text>'
            f'<Script OnMouseClick="clk"><![CDATA[function clk(evt){{evt.preventDefault();'
            f'evt.getCurrentTarget().getParentNode().getChild("ask").setAttribute("Visibility","Visible");}}]]></Script>'
            f'</Component>{box}</Component>')


class Tests(Page):
    def build(self):
        g = self.g
        self.header("Damper test", "periodic and operator tests, one damper at a time; the report lines also go to "
                    "the event log (Fire/Log)")
        cols = [("damper", 24), ("zone", 84), ("kind", 134), ("now", 204), ("close s", 300), ("open s", 370),
                ("comm. close / open", 440), ("limit", 590), ("verdict", 650), ("state", 760)]
        self.card(8, 68, 870, 64 + 16 * 26 + 8, "Report (last test of each damper)")
        for label, x in cols:
            self.text(x, 104, label, size=11, bold=True, colour=GREY)
        for i, d in enumerate(DAMPERS):
            y = 124 + i * 26
            if i % 2 == 0:
                g.rect(16, y - 4, 854, 26, fill="#F8F9FA", stroke="None")
            did = d["id"]
            self.g.link(22, y - 2, 46, 21, self.link(f"POP_{did}", f"{B}/Dampers/{did}/Popup"), did,
                        command="OpenInNewWindow", size=12)
            self.text(84, y, d["zone"], size=12)
            self.text(134, y, d["kind"], size=12, colour=INK2)
            self.text_by(204, y, self.d(did, "Test/Phase"), PHASE, size=12, default="idle")
            self.value(300, y, self.d(did, "Test/Test_Close_T"), decimals=1, size=12)
            self.value(370, y, self.d(did, "Test/Test_Open_T"), decimals=1, size=12)
            c = d["commissioning"]
            self.text(440, y, f"{c['t_close']:.0f} / {c['t_open']:.0f}", size=12, colour=INK2)
            T = SITE["test"]
            lim = (min(T["factor"] * c["t_close"], T["max_s"]), min(T["factor"] * c["t_open"], T["max_s"]))
            self.text(590, y, f"{lim[0]:.1f} / {lim[1]:.1f}", size=11, colour=GREY)
            self.text_by(650, y, self.d(did, "Test/Verdict"), VERDICT, size=12, default="no test yet")
            self.text_by(760, y, self.d(did, "State/State"), DSTATE, size=11, default="--")
        # controls
        x0 = 890
        self.card(x0, 68, 382, 270, "Schedule")
        x = x0 + 16
        self.text(x, 104, "period", size=12, colour=GREY)
        for j, (v, s) in enumerate(((0, "off"), (1, "weekly"), (2, "monthly"))):
            g.set_button(x + 60 + j * 92, 98, 86, 28, self.t("Set/Period"), v, s)
        self.text(x, 146, "day", size=12, colour=GREY)
        days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        self.text_by(x + 60, 144, self.t("Set/WDay"), [(i + 1, d, INK) for i, d in enumerate(days)], size=15, default="?")
        g.step_button(x + 110, 140, self.t("Set/WDay"), -1, "-", lo=1, hi=7)
        g.step_button(x + 140, 140, self.t("Set/WDay"), 1, "+", lo=1, hi=7)
        self.text(x + 186, 146, "hour", size=12, colour=GREY)
        self.value(x + 226, 144, self.t("Set/Hour"), decimals=0, size=15, colour=INK)
        self.text(x + 252, 146, ":00", size=15, colour=INK)
        g.step_button(x + 284, 140, self.t("Set/Hour"), -1, "-", lo=0, hi=23)
        g.step_button(x + 314, 140, self.t("Set/Hour"), 1, "+", lo=0, hi=23)
        self.text(x, 178, "monthly: the first such day of the month (date <= 7)", size=11, colour=GREY)
        self.text(x, 192, "day 7 = Sunday (EBO's WDAY numbering: to confirm)", size=11, colour=GREY)
        self.text(x, 220, "skipped (something active)", size=12, colour=GREY)
        self.value(x + 180, 218, self.t("Seq/Skipped_N"), decimals=0, size=15, colour=INK)
        g.lamp(x + 230, 220, self.t("Seq/Skipped"), d=14, on=INK2)
        self.text(x + 250, 220, "just now", size=11, colour=INK2)
        self.text(x, 250, "AHUs at night speed while a test runs; abort above", size=11, colour=GREY)
        self.value(x + 262, 248, self.t("Set/P_Max"), decimals=0, unit="Pa", size=12, colour=INK)
        self.text(x, 268, "duct pressure now (higher AHU)", size=11, colour=GREY)
        self.value(x + 262, 266, self.t("Seq/P_Max_Now"), decimals=0, unit="Pa", size=12)
        self.text(x, 296, "pause between dampers", size=11, colour=GREY)
        self.value(x + 262, 294, self.t("Set/Pause_T"), decimals=0, unit="s", size=12, colour=INK)
        self.card(x0, 346, 382, 228, "Test now")
        y = 384
        g.lamp(x, y, self.t("Seq/Test_Run"), d=16, on=VAL)
        self.text(x + 24, y, "running, damper", size=12, colour=INK2)
        self.text_by(x + 130, y - 1, self.t("Seq/Test_Idx"), [(0, "-", MUTE)] + [(d["index"], d["id"], VAL) for d in DAMPERS],
                     size=14, default="-")
        g.lamp(x + 200, y, self.t("Seq/Pausing"), d=14, on=INK2)
        self.text(x + 220, y, "pause", size=11, colour=INK2)
        y += 34
        self.command(x, y, 150, 30, self.t("Set/Start_All"), "Full test now")
        self.command(x + 166, y, 120, 30, self.t("Set/Stop"), "Stop")
        y += 46
        self.text(x, y + 6, "zone", size=12, colour=GREY)
        self.text_by(x + 44, y + 4, self.t("Set/Zone"), [(0, "-", MUTE)] + [(ZI[z["id"]], z["id"], INK) for z in ZONES],
                     size=15, default="-")
        g.step_button(x + 90, y, self.t("Set/Zone"), -1, "-", lo=1, hi=len(ZONES))
        g.step_button(x + 120, y, self.t("Set/Zone"), 1, "+", lo=1, hi=len(ZONES))
        self.command(x + 166, y - 2, 150, 30, self.t("Set/Start_Zone"), "Test this zone")
        y += 40
        self.text(x, y, "one damper (or the pop-up's button)", size=11, colour=GREY)
        self.text(x, y + 26, "damper", size=11, colour=GREY)
        self.text_by(x + 54, y + 23, self.t("Set/One"), [(0, "-", MUTE)] + [(d["index"], d["id"], INK) for d in DAMPERS],
                     size=14, default="-")
        g.step_button(x + 100, y + 20, self.t("Set/One"), -1, "-", lo=1, hi=len(DAMPERS))
        g.step_button(x + 130, y + 20, self.t("Set/One"), 1, "+", lo=1, hi=len(DAMPERS))
        self.command(x + 196, y + 18, 120, 28, self.t("Set/Start_One"), "Test one")
        yy = 68 + 64 + 16 * 26 + 18
        self.text(24, yy, "PASS: close and open time both <= 1.3 x commissioning and <= 60 s. ABORTED: duct pressure "
                  "above the limit or a real alarm", size=11, colour=GREY)
        self.text(24, yy + 15, "(reopened, not a fail). The time of each verdict: event log Fire/Log, "
                  "Dampers_<id>_Damper_Test_Verdict.", size=11, colour=GREY)


class Firefighter(Page):
    def build(self):
        g = self.g
        self.header("Firefighter panel, drill, fire panel simulator", "the firefighter's controls have the highest "
                    "priority; Auto (enable off) gives the matrix back")
        # banner
        g.rect_by(8, 68, 1264, 40, self.c("FF/FF_Active"), {0: "#FFFFFF", 1: FF_C}, stroke=EDGE, radius=6)
        self.text_by(640, 78, self.c("FF/FF_Active"), [(0, "no firefighter override", MUTE),
                                                      (1, "FIREFIGHTER OVERRIDE ACTIVE", "#FFFFFF")], size=16,
                     align="Center", default="no firefighter override")
        # firefighter card
        self.card(8, 116, 470, 520, "Firefighter controls")
        x = 24
        self.text(x, 154, "control", size=12, colour=GREY)
        g.set_button(x + 70, 148, 110, 30, self.c("FF/Enable"), 0, "Auto", colour=OK_C)
        g.set_button(x + 190, 148, 150, 30, self.c("FF/Enable"), 1, "Firefighter", colour=FF_C)
        self.text(x, 196, "zone", size=11, bold=True, colour=GREY)
        self.text(x + 120, 196, "AHU off", size=11, bold=True, colour=GREY)
        self.text(x + 250, 196, "extract on", size=11, bold=True, colour=GREY)
        for z in ZONES:
            k = ZI[z["id"]]; y = 214 + (k - 1) * 48
            g.rect_by(x - 6, y - 4, 102, 38, self.c(f"Zones/V{k}"), ZFILL, stroke=EDGE, radius=4)
            self.text(x + 4, y + 8, z["id"], size=15, bold=True)
            g.toggle(x + 120, y, 110, 30, self.c(f"FF/AHU_Off_{k}"), "AHU off", FF_C)
            g.toggle(x + 250, y, 110, 30, self.c(f"FF/Extract_On_{k}"), "Extract on", FF_C)
        self.text(x, 612, "a button acts only while the control is on Firefighter; the safe action wins a conflict",
                  size=11, colour=GREY)
        # drill
        self.card(486, 116, 380, 520, "Fire drill")
        x = 502
        self.text(x, 154, "zone", size=12, colour=GREY)
        self.text_by(x + 60, 152, self.c("Drill/Zone"), [(0, "-", MUTE)] + [(ZI[z["id"]], z["id"], INK) for z in ZONES],
                     size=16, default="-")
        g.step_button(x + 110, 148, self.c("Drill/Zone"), -1, "-", lo=1, hi=len(ZONES))
        g.step_button(x + 140, 148, self.c("Drill/Zone"), 1, "+", lo=1, hi=len(ZONES))
        self.text(x, 198, "mode", size=12, colour=GREY)
        g.set_button(x + 60, 192, 130, 30, self.c("Drill/Mode"), 1, "Simulated", colour=DRILL)
        g.set_button(x + 200, 192, 130, 30, self.c("Drill/Mode"), 2, "Live", colour=DRILL)
        self.text(x, 236, "simulated: the matrix shows the row (dashed), no output moves", size=11, colour=GREY)
        self.text(x, 252, "live: only effects marked drill_live act, then the restart", size=11, colour=GREY)
        self.command(x, 280, 150, 32, self.c("Drill/Start"), "Start drill")
        self.command(x + 166, 280, 150, 32, self.c("Drill/Stop"), "Stop drill")
        self.text(x, 336, "state", size=12, colour=GREY)
        self.text_by(x + 60, 334, self.c("Drill/Drill_St"), [(0, "no drill", MUTE), (1, "DRILL simulated", DRILL),
                                                             (2, "DRILL live", DRILL)], size=15, default="no drill")
        self.text(x, 366, "running for", size=12, colour=GREY)
        self.mmss(x + 90, 366, self.c("Drill/Drill_S"), size=13, colour=INK)
        self.text(x + 150, 366, "of max", size=12, colour=GREY)
        self.mmss(x + 200, 366, self.c("Drill/Max_T"), size=13, colour=INK, blank_zero=False)
        self.text(x, 404, "a real alarm cancels the drill at once", size=11, colour=GREY)
        # panel simulator (bench)
        self.card(874, 116, 398, 520, "Fire panel simulator (bench)")
        x = 890
        self.text(x, 148, "test inputs of the plant model, not a real panel", size=11, colour="#8A5A00")
        for j, s in enumerate(("normal", "alarm", "open", "short")):
            self.text(x + 66 + j * 78 + 36, 172, s, size=11, bold=True, colour=GREY, align="Center")
        for z in ZONES:
            k = ZI[z["id"]]; y = 190 + (k - 1) * 36
            self.text(x, y + 6, z["id"], size=13, bold=True)
            for j in range(4):
                g.set_button(x + 66 + j * 78, y, 72, 28, self.p(f"Panel/Line_{k}"), j, ["N", "A", "OC", "SC"][j],
                             colour=[OK_C, ALM, "#B06000", "#B06000"][j])
        y = 190 + len(ZONES) * 36 + 10
        g.toggle(x, y, 120, 30, self.p("Panel/Common_Fault"), "Common fault", "#B06000")
        g.toggle(x + 130, y, 110, 30, self.p("Panel/Silenced"), "Silenced", INK2)
        g.toggle(x + 250, y, 120, 30, self.p("Panel/Reset"), "Reset (hold)", VAL)
        self.text(x, y + 40, "Reset is the panel's contact: on, then off again", size=11, colour=GREY)
        y += 66
        self.text(x, y + 8, "stair doors", size=12, colour=GREY)
        for j, st in enumerate(STAIRS):
            g.toggle(x + 90 + j * 140, y, 130, 30, self.s(st["id"], "Test/Door_Open", "Sim"), f"Stair {st['id']} door",
                     INK2)


def write_page(pg, path, extra=None):
    pg.g.save(os.path.join(HERE, path))
    return pg


# --- samples from the offline model ------------------------------------------------------------------------------
def offline_samples(pg, b, damper=None):
    out = {}
    for name, target in pg.map.items():
        if target.startswith("link:") or "/Alarms/" in target:
            continue
        t = target.replace("{DAMPER}", f"{B}/Dampers/{damper}") if damper else target
        try:
            out[name] = b.get(t[len(SRV) + 1:])
        except KeyError:
            pass
    return out


def alarm_samples(pg, b, damper=None):
    """Alarm blocks are not signals of autsim: their state from the condition they watch (1 = alarm)."""
    out = {}
    cond = {"Travel": "Travel/Travel_Fault", "Mismatch": "Travel/Mismatch", "LS_Fault": "Travel/LS_Fault",
            "Power": "State/Power_Lost", "Test_Fail": "Test/Test_Failed", "Effect_Failed": "Out/Failed",
            "Restart_Failed": "Restart/Failed"}
    for name, target in pg.map.items():
        if "/Alarms/" not in target:
            continue
        a = target.rsplit("/", 1)[1]
        base = target.replace("{DAMPER}", f"{B}/Dampers/{damper}") if damper else target
        base = base.split("/Alarms/")[0][len(SRV) + 1:]
        if a in cond:
            try:
                out[name] = 1 if b.get(f"{base}/{cond[a]}") >= 0.5 else 0
            except KeyError:
                pass
    return out


def previews(pages):
    from benchlib import Offline
    from tgml_live_preview import preview
    PL, CA = f"{F}/Plant", f"{F}/Cause"
    out = []
    # 1: Z1A, 40 s later Z2B (the other side), S3A stuck open (fails); snapshot 2 s after Z2B: its PFA cell waits
    b = Offline("plant"); b.run(40)
    b.set({f"{F}/Dampers/S3A/Sim/Set/Stuck": 1})
    b.set({f"{PL}/Panel/Line_1": 1}); b.run(40)
    b.set({f"{PL}/Panel/Line_6": 1}); b.run(4)
    m, o = pages["Matrix"], pages["Overview"]
    for pg, png in ((m, "Matrix_preview.png"), (o, "Overview_preview.png")):
        preview(os.path.join(HERE, f"{pg.name}.tgml"), {**offline_samples(pg, b), **alarm_samples(pg, b)},
                os.path.join(HERE, png)); out.append(png)
    pp = pages["Popup"]
    for did, png in (("S3A", "Popup_preview_S3A.png"), ("X1A", "Popup_preview_X1A.png")):
        preview(os.path.join(HERE, "Popup.tgml"), {**offline_samples(pp, b, did), **alarm_samples(pp, b, did)},
                os.path.join(HERE, png)); out.append(png)
    # 2: simulated drill Z4B (dashed row), and the firefighter page during Z1A with extract on Z2A (T10)
    b = Offline("plant"); b.run(40)
    b.set({f"{CA}/Drill/Zone": ZI["Z4B"], f"{CA}/Drill/Mode": 1, f"{CA}/Drill/Start": 1}); b.run(30)
    preview(os.path.join(HERE, "Matrix.tgml"), {**offline_samples(m, b), **alarm_samples(m, b)},
            os.path.join(HERE, "Matrix_preview_drill.png")); out.append("Matrix_preview_drill.png")
    b = Offline("plant"); b.run(40)
    b.set({f"{PL}/Panel/Line_1": 1}); b.run(60)
    b.set({f"{CA}/FF/Enable": 1, f"{CA}/FF/Extract_On_{ZI['Z2A']}": 1}); b.run(60)
    ff = pages["Firefighter"]
    preview(os.path.join(HERE, "Firefighter.tgml"), {**offline_samples(ff, b), **alarm_samples(ff, b)},
            os.path.join(HERE, "Firefighter_preview.png")); out.append("Firefighter_preview.png")
    # 3: full damper test with S2B slow x 1.8 (T7), stopped while the 12th damper is under test
    b = Offline("plant"); b.run(40)
    b.set({f"{F}/Dampers/S2B/Sim/Set/Slow": 1.8, f"{F}/DTest/Set/Start_All": 1})
    b.until(lambda s: s[f"{F}/DTest/Seq/Test_Idx"] == 12, 4000, [f"{F}/DTest/Seq/Test_Idx"], every=1.0); b.run(20)
    tp = pages["Tests"]
    preview(os.path.join(HERE, "Tests.tgml"), {**offline_samples(tp, b), **alarm_samples(tp, b)},
            os.path.join(HERE, "Tests_preview.png")); out.append("Tests_preview.png")
    return out


def main():
    pages = {}
    m = MatrixPage("Matrix", 1320, 640); m.build(); pages["Matrix"] = m
    o = Overview("Overview", 1280, 728); o.build(); pages["Overview"] = o
    p = Popup(); p.build(); pages["Popup"] = p
    t = Tests("Tests", 1280, 600); t.build(); pages["Tests"] = t
    f = Firefighter("Firefighter", 1280, 644); f.build(); pages["Firefighter"] = f
    binds = []
    for name, pg in pages.items():
        pg.g.save(os.path.join(HERE, f"{name}.tgml"))
        if name == "Popup":
            continue
        for bn, tgt in pg.map.items():
            binds.append([f"{F}/{name}", bn, tgt[5:] + "/" if tgt.startswith("link:") else tgt])
    for d in DAMPERS:
        base = f"{B}/Dampers/{d['id']}"
        for bn, tgt in p.map.items():
            binds.append([f"{F}/Dampers/{d['id']}/Popup", bn, tgt.replace("{DAMPER}", base)])
    json.dump(binds, open(os.path.join(HERE, "hmi_binds.json"), "w"), indent=0)
    print(", ".join(f"{n}.tgml {len(pg.map)} binds" for n, pg in pages.items()) +
          f"; hmi_binds.json {len(binds)} (pop-up x {len(DAMPERS)})")
    if "--no-preview" not in sys.argv:
        print("previews: " + ", ".join(previews(pages)))


if __name__ == "__main__":
    main()
