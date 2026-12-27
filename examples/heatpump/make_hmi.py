#!/usr/bin/env python3
"""make_hmi.py - the operator pages of the hybrid heating plant (stage 4 of the task, PROMPT.md), EBO 7.1 graphics (TGML).

    Overview.tgml   <server>/HPP/Overview: the plant drawn simply (borehole field, brine pump, HP01 / HP02 as
                    evaporator - compressor - condenser, charge pumps, diverting valve, Tank A and Tank B with a live
                    temperature gradient between their sensors (one colour scale, every value at its height, a failed
                    sensor shown as "fault"), peak boiler stages, immersion heater, mixing valve, radiator circuit,
                    hot water, PV, meter); pipe colour by temperature (blue 0 .. red 60 degC); flow marks only where
                    there is flow; cards: mode and price now, one tile per heat pump (opens its pop-up), alarms.
    Popup.tgml      ONE heat pump pop-up, loaded into every unit folder <copy>/Units/<id>/Popup and bound to that
                    folder's programs: state, lead / lag, step, timers left, values, counters, COP, SPF, alarms,
                    enable, demand mode, reset.
    Prices.tgml     <server>/HPP/Prices: 48 h price bars coloured by the class the controller's own rule gives each
                    hour (cheap = planned over-charge, expensive, normal; past hours faded), coast and expected
                    surplus hours marked, a now-line; mode now, PV and meter, the 50 kWh peak guard, heat by source,
                    the plant against its baseline copy, the heat pumps' COP and SPF.
    hmi_binds.json  [[graphic below the server, bind name, absolute target], ...] for `ebox.py bind` (deploy.sh
                    step 8); a target ending in "/" is an object (a Link).
    *_preview*.png  rendered with values of the OFFLINE model (autsim.py) in scripted situations
                    (tgml_live_preview.py: the graphics' own scripts run in node; not screenshots of EBO).

    python3 make_hmi.py [--no-preview]

TGML forms: those of the skill's tgml.py (value, text_by, rect_by, lamp, alarm_state, set_button, toggle, button,
pump, flow marks, multi, value_or_fault, bar_scaled, link) plus, written here in the same forms: a pipe segment whose
Stroke a script sets from a temperature, flow marks that start above an analog threshold (ConvertValue with a
number other than 1), one component that draws the 48 price bars from 58 signals. `link()` and the pop-up opened
from it are the forms of ../firematrix (not yet seen in WorkStation there either). Every bound signal is checked
against the programs' public signals (the *_io.json files) and alarm blocks.
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "scripts"))
from tgml import Graphic, FONT                                                              # noqa: E402
from xml.sax.saxutils import escape                                                         # noqa: E402

load = lambda n: json.load(open(os.path.join(HERE, n)))
CFG = load("heatpumps.json")
SRV, F, COPIES = CFG["site"]["server"], CFG["site"]["folder"], CFG["site"]["copies"]
HPS, TANKS = CFG["heatpumps"], CFG["tanks"]
B = f"{SRV}/{F}"
MAIN = COPIES[0]
IO = {**load("site_io.json"), **load("hp_io.json"), **load("tank_io.json"), **load("plant_io.json"),
      **load("energy_io.json")}
ALARMS = {"HP": ["Alarms/" + a for a in ("Fault", "Lockout", "Cannot_Deliver", "Brine_Low", "No_Brine_Flow",
                                         "No_Cond_Flow", "Start_Limit", "Sensor")],
          "Ctl": ["Alarms/" + a for a in ("HW_Warn", "HW_Alarm", "Dis_Failed", "Peak_Weak", "Sensor_Out", "Sensor_Sup")],
          "Energy": ["Alarms/Meter"],
          "Tank": [f"Alarms/Sensor{i}" for i in range(1, 5)]}
ALARM_COND = {"Fault": "Inputs/Fault", "Lockout": "Prot/Lock", "Cannot_Deliver": "Prot/CND", "Brine_Low": "Prot/BL_Wait",
              "No_Brine_Flow": "Prot/NF_Brine", "No_Cond_Flow": "Prot/NF_Cond", "Start_Limit": "State/Start_Limit",
              "HW_Warn": "Alarms/HW_Low55", "HW_Alarm": "Alarms/HW_Low50", "Dis_Failed": "Dis/Failed",
              "Peak_Weak": "Peak/Weak", "Sensor": "Sensors/Bad", "Sensor_Out": "Alarms/Out_Bad", "Sensor_Sup": "Alarms/Sup_Bad", "Meter": "Read/Bad",
              **{f"Sensor{i}": f"Layers/Fault{i}" for i in range(1, 5)}}
PAGES = ["Overview", "Prices"]

# --- palette: dark text on light fills; red only for faults and alarms; nothing under 11 px -----------------------
BG = "#EEF0F3"; CARD = "#FFFFFF"; EDGE = "#C9CED6"; INK = "#1F2329"; INK2 = "#3C4043"; GREY = "#5F6368"
MUTE = "#80868B"; VAL = "#0B57D0"; OK_C = "#1E8E3E"; ALM = "#D93025"; WARN = "#B06000"; PIPE0 = "#9AA0A6"
CHEAP_C = "#1E8E3E"; EXP_C = "#E8710A"; NORM_C = "#8AB4F8"; COAST_T = "#D2E3FC"; SUN_T = "#FEEFC3"
HPSTATE = [(0, "OFF", GREY), (1, "STARTING", VAL), (2, "RUNNING", OK_C), (3, "HOT WATER", "#8E24AA"),
           (4, "CANNOT DELIVER", WARN), (5, "FAULT", ALM), (6, "LOCKED OUT", ALM), (7, "POST-RUN", VAL),
           (8, "BRINE LOW", ALM)]
HPFILL = {0: "#F1F3F4", 1: "#D2E3FC", 2: "#CEEAD6", 3: "#E9D2F4", 4: "#FEEFC3", 5: "#FAD2CF", 6: "#FAD2CF",
          7: "#D2E3FC", 8: "#FAD2CF"}
STEP = [(0, "off", GREY), (1, "starting: pumps, flow proofs", VAL), (2, "compressor running", OK_C),
        (3, "charge pump post-run", VAL)]
CLASS = [(0, "normal", INK2), (1, "CHEAP", CHEAP_C), (2, "EXPENSIVE", EXP_C)]
MODE = [(0, "normal charging", INK2), (1, "cheap: over-charge", CHEAP_C), (2, "expensive: lean", EXP_C),
        (3, "coast: room for the sun", VAL)]

# temperature -> colour (blue 0 .. red 60 degC), the same in JS (pipes, tanks) and Python (legend)
STOPS = [(44, 123, 182), (145, 82, 170), (215, 48, 31)]
TC_JS = ('function tc(v){if(!(v>-100&&v<140))return "#BDC1C6";var k=v/60;if(k<0)k=0;if(k>1)k=1;'
         f'var a=[{",".join(map(str, STOPS[0]))}],m=[{",".join(map(str, STOPS[1]))}],b=[{",".join(map(str, STOPS[2]))}];'
         'var p=k<0.5?a:m,q=k<0.5?m:b,f=k<0.5?k*2:(k-0.5)*2;var s="#";'
         'for(var i=0;i<3;i++){var n=Math.round(p[i]+(q[i]-p[i])*f).toString(16);s+=(n.length<2?"0":"")+n;}return s;}')


def tc(v):
    k = min(1.0, max(0.0, v / 60)); p, q, f = (STOPS[0], STOPS[1], k * 2) if k < 0.5 else (STOPS[1], STOPS[2], k * 2 - 1)
    return "#" + "".join(f"{round(p[i] + (q[i] - p[i]) * f):02x}" for i in range(3))


def signal_ok(target):
    """'/Server 1/HPP/Main/Units/HP01/HP/State/State' -> is it a public signal (or alarm) of that program?"""
    parts = target[len(B) + 1:].split("/")
    if parts[0] in ("Site", "Price"):
        prog, sig = parts[0], parts[1:]
    elif parts[0] in COPIES and parts[1] in ("Ctl", "Model", "Energy"):
        prog, sig = parts[1], parts[2:]
    elif parts[0] in COPIES and parts[1] == "Units":
        prog, sig = {"HP": "HP", "Sim": "HPSim"}[parts[3]], parts[4:]
    elif parts[0] in COPIES and parts[1] == "Tanks":
        prog, sig = "Tank", parts[4:]
    else:
        return False
    sig = "/".join(sig)
    return sig in IO[prog] or sig in ALARMS.get(prog, [])


class Page:
    def __init__(self, name, w, h):
        self.name, self.g, self.map = name, Graphic(w, h, background=BG), {}

    def bind(self, name, target):
        if not target.startswith("link:") and not signal_ok(target):
            raise SystemExit(f"{self.name}: bind {name}: {target} is not a public signal of the programs")
        if self.map.get(name, target) != target:
            raise SystemExit(f"{self.name}: bind {name} used for two targets")
        self.map[name] = target
        return name

    # --- signal shortcuts (the controlled copy) ---------------------------------------------------------------
    def _n(self, pre, sig, target):
        return self.bind(f"{pre}_{sig.replace('/', '_')}", target)

    def s(self, sig):
        return self._n("S", sig, f"{B}/Site/{sig}")

    def pr(self, sig):
        return self._n("P", sig, f"{B}/Price/{sig}")

    def c(self, sig, cp=MAIN):
        return self._n("C" if cp == MAIN else f"C{cp}", sig, f"{B}/{cp}/Ctl/{sig}")

    def m(self, sig, cp=MAIN):
        return self._n("M" if cp == MAIN else f"M{cp}", sig, f"{B}/{cp}/Model/{sig}")

    def e(self, sig, cp=MAIN):
        return self._n("E" if cp == MAIN else f"E{cp}", sig, f"{B}/{cp}/Energy/{sig}")

    def u(self, uid, sig, prog="HP", cp=MAIN):
        return self._n(f"{uid}{'S' if prog == 'Sim' else ''}{'' if cp == MAIN else cp}", sig,
                       f"{B}/{cp}/Units/{uid}/{prog}/{sig}")

    def tk(self, tid, sig, cp=MAIN):
        return self._n(f"{tid}{'' if cp == MAIN else cp}", sig, f"{B}/{cp}/Tanks/{tid}/Tank/{sig}")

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

    def value(self, x, y, name, decimals=1, unit="", size=13, colour=VAL, align="Left", bold=True):
        assert size >= 11
        self.g.value(x, y, name, decimals=decimals, unit=unit, size=size, colour=colour, align=align, bold=bold)

    def text_by(self, x, y, name, cases, size=12, bold=True, align="Left", default=""):
        assert size >= 11
        self.g.text_by(x, y, name, cases, size=size, bold=bold, align=align, default=default)

    def script_text(self, x, y, name, js, size=12, bold=True, colour=INK, align="Left", default="--"):
        """Text whose script computes Content (and Stroke) from one value v (the form of tgml.value())."""
        assert size >= 11
        self.g._bind(name)
        self.g.items.append(
            f'<Text FontFamily="{FONT}" FontSize="{size}" FontWeight="{"Bold" if bold else "Normal"}" '
            f'HorizontalAlign="{align}" Left="{x}" Stroke="{colour}" Top="{y}"><Bind Name="{name}">'
            f'<Script OnSignalChange="signal"><![CDATA[function signal(evt){{var t=evt.getTarget().getParentNode();'
            f'var v=Number(evt.getValue());{js}}}]]></Script></Bind>{escape(default)}</Text>')

    def mmss(self, x, y, name, size=12, colour=INK, align="Left"):
        js = ('var s=Math.max(0,Math.floor(v));var m=Math.floor(s/60),r=s%60;'
              't.setAttribute("Content",v<=0?"-":(m+":"+(r<10?"0":"")+r));')
        self.script_text(x, y, name, js, size=size, colour=colour, align=align, default="-")

    def hhmm(self, x, y, name, size=12, colour=INK, align="Left"):
        """Time of day in seconds -> hh:mm."""
        js = ('var s=Math.max(0,Math.floor(v));var h=Math.floor(s/3600),m=Math.floor(s/60)%60;'
              'function z(n){return (n<10?"0":"")+n;}t.setAttribute("Content",z(h)+":"+z(m));')
        self.script_text(x, y, name, js, size=size, colour=colour, align=align)

    def command(self, x, y, w, h, name, label):
        """Operator command: each click changes the value 0 <-> 1 once; the program acts on the change (Reset)."""
        self.g.button(x, y, w, h, name, label, "setValue(b.getFullBindName(),v>0.5?0:1);")

    def kv(self, x, y, label, name, decimals=1, unit="", w=110, size=14, colour=VAL):
        """Label (grey, small) and a value to its right."""
        self.text(x, y + 2, label, size=11, colour=GREY)
        self.value(x + w, y, name, decimals=decimals, unit=unit, size=size, colour=colour)

    def nav(self, here):
        x = self.g.w - 16
        for p in reversed(PAGES):
            w = 24 + 8 * len(p)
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


# --- the plant page ---------------------------------------------------------------------------------------------
class Overview(Page):
    """Coordinates of the drawing (page 1600 x 900; the schematic card x 8..1188)."""
    BR_S, BR_R = 90, 160                 # brine supply / return riser (x)
    HPX0, HPX1 = 250, 390                # heat pump block: evaporator left side .. condenser right side
    HPY = {0: 150, 1: 360}               # top of each heat pump block (110 high)
    RET, HOT = 450, 500                  # condenser return header / hot header (x)
    VX, VY = 570, 130                    # diverting valve
    TA = (650, 200, 100, 320)            # Tank A x, y, w, h (4 layers of 80)
    TB = (1010, 200, 80, 160)            # Tank B (2 layers of 80): the same scale per layer
    PS = 6                               # pipe width

    def build(self):
        g = self.g
        self.header("Hybrid heating plant", "ground-source heat pumps, buffer and hot water tanks, peak heat, PV; "
                    "pipe colour = temperature, marks move only where there is flow; click a heat pump tile for its pop-up")
        self.card(8, 68, 1180, 824)
        self.pipes()
        self.equipment()
        self.legend(24, 846)
        self.cards()

    # pipes: temperature-coloured segments, flow marks, the two crossings with the lower pipe cut
    def tpipe(self, pts, name, sw=None):
        sw = sw or self.PS
        self.g._bind(name)
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            self.g.items.append(
                f'<Line Stroke="{PIPE0}" StrokeWidth="{sw}" X1="{x1}" X2="{x2}" Y1="{y1}" Y2="{y2}"><Bind Name="{name}">'
                f'<Script OnSignalChange="signal"><![CDATA[function signal(evt){{var l=evt.getTarget().getParentNode();'
                f'var v=Number(evt.getValue());{TC_JS}l.setAttribute("Stroke",tc(v));}}]]></Script></Bind></Line>')

    def flow(self, x1, y1, x2, y2, name, thr=1, seconds=1.0):
        """Flow marks from (x1, y1) to (x2, y2) (one straight run) while the signal is thr or more."""
        g = self.g; g._bind(name)
        vertical = x1 == x2
        L = abs(y2 - y1) if vertical else abs(x2 - x1)
        k = 1 if (y2 > y1 if vertical else x2 > x1) else -1
        n = int(L // 20) + 2; th = 4
        if vertical:
            marks = "".join(f'<Rectangle Fill="#FFFFFF" Height="8" Left="0" Stroke="None" Top="{20 * i - 20}" Width="{th}"/>'
                            for i in range(n))
            box = f'ContentHeight="{L}" ContentWidth="{th}" Height="{L}" Width="{th}" Left="{x1 - th / 2}" Top="{min(y1, y2)}"'
        else:
            marks = "".join(f'<Rectangle Fill="#FFFFFF" Height="{th}" Left="{20 * i - 20}" Stroke="None" Top="0" Width="8"/>'
                            for i in range(n))
            box = f'ContentHeight="{th}" ContentWidth="{L}" Height="{th}" Width="{L}" Left="{min(x1, x2)}" Top="{y1 - th / 2}"'
        frm, to = (0, 20) if k > 0 else (20, 0)
        run = (f'<Bind Attribute="Animation" Name="{name}"><ConvertValue AttributeValue="Stop" SignalLessOrEqualTo="{thr / 2 if thr < 1 else 0}"/>'
               f'<ConvertValue AttributeValue="Start" SignalMoreOrEqualTo="{thr}"/></Bind>')
        vis = (f'<Bind Attribute="Visibility" Name="{name}"><ConvertValue AttributeValue="Hidden" '
               f'SignalLessOrEqualTo="{thr / 2 if thr < 1 else 0}"/><ConvertValue AttributeValue="Visible" '
               f'SignalMoreOrEqualTo="{thr}"/></Bind>')
        g.items.append(f'<Component Clip="True" {box} Visibility="Hidden">{vis}<Group>{marks}<Translate><Animate Animation="Stop" '
                       f'Attribute="{"Y" if vertical else "X"}" AutoReverse="False" CalcMode="Linear" Duration="{seconds}" '
                       f'Freeze="False" From="{frm}" To="{to}">{run}</Animate></Translate></Group></Component>')

    def run(self, pts, temp, flow, thr=1, seconds=1.0):
        """A pipe run: coloured by `temp`, marks on every straight piece longer than 30 px while `flow` >= thr."""
        self.tpipe(pts, temp)
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            if abs(x2 - x1) + abs(y2 - y1) > 30:
                self.flow(x1, y1, x2, y2, flow, thr, seconds)

    def cut(self, x, y, vertical=True):
        """The pipe drawn before is cut where the next one crosses it (draw this, then the crossing pipe)."""
        if vertical:
            self.g.rect(x - self.PS, y - 9, 2 * self.PS, 18, fill=CARD, stroke="None")
        else:
            self.g.rect(x - 9, y - self.PS, 18, 2 * self.PS, fill=CARD, stroke="None")

    def pipes(self):
        Bs, Br, X0, X1, RET, HOT = self.BR_S, self.BR_R, self.HPX0, self.HPX1, self.RET, self.HOT
        bpump = self.c("Out/Brine_Pump")
        tbi = self.m("Bore/T_Bi")
        h1, h2 = HPS[0]["id"], HPS[1]["id"]
        y1, y2 = self.HPY[0], self.HPY[1]
        # brine: supply riser up to HP01, HP02 branch; return from both down to the field
        self.run([(Bs, 600), (Bs, y1 + 20), (X0, y1 + 20)], tbi, bpump)
        self.run([(X0, y1 + 90), (Br, y1 + 90), (Br, 600)], self.u(h1, "Inputs/T_Bo"), bpump)
        self.run([(X0, y2 + 90), (Br, y2 + 90)], self.u(h2, "Inputs/T_Bo"), self.u(h2, "Model/BFlow", "Sim"))
        # condenser side: return header (from the tanks) into both units
        tci = self.m("Sensors/T_Ci")
        mc = self.m("Flow/M_C")
        self.run([(RET, 750), (RET, y1 + 90)], tci, mc, thr=0.05)
        self.run([(RET, y1 + 90), (X1, y1 + 90)], tci, self.u(h1, "Model/CFlow", "Sim"))
        self.run([(RET, y2 + 90), (X1, y2 + 90)], tci, self.u(h2, "Model/CFlow", "Sim"))
        # hot header from both condensers to the diverting valve
        tmix = self.m("Flow/T_Co_Mix")
        self.run([(X1, y1 + 20), (HOT, y1 + 20)], self.u(h1, "Inputs/T_Co"), self.u(h1, "Model/CFlow", "Sim"))
        self.run([(HOT, y2 + 20), (HOT, self.VY), (self.VX - 14, self.VY)], tmix, mc, thr=0.05)
        # tank A: from the valve to its top, from its bottom back to the header
        ax, ay, aw, ah = self.TA
        self.run([(self.VX + 14, self.VY), (ax + aw / 2, self.VY), (ax + aw / 2, ay)], tmix, self.m("Flow/M_A"), thr=0.05)
        self.run([(ax, ay + ah - 20), (RET, ay + ah - 20)], self.m("Sensors/B4"), self.m("Flow/M_A"), thr=0.05)
        # tank B: valve top port over tank A to its top; its bottom back to the header along the floor
        bx, by, bw, bh = self.TB
        self.run([(self.VX, self.VY - 14), (self.VX, 96), (bx + bw / 2, 96), (bx + bw / 2, by)], tmix,
                 self.m("Flow/M_B"), thr=0.05)
        self.run([(bx, by + bh - 16), (990, by + bh - 16), (990, 750), (RET, 750)], self.m("Sensors/D2"),
                 self.m("Flow/M_B"), thr=0.05)
        # radiator circuit: tank A top -> mixing valve -> circuit pump -> radiators; return to tank A and the bypass
        heat = self.c("Mix/Heat_On")
        self.run([(ax + aw, ay + 20), (826, ay + 20)], self.m("Sensors/B1"), self.m("Flow/M_D"), thr=0.05)
        self.run([(854, ay + 20), (940, ay + 20), (940, 600)], self.m("Bldg/T_Sup"), heat)
        self.run([(870, 650), (840, 650), (840, ay + 34)], self.m("Bldg/T_Ret"), heat)
        self.run([(840, 480), (ax + aw, 480)], self.m("Bldg/T_Ret"), self.m("Flow/M_D"), thr=0.05)
        # hot water out (top), cold water in (bottom), recirculation loop
        draw = self.s("Draw/Draw")
        self.run([(bx + bw, by + 16), (1170, by + 16)], self.m("Sensors/D1"), draw, thr=0.01)
        self.g.pipe([(1170, by + bh - 16), (bx + bw, by + bh - 16)], tc(10), sw=self.PS)
        self.flow(1170, by + bh - 16, bx + bw, by + bh - 16, draw, 0.01)
        self.run([(1110, by + 16), (1110, by + 104), (bx + bw, by + 104)], self.m("Sensors/D1"), self.c("Out/Recirc"))
        # the two crossings: HP02's brine supply over the brine return riser, HP02's outlet over the return header
        self.cut(Br, y2 + 20)
        self.run([(Bs, y2 + 20), (X0, y2 + 20)], tbi, self.u(h2, "Model/BFlow", "Sim"))
        self.cut(RET, y2 + 20)
        self.run([(X1, y2 + 20), (HOT, y2 + 20)], self.u(h2, "Inputs/T_Co"), self.u(h2, "Model/CFlow", "Sim"))

    # equipment over the pipes
    def tri(self, cx, cy, side, s=12, fill="#FFFFFF", bind=None, on=None, off=None):
        pts = {"L": [(cx - s, cy - s * 0.7), (cx, cy), (cx - s, cy + s * 0.7)],
               "R": [(cx + s, cy - s * 0.7), (cx, cy), (cx + s, cy + s * 0.7)],
               "U": [(cx - s * 0.7, cy - s), (cx, cy), (cx + s * 0.7, cy - s)],
               "D": [(cx - s * 0.7, cy + s), (cx, cy), (cx + s * 0.7, cy + s)]}[side]
        if bind:
            self.g.polygon(pts, fill=off, stroke=INK, bind=bind, on=on, off=off)
        else:
            self.g.polygon(pts, fill=fill, stroke=INK)

    def exchanger(self, x, y, w, h):
        self.g.rect(x, y, w, h, fill="#FFFFFF", stroke=INK, sw=1.5)
        self.g.line(x, y + h, x + w, y, INK, 1.5)

    def tank(self, x, y, w, h, tid, sensors):
        """Tank with the temperature gradient between its sensors (failed sensors left out), each value at its
        height, layer names on the left."""
        n = len(sensors); NB = 8 * n
        keys = "ABCD"[:n]; oks = "EFGH"[:n]
        names = {k: self.m(f"Sensors/{s}") for k, s in zip(keys, sensors)}
        names.update({o: self.tk(tid, f"Layers/Ok{i + 1}") for i, o in enumerate(oks)})
        bands = [f'<Rectangle Fill="#BDC1C6" Height="{h / NB + 0.6:.2f}" Left="0" Stroke="None" Top="{j * h / NB:.2f}" '
                 f'Width="{w}"/>' for j in range(NB)]
        js = (TC_JS + f'var T=[{",".join(keys)}],K=[{",".join(oks)}],P=[],V=[];'
              f'for(var i=0;i<{n};i++){{if(K[i]>=0.5){{P.push((i+0.5)/{n});V.push(T[i]);}}}}'
              f'for(var j=0;j<{NB};j++){{var y=(j+0.5)/{NB},col="#BDC1C6";if(P.length>0){{var x=V[0];'
              'if(y>=P[P.length-1])x=V[V.length-1];else if(y>P[0]){for(var q=0;q<P.length-1;q++){'
              'if(y>=P[q]&&y<=P[q+1]){x=V[q]+(V[q+1]-V[q])*(y-P[q])/(P[q+1]-P[q]);break;}}}col=tc(x);}'
              'el("Rectangle",j).setAttribute("Fill",col);}')
        self.g.multi(x, y, w, h, names, bands, js, init={o: 1 for o in oks}, clip=True)
        self.g.rect(x, y, w, h, fill="None", stroke=INK, sw=2, radius=6)
        lh = h / n
        for i, s in enumerate(sensors):
            yy = y + (i + 0.5) * lh
            if i:
                self.g.line(x, y + i * lh, x + 8, y + i * lh, INK2, 1)
            self.g.rect(x + w / 2 - 34, yy - 12, 68, 24, fill="#FFFFFF", stroke=EDGE, radius=4)
            self.text(x + w / 2 - 30, yy - 7, s, size=11, bold=True, colour=GREY)
            self.g.value_or_fault(x + w / 2 - 12, yy - 9, self.m(f"Sensors/{s}"), self.tk(tid, f"Layers/Fault{i + 1}"),
                                  decimals=1, size=12, colour=INK, w=44, align="Right")

    def equipment(self):
        g = self.g
        Bs, Br, X0, X1 = self.BR_S, self.BR_R, self.HPX0, self.HPX1
        # borehole field
        g.rect(28, 600, 196, 180, fill="#EFE6DA", stroke="#A1887F", radius=4)
        for i in range(6):
            x = 48 + i * 30
            g.line(x, 612, x, 722, "#8D6E63", 2); g.line(x + 10, 612, x + 10, 722, "#8D6E63", 2)
            g.path(f"M{x},722 Q{x + 5},732 {x + 10},722", stroke="#8D6E63", sw=2)
        self.text(36, 738, "borehole field 6 x 250 m", size=11, colour=INK2)
        self.kv(36, 756, "ground", self.m("Bore/T_Bh"), unit="\xb0C", w=50, size=12, colour=INK)
        self.kv(124, 756, "in", self.m("Bore/T_Bi"), unit="\xb0C", w=20, size=12, colour=INK)
        g.pump(Bs - 18, 520, self.c("Out/Brine_Pump"), d=36, direction="up")
        self.text(Bs - 24, 538, "brine pump", size=11, colour=INK2, align="Right")
        # heat pumps: evaporator - compressor - condenser, state colour behind
        for k, h in enumerate(HPS):
            uid, y = h["id"], self.HPY[k]
            g.rect_by(X0 - 10, y - 26, X1 - X0 + 20, 150, self.u(uid, "State/State"), HPFILL, stroke=EDGE, radius=8)
            self.text(X0 - 2, y - 22, uid, size=14, bold=True)
            self.text_by(X0 + 44, y - 20, self.u(uid, "State/State"), HPSTATE, size=11, default="-")
            self.exchanger(X0, y, 36, 110)
            self.exchanger(X1 - 36, y, 36, 110)
            g.line(X0 + 36, y + 30, X1 - 36, y + 30, INK2, 1.5); g.line(X0 + 36, y + 80, X1 - 36, y + 80, INK2, 1.5)
            cx = (X0 + X1) / 2
            g.items.append(f'<Ellipse Fill="#BDC1C6" Height="40" Left="{cx - 20}" Stroke="{INK}" StrokeWidth="2" '
                           f'Top="{y + 35}" Width="40">{g._fill_bind(self.u(uid, "Seq/Comp"), "#34A853", "#BDC1C6")}</Ellipse>')
            self.text(cx, y + 47, "C", size=13, bold=True, colour=INK, align="Center")
            self.text(X0 + 18, y + 112, "evap.", size=11, colour=GREY, align="Center")
            self.text(X1 - 18, y + 112, "cond.", size=11, colour=GREY, align="Center")
            g.pump(X1 + 8, y + 4, self.u(uid, "Seq/CP_Cmd"), d=32, direction="right")
            self.value(X1 + 6, y - 2 - 14, self.u(uid, "Inputs/T_Co"), unit="\xb0C", size=11, colour=INK, bold=False)
        # diverting valve: open port filled
        vx, vy = self.VX, self.VY
        div = self.c("Out/Div")
        self.tri(vx, vy, "L")
        self.tri(vx, vy, "R", bind=div, on="#FFFFFF", off=OK_C)
        self.tri(vx, vy, "U", bind=div, on=OK_C, off="#FFFFFF")
        self.text(vx - 16, vy + 16, "diverting valve", size=11, colour=INK2)
        self.text_by(vx - 16, vy + 30, div, [(0, "to Tank A (heating)", INK2), (1, "to Tank B (hot water)", "#8E24AA")],
                     size=11, default="-")
        self.value(self.HOT + 6, self.VY + 46, self.m("Flow/T_Co_Mix"), unit="\xb0C", size=11, colour=INK, bold=False)
        self.value(self.HOT + 6, self.VY + 60, self.m("Flow/M_C"), decimals=2, unit="kg/s", size=11, colour=INK, bold=False)
        self.value(self.RET + 8, 724, self.m("Sensors/T_Ci"), unit="\xb0C", size=11, colour=INK, bold=False)
        # tanks
        ax, ay, aw, ah = self.TA
        bx, by, bw, bh = self.TB
        self.tank(ax, ay, aw, ah, "TankA", ["B1", "B2", "B3", "B4"])
        self.tank(bx, by, bw, bh, "TankB", ["D1", "D2"])
        for (x, y, w, h), tid, title in ((self.TA, "TankA", "Tank A buffer 4 m\xb3"), (self.TB, "TankB", "Tank B hot water")):
            self.text(x + w / 2, y + h + 6, title, size=12, bold=True, align="Center")
            self.value(x + w / 2 - 4, y + h + 22, self.tk(tid, "Energy/E_kWh"), decimals=0, unit="kWh", size=12, colour=INK,
                       align="Right")
            self.value(x + w / 2 + 4, y + h + 22, self.tk(tid, "Energy/Charge_Pct"), decimals=0, unit="%", size=12,
                       colour=VAL)
        # peak boiler on the top of tank A: 3 x 20 kW, a lamp per stage
        g.rect(ax - 98, ay + 24, 86, 74, fill="#FFFFFF", stroke=INK, radius=4)
        g.line(ax - 12, ay + 50, ax, ay + 50, INK, 4)
        self.text(ax - 92, ay + 28, "peak boiler", size=11, bold=True)
        self.text(ax - 92, ay + 42, "3 x 20 kW", size=11, colour=GREY)
        for i in range(3):
            g.level_lamp(ax - 92 + i * 24, ay + 62, self.c("Peak/Peak_N"), i + 0.5, d=16, below="#BDC1C6", above=ALM)
        self.text(ax - 92, ay + 80, "stages 1 2 3", size=11, colour=GREY)
        # immersion heater in the top of tank B (zigzag, red while on)
        zz = " ".join(f"L{bx + 10 + i * 10},{by + 14 + (7 if i % 2 else -7)}" for i in range(7))
        imm = self.c("HW/Imm")
        g.items.append(f'<Path Fill="None" PathData="M{bx + 2},{by + 14} {zz} L{bx + bw - 2},{by + 14}" Stroke="#5F6368" '
                       f'StrokeWidth="2.5">{g._alt((imm, "#FBBC04"), "#5F6368")}</Path>')
        g.lamp(bx - 6, by + bh + 44, imm, d=14, on=ALM)
        self.text(bx + 14, by + bh + 44, "immersion 15 kW", size=11, colour=INK2)
        # mixing valve, circuit pump, radiators in the building
        self.tri(840, ay + 20, "L"); self.tri(840, ay + 20, "R"); self.tri(840, ay + 20, "D")
        self.text(826, ay - 14, "mixing", size=11, colour=INK2)
        self.value(870, ay - 14, self.c("Mix/Mix_Y"), decimals=0, unit="%", size=11, colour=INK)
        g.pump(940 - 18, 300, self.c("Mix/Heat_On"), d=36, direction="down")
        self.text(964, 312, "circuit", size=11, colour=INK2)
        g.rect(780, 560, 200, 170, fill="None", stroke=GREY, radius=6)
        self.text(790, 566, "building", size=11, bold=True, colour=GREY)
        g.rect(870, 600, 90, 64, fill="#FFFFFF", stroke=INK, radius=3)
        for i in range(8):
            g.line(880 + i * 10, 606, 880 + i * 10, 658, INK2, 1.5)
        self.kv(790, 676, "room", self.m("Bldg/T_In"), unit="\xb0C", w=40, size=13, colour=INK)
        self.kv(790, 696, "supply", self.m("Bldg/T_Sup"), unit="\xb0C", w=40, size=12, colour=INK)
        self.kv(880, 696, "curve", self.c("Curve/T_Curve"), unit="\xb0C", w=36, size=12, colour=INK)
        self.kv(880, 676, "return", self.m("Bldg/T_Ret"), unit="\xb0C", w=40, size=12, colour=INK)
        # hot water: draw, recirculation pump
        g.pump(1110 - 16, by + 44, self.c("Out/Recirc"), d=32, direction="down")
        self.text(1132, by + 52, "recirc.", size=11, colour=INK2)
        self.text(1182, by - 12, "hot water", size=11, colour=INK2, align="Right")
        self.value(1182, by + 22, self.s("Draw/Draw"), decimals=2, unit="l/s", size=11, colour=INK,
                   align="Right", bold=False)
        self.text(1182, by + bh - 34, "cold water", size=11, colour=INK2, align="Right")
        # outdoor, clock
        self.text(24, 80, "outdoor", size=11, colour=GREY)
        self.value(24, 94, self.s("Weather/T_Out"), unit="\xb0C", size=20, colour=INK)
        self.text(130, 80, "plant time", size=11, colour=GREY)
        self.hhmm(130, 96, self.s("Clock/Tod"), size=16, colour=INK)
        self.text(190, 100, "day", size=11, colour=GREY)
        self.value(216, 98, self.s("Clock/Day"), decimals=0, size=12, colour=INK, bold=False)
        # PV, meter, grid
        self.pv_meter(1000, 600)

    def pv_meter(self, x, y):
        g = self.g
        g.polygon([(x + 10, y + 50), (x + 30, y + 10), (x + 100, y + 10), (x + 80, y + 50)], fill="#1A3D7C", stroke=INK)
        for i in range(1, 4):
            g.line(x + 10 + i * 17.5, y + 50, x + 30 + i * 17.5, y + 10, "#8AB4F8", 1)
        g.line(x + 20, y + 30, x + 90, y + 30, "#8AB4F8", 1)
        self.text(x + 10, y + 56, "PV", size=11, bold=True, colour=INK2)
        self.value(x + 34, y + 55, self.s("PV/P_PV"), unit="kW", size=13, colour=INK)
        g.rect(x + 110, y + 10, 66, 44, fill="#FFFFFF", stroke=INK, radius=4)
        self.text(x + 143, y + 14, "meter", size=11, bold=True, align="Center")
        self.value(x + 143, y + 32, self.e("Meter/P_Meter"), unit="kW", size=12, colour=INK, align="Center")
        g.line(x + 80, y + 30, x + 110, y + 30, GREY, 2)
        g.line(x + 143, y + 54, x + 143, y + 84, GREY, 2)
        self.text(x + 143, y + 86, "grid", size=11, colour=INK2, align="Center")
        self.text(x + 10, y + 82, "+ import / - export", size=11, colour=GREY)
        g.lamp(x + 10, y + 104, self.e("PV/PV_Run"), d=14, on="#F9AB00")
        self.text(x + 30, y + 104, "PV run", size=11, colour=INK2)
        g.lamp(x + 90, y + 104, self.e("PV/PV_Run2"), d=14, on="#F9AB00")
        self.text(x + 110, y + 104, "2nd unit", size=11, colour=INK2)

    def legend(self, x, y):
        g = self.g
        self.text(x, y, "pipe temperature", size=11, colour=GREY)
        for i in range(60):
            g.rect(x + 110 + i * 3, y + 2, 3.4, 12, fill=tc(i + 0.5), stroke="None")
        for t in (0, 30, 60):
            self.text(x + 110 + t * 3, y + 16, f"{t}", size=11, colour=GREY, align="Center")
        self.text(x + 300, y, "\xb0C", size=11, colour=GREY)
        lx = x + 340
        g.items.append(f'<Ellipse Fill="#34A853" Height="16" Left="{lx}" Stroke="#3C4043" StrokeWidth="2" Top="{y}" Width="16"/>')
        g.polygon([(lx + 5, y + 4), (lx + 12, y + 8), (lx + 5, y + 12)], fill="#FFFFFF", stroke="#3C4043")
        self.text(lx + 22, y + 1, "pump on (grey off, red fault)", size=11, colour=INK2)
        lx += 210
        self.tri(lx + 10, y + 8, "L", s=8, fill=OK_C); self.tri(lx + 10, y + 8, "R", s=8)
        self.text(lx + 24, y + 1, "valve, open port green", size=11, colour=INK2)
        lx += 170
        g.rect(lx, y + 2, 14, 12, fill="#FFFFFF", stroke=INK); g.line(lx, y + 14, lx + 14, y + 2, INK, 1)
        self.text(lx + 20, y + 1, "exchanger", size=11, colour=INK2)
        lx += 90
        g.rect(lx, y + 5, 30, 6, fill=tc(40), stroke="None")
        g.rect(lx + 6, y + 6, 8, 4, fill="#FFFFFF", stroke="None"); g.rect(lx + 18, y + 6, 8, 4, fill="#FFFFFF", stroke="None")
        self.text(lx + 36, y + 1, "flow marks", size=11, colour=INK2)

    # right column: mode and price, heat pump tiles, alarms
    def cards(self):
        g = self.g
        x0, w = 1196, 396
        self.card(x0, 68, w, 176, "Mode")
        x = x0 + 16
        self.text_by(x, 98, self.e("Mode/Mode"), MODE, size=17, default="-")
        self.kv(x, 130, "price now", self.pr("Now/P_Now"), unit="c/kWh", w=70, size=14)
        self.text_by(x + 200, 132, self.pr("Rank/Class"), CLASS, size=13, default="-")
        self.kv(x, 154, "curve", self.c("Curve/T_Curve"), unit="\xb0C", w=70, size=14, colour=INK)
        self.kv(x + 200, 154, "charge to", self.c("Curve/T_Cs"), unit="\xb0C", w=70, size=14, colour=INK)
        for i, (sig, label, on) in enumerate((("Charge/Charge", "charging", OK_C), ("HW/Prio", "hot water priority", "#8E24AA"),
                                              ("Peak/Takeover", "peak take-over", WARN), ("Dis/Active", "disinfection", VAL))):
            xx, yy = x + (i % 2) * 190, 182 + (i // 2) * 24
            g.lamp(xx, yy, self.c(sig), d=14, on=on)
            self.text(xx + 20, yy, label, size=12, colour=INK2)
        y0 = 252
        for k, h in enumerate(HPS):
            self.hp_tile(x0, y0 + k * 216, w, 208, h["id"], k + 1)
        self.alarms(x0, y0 + 2 * 216, w, 892 - (y0 + 2 * 216))

    def hp_tile(self, x0, y0, w, h, uid, k):
        g = self.g
        self.card(x0, y0, w, h)
        g.rect_by(x0 + 1, y0 + 1, 8, h - 2, self.u(uid, "State/State"), {kk: (v if kk else "#DADCE0") for kk, v in
                  {0: "#DADCE0", 1: VAL, 2: OK_C, 3: "#8E24AA", 4: "#F9AB00", 5: ALM, 6: ALM, 7: VAL, 8: ALM}.items()},
                  stroke="None", radius=3)
        x = x0 + 20
        self.text(x, y0 + 10, uid, size=16, bold=True)
        self.text_by(x + 56, y0 + 13, self.c("Stage/Lead"), [(k, "lead", VAL)] + [(j + 1, "lag", GREY) for j in
                                                                                     range(len(HPS)) if j + 1 != k],
                     size=12, default="-")
        self.text_by(x + 110, y0 + 9, self.u(uid, "State/State"), HPSTATE, size=17, default="-")
        g.link(x0 + w - 104, y0 + 8, 92, 26, self.link(f"POP_{uid}", f"{B}/{MAIN}/Units/{uid}/Popup"), "details",
               command="OpenInNewWindow", size=12)
        y = y0 + 44
        self.text(x, y, "heat", size=11, colour=GREY); self.text(x + 120, y, "electric", size=11, colour=GREY)
        self.text(x + 240, y, "COP now", size=11, colour=GREY)
        self.value(x, y + 14, self.u(uid, "Count/Q_Heat"), unit="kW", size=22, colour=INK)
        self.value(x + 120, y + 14, self.u(uid, "Inputs/P_El"), unit="kW", size=22, colour=INK)
        self.value(x + 240, y + 14, self.u(uid, "Count/COP_Now"), decimals=2, size=22, colour=VAL)
        y += 56
        self.text(x, y, "brine in / out", size=11, colour=GREY)
        self.value(x + 110, y - 2, self.u(uid, "Inputs/T_Bi"), unit="\xb0C", size=13, colour=INK)
        self.value(x + 190, y - 2, self.u(uid, "Inputs/T_Bo"), unit="\xb0C", size=13, colour=INK)
        y += 22
        self.text(x, y, "condenser in / out", size=11, colour=GREY)
        self.value(x + 110, y - 2, self.u(uid, "Inputs/T_Ci"), unit="\xb0C", size=13, colour=INK)
        self.value(x + 190, y - 2, self.u(uid, "Inputs/T_Co"), unit="\xb0C", size=13, colour=INK)
        y += 22
        self.text(x, y, "starts today", size=11, colour=GREY)
        self.value(x + 110, y - 2, self.u(uid, "Count/Starts_Day"), decimals=0, size=13, colour=INK)
        self.text(x + 190, y, "last 60 min", size=11, colour=GREY)
        self.value(x + 270, y - 2, self.u(uid, "Count/Starts_60"), decimals=0, size=13, colour=INK)
        y += 26
        for i, (a, label) in enumerate((("Fault", "fault"), ("Lockout", "locked out"), ("Cannot_Deliver", "cannot deliver"),
                                        ("Brine_Low", "brine low"))):
            xx = x + (0, 80, 170, 280)[i]
            g.alarm_state(xx, y, self.u(uid, f"Alarms/{a}"), d=14)
            self.text(xx + 18, y, label, size=11, colour=INK2)

    def alarms(self, x0, y0, w, h):
        g = self.g
        self.card(x0, y0, w, h, "Plant alarms", "lamp: red = alarm, blinking = not acknowledged")
        rows = [(self.c("Alarms/HW_Alarm"), "hot water below 50 \xb0C 30 min"),
                (self.c("Alarms/HW_Warn"), "hot water below 55 \xb0C 60 min"),
                (self.c("Alarms/Dis_Failed"), "disinfection not completed"),
                (self.c("Alarms/Peak_Weak"), "peak heat long above bivalence")]
        for t in TANKS:
            for i, s in enumerate(t["sensors"], 1):
                rows.append((self.tk(t["id"], f"Alarms/Sensor{i}"), f"sensor {s}"))
        rows += [(self.c("Alarms/Sensor_Out"), "outdoor sensor"), (self.c("Alarms/Sensor_Sup"), "supply sensor"),
                 (self.e("Alarms/Meter"), "power reading")]
        for i, (name, label) in enumerate(rows):
            if i < 4:
                xx, yy = x0 + 16, y0 + 40 + i * 24
            else:
                j = i - 4
                xx, yy = x0 + 16 + (j % 3) * 120, y0 + 40 + 4 * 24 + 4 + (j // 3) * 22
            g.alarm_state(xx, yy, name, d=14)
            self.text(xx + 20, yy, label, size=11 if i >= 4 else 12, colour=INK2)


# --- the heat pump pop-up ---------------------------------------------------------------------------------------
class Popup(Page):
    """ONE pop-up for every heat pump. Bind names are the same in every copy, bound per unit folder: {U} = the unit
    folder, {C} = its copy folder (Ctl)."""

    def __init__(self):
        super().__init__("Popup", 580, 540)

    def h(self, sig, prog="HP"):
        return self.bind(f"{'H' if prog == 'HP' else 'S'}_{sig.replace('/', '_')}", f"{{U}}/{prog}/{sig}")

    def cc(self, sig):
        return self.bind(f"C_{sig.replace('/', '_')}", f"{{C}}/Ctl/{sig}")

    def bind(self, name, target):                    # targets hold {U} / {C}; checked with the first unit of Main
        t = target.replace("{U}", f"{B}/{MAIN}/Units/{HPS[0]['id']}").replace("{C}", f"{B}/{MAIN}")
        if not target.startswith("link:") and not signal_ok(t):
            raise SystemExit(f"Popup: bind {name}: {target} is not a public signal")
        if self.map.get(name, target) != target:
            raise SystemExit(f"Popup: bind {name} used for two targets")
        self.map[name] = target
        return name

    def build(self):
        g = self.g
        g.rect(0, 0, 580, 56, fill="#FFFFFF", stroke=EDGE)
        self.text(16, 8, "Heat pump", size=18, bold=True)
        no = self.h("Set/Unit_No")
        self.text_by(112, 8, no, [(i + 1, h["id"], INK) for i, h in enumerate(HPS)], size=18, default="")
        self.text_by(16, 34, no, [(i + 1, f"{h['kw']} kW ground-source unit, charge pump {h['pump']['m_min']}.."
                                          f"{h['pump']['m_max']} kg/s", GREY) for i, h in enumerate(HPS)],
                     size=11, bold=False)
        # lead / lag: Ctl's lead unit number against this unit's
        t = (f'<Text FontFamily="{FONT}" FontSize="15" FontWeight="Bold" HorizontalAlign="Right" Left="0" Stroke="{INK2}" '
             f'Top="0">-</Text>')
        g.multi(560, 12, 1, 20, {"A": self.cc("Stage/Lead"), "U": no, "L": self.cc("Stage/Lag")}, [t],
                f'var t=el("Text",0);if(Math.round(A)==Math.round(U)){{t.setAttribute("Content","LEAD");'
                f't.setAttribute("Stroke","{VAL}");}}else{{t.setAttribute("Content",L>=0.5?"LAG (called)":"LAG");'
                f't.setAttribute("Stroke","{INK2}");}}')
        # state
        self.card(8, 64, 276, 176, "State")
        self.text_by(24, 98, self.h("State/State"), HPSTATE, size=20, default="--")
        self.text_by(24, 126, self.h("Seq/Step"), STEP, size=12, default="-")
        g.lamp(24, 150, self.h("State/Avail"), d=14, on=OK_C)
        self.text(44, 150, "available", size=12, colour=INK2)
        g.lamp(130, 150, self.h("Seq/Comp"), d=14, on=OK_C)
        self.text(150, 150, "compressor", size=12, colour=INK2)
        for i, (sig, label) in enumerate((("Seq/Run_Left", "minimum run left"), ("Seq/Off_Left", "minimum off left"),
                                          ("Seq/BL_Left", "brine recovery left"))):
            y = 176 + i * 20
            self.text(24, y, label, size=11, colour=GREY)
            self.mmss(150, y - 1, self.h(sig), size=13, colour=INK)
            self.text(200, y, "min:s", size=11, colour=GREY)
        # now
        self.card(292, 64, 280, 176, "Now")
        x = 308
        self.text(x, 98, "heat", size=11, colour=GREY); self.text(x + 90, 98, "electric", size=11, colour=GREY)
        self.text(x + 180, 98, "COP now", size=11, colour=GREY)
        self.value(x, 112, self.h("Count/Q_Heat"), unit="kW", size=20, colour=INK)
        self.value(x + 90, 112, self.h("Inputs/P_El"), unit="kW", size=20, colour=INK)
        self.value(x + 180, 112, self.h("Count/COP_Now"), decimals=2, size=20, colour=VAL)
        for i, (label, a, b_) in enumerate((("brine in / out", "Inputs/T_Bi", "Inputs/T_Bo"),
                                            ("condenser in / out", "Inputs/T_Ci", "Inputs/T_Co"))):
            y = 146 + i * 22
            self.text(x, y, label, size=11, colour=GREY)
            self.value(x + 116, y - 2, self.h(a), unit="\xb0C", size=13, colour=INK)
            self.value(x + 186, y - 2, self.h(b_), unit="\xb0C", size=13, colour=INK)
        self.text(x, 190, "out set value", size=11, colour=GREY)
        self.value(x + 116, 188, self.h("Pump/Tco_Sp"), unit="\xb0C", size=13, colour=INK)
        self.text(x, 212, "charge flow", size=11, colour=GREY)
        self.value(x + 116, 210, self.h("Inputs/M_C"), decimals=2, unit="kg/s", size=13, colour=INK)
        # counters
        self.card(8, 248, 276, 176, "Counters")
        rows = (("run hours", "Count/Run_H", 1, "h"), ("starts total", "Count/Starts", 0, ""),
                ("starts today / 60 min", None, 0, ""), ("heat / electricity kWh", None, 0, ""),
                ("COP today", "Count/COP_Day", 2, ""), ("SPF since 1 Sep", "Count/SPF", 2, ""))
        for i, (label, sig, dec, unit) in enumerate(rows):
            y = 280 + i * 20
            self.text(24, y, label, size=11, colour=GREY)
            if sig:
                self.value(150, y - 2, self.h(sig), decimals=dec, unit=unit, size=13, colour=INK)
        self.value(150, 280 + 2 * 20 - 2, self.h("Count/Starts_Day"), decimals=0, size=13, colour=INK)
        self.value(200, 280 + 2 * 20 - 2, self.h("Count/Starts_60"), decimals=0, size=13, colour=INK)
        self.value(150, 280 + 3 * 20 - 2, self.h("Count/E_Heat"), decimals=0, size=13, colour=INK)
        self.value(200, 280 + 3 * 20 - 2, self.h("Count/E_El"), decimals=0, size=13, colour=INK)
        self.text(24, 280 + 6 * 20, "wear score (lead = lower)", size=11, colour=GREY)
        self.value(200, 280 + 6 * 20 - 2, self.h("Count/Score"), decimals=1, unit="h", size=13, colour=INK)
        # alarms
        self.card(292, 248, 280, 176, "Alarms")
        for i, (a, label) in enumerate((("Fault", "fault (unit stopped)"), ("Lockout", "locked out: 3 trips in 24 h"),
                                        ("Cannot_Deliver", "cannot deliver (> 57 \xb0C)"), ("Brine_Low", "brine out below -5 \xb0C"),
                                        ("No_Brine_Flow", "no brine flow proof"), ("No_Cond_Flow", "no condenser flow proof"),
                                        ("Start_Limit", "start limit (3 per 60 min)"),
                                        ("Sensor", "brine or condenser sensor bad"))):
            y = 278 + i * 18
            g.alarm_state(308, y, self.h(f"Alarms/{a}"), d=14)
            self.text(330, y, label, size=12, colour=INK)
        # commands
        self.card(8, 432, 564, 100, "Operation")
        self.text(24, 466, "enable", size=11, colour=GREY)
        en = self.h("Set/Enable")
        g.set_button(24, 482, 64, 32, en, 1, "On", OK_C)
        g.set_button(92, 482, 64, 32, en, 0, "Off", GREY)
        self.text(180, 466, "demand", size=11, colour=GREY)
        dm = self.h("Set/Dem_Mode")
        for i, (v, label) in enumerate(((0, "Auto"), (1, "Off"), (2, "On"))):
            g.set_button(180 + i * 68, 482, 64, 32, dm, v, label, VAL if v == 0 else WARN)
        self.text(400, 466, "after a lock-out", size=11, colour=GREY)
        self.command(400, 482, 156, 32, self.h("Set/Reset"), "Reset")


# --- the price and energy page ------------------------------------------------------------------------------------
class Prices(Page):
    X0, YT, YB = 80, 130, 380          # chart: left edge, top (40 c/kWh), bottom (0)
    PITCH, BW, PMAX = 31.0, 22, 40.0

    def build(self):
        self.header("Price, PV and energy", "48 h day-ahead prices with the class the controller's rule gives each "
                    "hour; peak guard; the plant against its baseline copy (price rule, PV use and guard off)")
        self.chart()
        self.cards()

    def chart(self):
        g = self.g
        self.card(8, 68, 1584, 420, "Prices, next 48 h", "bars from the slot of P00 (plant hour Start); "
                  "colour = class by the controller's rule (entry and exit), past hours faded")
        X0, YT, YB, PI, BW, PMAX = self.X0, self.YT, self.YB, self.PITCH, self.BW, self.PMAX
        for p in range(0, 41, 10):
            y = YB - (YB - YT) * p / PMAX
            g.line(X0 - 6, y, X0 + 48 * PI, y, "#E8EAED" if p else INK2, 1)
            self.text(X0 - 10, y - 7, str(p), size=11, colour=GREY, align="Right")
        self.text(24, YT - 22, "c/kWh", size=11, colour=GREY)
        names = {f"Q{j:02d}": self.pr(f"Arr/Q{j:02d}") for j in range(48)}
        names.update({"N": self.pr("Rank/Count_Eff"), "S": self.pr("Rank/Slot"), "G": self.pr("Set/Margin"),
                      "M": self.pr("Set/N_Min"), "H": self.pr("Rank/Start_Eff"), "W": self.pr("Rank/Cheap"),
                      "X": self.pr("Rank/Expensive"), "F": self.e("Set/Sur_From"), "T": self.e("Set/Sur_To"),
                      "C": self.e("Set/Coast_H")})
        W = 48 * PI
        items = []
        for j in range(48):                               # bands behind the bars: coast (blue), expected surplus (sun)
            items.append(f'<Rectangle Fill="None" Height="{YB - YT}" Left="{j * PI}" Stroke="None" Top="4" Width="{PI}"/>')
        for j in range(48):
            items.append(f'<Rectangle Fill="#DADCE0" Height="1" Left="{j * PI + (PI - BW) / 2}" Stroke="None" '
                         f'Top="{YB - YT + 4}" Width="{BW}"/>')
        for j in range(48):
            items.append(f'<Text FontFamily="{FONT}" FontSize="11" FontWeight="Normal" HorizontalAlign="Center" '
                         f'Left="{j * PI + PI / 2}" Stroke="{INK2}" Top="{YB - YT + 10}">-</Text>')
        for j in range(48):
            items.append(f'<Text FontFamily="{FONT}" FontSize="11" FontWeight="Bold" HorizontalAlign="Center" '
                         f'Left="{j * PI + PI / 2}" Stroke="{GREY}" Top="{YB - YT + 26}">-</Text>')
        items.append(f'<Line Stroke="{ALM}" StrokeWidth="2.5" X1="-10" X2="-10" Y1="-6" Y2="{YB - YT + 8}"/>')
        items.append(f'<Text FontFamily="{FONT}" FontSize="11" FontWeight="Bold" HorizontalAlign="Center" Left="-10" '
                     f'Stroke="{ALM}" Top="-20">now</Text>')
        qs = ",".join(f"Q{j:02d}" for j in range(48))
        js = (f'var Q=[{qs}];var n=Math.round(N),s=Math.round(S),nm=Math.round(M);var cls=[];'
              # the controller's rule per hour j >= now: known hours j..n-1, rank and mean of those; latch like Price.aut
              f'var ch=W>=0.5,ex=X>=0.5;for(var j=0;j<48;j++){{cls.push(-1);if(j<s||j>=n)continue;'
              f'var k=n-j,lt=0,gt=0,sm=0;for(var i=j;i<n;i++){{sm+=Q[i];if(Q[i]<Q[j])lt++;if(Q[i]>Q[j])gt++;}}'
              f'var mean=k>0?sm/k:0,kn=k>=nm;if(j>s){{if(!kn||lt>=k/3)ch=false;if(!kn||gt>=k/3)ex=false;'
              f'if(kn&&lt<k/4&&Q[j]<=mean-G)ch=true;if(kn&&gt<k/4&&Q[j]>=mean+G)ex=true;}}cls[j]=ch?1:(ex?2:0);}}'
              f'for(var j=0;j<48;j++){{var h=((Math.round(H)+j)%24+24)%24,bnd=el("Rectangle",j),col="None";'
              f'if(F>=0&&h>=F&&h<T)col="{SUN_T}";else if(F>=0&&h>=F-C&&h<F)col="{COAST_T}";bnd.setAttribute("Fill",col);'
              f'var b=el("Rectangle",48+j),q=Q[j],hh=Math.max(1,Math.min({PMAX},Math.max(0,q))*{(YB - YT) / PMAX});'
              f'b.setAttribute("Height",hh);b.setAttribute("Top",{YB - YT + 4}-hh);'
              f'var bc=j>=n?"#E8EAED":(j<s?"#DADCE0":(cls[j]==1?"{CHEAP_C}":(cls[j]==2?"{EXP_C}":"{NORM_C}")));'
              f'b.setAttribute("Fill",bc);var tv=el("Text",j);tv.setAttribute("Content",j<n?Math.round(q)+"":"");'
              f'tv.setAttribute("Stroke",j<s?"#9AA0A6":"{INK2}");el("Text",48+j).setAttribute("Content",(h<10?"0":"")+h);}}'
              f'var l=el("Line",0),tx=el("Text",96),x=(s+0.5)*{PI};if(s<0||s>47)x=-10;'
              f'l.setAttribute("X1",x);l.setAttribute("X2",x);tx.setAttribute("Left",x);')
        g.multi(X0, YT - 4, W, YB - YT + 44, names, items, js,
                init={"N": 0, "S": -1, "G": 3, "M": 12, "H": 0, "F": -1, "T": -1, "C": 2})
        self.text(X0 - 10, YB + 10, "c/kWh", size=11, colour=GREY, align="Right")
        self.text(X0 - 10, YB + 26, "hour", size=11, colour=GREY, align="Right")
        # legend
        lx, ly = X0, YB + 52
        for col, label in ((CHEAP_C, "cheap: over-charge planned"), (EXP_C, "expensive: lean charging"),
                           (NORM_C, "normal"), ("#DADCE0", "past"), ("#E8EAED", "no price yet")):
            g.rect(lx, ly, 14, 14, fill=col, stroke="None")
            self.text(lx + 20, ly + 1, label, size=11, colour=INK2)
            lx += 30 + 7 * len(label)
        for col, label in ((COAST_T, "coast before the sun"), (SUN_T, "expected PV surplus")):
            g.rect(lx, ly, 14, 14, fill=col, stroke=EDGE)
            self.text(lx + 20, ly + 1, label, size=11, colour=INK2)
            lx += 30 + 7 * len(label)

    def cards(self):
        g = self.g
        y0, h1 = 496, 196
        # mode now
        x = 8; self.card(x, y0, 384, h1, "Now")
        self.text_by(x + 16, y0 + 40, self.e("Mode/Mode"), MODE, size=17, default="-")
        self.kv(x + 16, y0 + 72, "price now", self.pr("Now/P_Now"), unit="c/kWh", w=90, size=15)
        self.kv(x + 16, y0 + 96, "mean, known hours", self.pr("Rank/Mean"), unit="c/kWh", w=120, size=13, colour=INK)
        self.kv(x + 16, y0 + 118, "known hours", self.pr("Rank/N_Known"), decimals=0, w=120, size=13, colour=INK)
        self.text_by(x + 250, y0 + 74, self.pr("Rank/Class"), CLASS, size=14, default="-")
        for i, (sig, label, on) in enumerate((("Mode/Guard_Left", "supply guard left expensive mode", WARN),
                                              ("PV/Coast", "coast before the sun", VAL))):
            yy = y0 + 144 + i * 22
            g.lamp(x + 16, yy, self.e(sig), d=14, on=on)
            self.text(x + 36, yy, label, size=12, colour=INK2)
        # PV and meter
        x = 400; self.card(x, y0, 384, h1, "PV and meter", "+ import, - export")
        self.text(x + 16, y0 + 40, "PV", size=11, colour=GREY); self.text(x + 130, y0 + 40, "meter", size=11, colour=GREY)
        self.text(x + 250, y0 + 40, "base load", size=11, colour=GREY)
        self.value(x + 16, y0 + 54, self.s("PV/P_PV"), unit="kW", size=22, colour="#B06000")
        self.value(x + 130, y0 + 54, self.e("Meter/P_Meter"), unit="kW", size=22, colour=INK)
        self.value(x + 250, y0 + 54, self.s("PV/P_Base"), unit="kW", size=22, colour=INK)
        self.kv(x + 16, y0 + 96, "import today", self.e("KPI/E_Imp_Day"), decimals=1, unit="kWh", w=100, size=13, colour=INK)
        self.kv(x + 16, y0 + 118, "export today", self.e("KPI/E_Exp_Day"), decimals=1, unit="kWh", w=100, size=13, colour=INK)
        for i, (sig, label) in enumerate((("PV/PV_Run", "PV run (lead on the surplus)"), ("PV/PV_Run2", "second unit on the surplus"))):
            yy = y0 + 144 + i * 22
            g.lamp(x + 16, yy, self.e(sig), d=14, on="#F9AB00")
            self.text(x + 36, yy, label, size=12, colour=INK2)
        # peak guard
        x = 792; self.card(x, y0, 400, h1, "Peak guard", "energy of the clock hour")
        self.value(x + 16, y0 + 40, self.e("Meter/E_Hour"), unit="kWh", size=22, colour=INK)
        self.text(x + 140, y0 + 48, "of", size=11, colour=GREY)
        self.value(x + 160, y0 + 44, self.e("Set/Lim_kWh"), decimals=0, unit="kWh", size=15, colour=INK2)
        g.bar_scaled(x + 16, y0 + 74, self.e("Meter/E_Hour"), self.e("Set/Lim_kWh"), w=368, h=14, colour=VAL)
        self.kv(x + 16, y0 + 98, "hour left", self.e("Meter/T_Left"), decimals=0, unit="s", w=70, size=13, colour=INK)
        self.kv(x + 200, y0 + 98, "last hour", self.e("Meter/E_Last_Hour"), unit="kWh", w=70, size=13, colour=INK)
        self.kv(x + 16, y0 + 120, "exceptions", self.e("Guard/Exc_Count"), decimals=0, w=70, size=13, colour=INK)
        self.kv(x + 200, y0 + 120, "violations", self.e("Guard/Viol_Count"), decimals=0, w=70, size=13, colour=INK)
        for i, (sig, label) in enumerate((("Guard/Shed", "shedding"), ("Guard/Blk_Lag", "lag blocked"),
                                          ("Guard/Blk_Peak", "peak blocked"), ("Guard/Blk_Imm", "immersion blocked"))):
            xx, yy = x + 16 + (i % 2) * 184, y0 + 146 + (i // 2) * 22
            g.lamp(xx, yy, self.e(sig), d=14, on=WARN)
            self.text(xx + 20, yy, label, size=12, colour=INK2)
        # heat by source today: one stacked bar
        x = 1200; self.card(x, y0, 392, h1, "Heat today by source")
        names = {"A": self.e("KPI/Q_HP_Day"), "P": self.e("KPI/Q_Peak_Day"), "I": self.e("KPI/Q_Imm_Day")}
        bw = 360
        items = [f'<Rectangle Fill="#F1F3F4" Height="26" Left="0" Stroke="{EDGE}" StrokeWidth="1" Top="0" Width="{bw}"/>',
                 f'<Rectangle Fill="{OK_C}" Height="26" Left="0" Stroke="None" Top="0" Width="0"/>',
                 f'<Rectangle Fill="{ALM}" Height="26" Left="0" Stroke="None" Top="0" Width="0"/>',
                 f'<Rectangle Fill="#F9AB00" Height="26" Left="0" Stroke="None" Top="0" Width="0"/>']
        g.multi(x + 16, y0 + 44, bw, 26, names, items,
                f'var t=A+P+I;if(t<=0)t=1;var a=A/t*{bw},p=P/t*{bw},i=I/t*{bw};var r=el("Rectangle",1);'
                f'r.setAttribute("Width",a);r=el("Rectangle",2);r.setAttribute("Left",a);r.setAttribute("Width",p);'
                f'r=el("Rectangle",3);r.setAttribute("Left",a+p);r.setAttribute("Width",i);')
        for i, (k, col, label) in enumerate((("KPI/Q_HP_Day", OK_C, "heat pumps"), ("KPI/Q_Peak_Day", ALM, "peak boiler"),
                                             ("KPI/Q_Imm_Day", "#F9AB00", "immersion"))):
            yy = y0 + 84 + i * 22
            g.rect(x + 16, yy + 1, 12, 12, fill=col, stroke="None")
            self.text(x + 34, yy, label, size=12, colour=INK2)
            self.value(x + 200, yy - 1, self.e(k), decimals=0, unit="kWh", size=13, colour=INK, align="Right")
        self.kv(x + 16, y0 + 152, "electric share of heat", self.e("KPI/Elec_Heat_Pct"), decimals=0, unit="%", w=150,
                size=13, colour=INK)
        self.kv(x + 16, y0 + 172, "brine in, day mean", self.e("KPI/T_Bi_Mean"), unit="\xb0C", w=150, size=13, colour=INK)
        # the plant against its baseline copy
        y1, h2 = y0 + h1 + 8, 892 - (y0 + h1 + 8)
        x = 8; self.card(x, y1, 776, h2, "Against the baseline", "same building and weather; price rule, PV use, guard off")
        base = COPIES[1] if len(COPIES) > 1 else None
        cols = (x + 290, x + 430, x + 570)
        self.text(cols[0], y1 + 38, "plant", size=12, bold=True, colour=INK2, align="Right")
        if base:
            self.text(cols[1], y1 + 38, "baseline", size=12, bold=True, colour=INK2, align="Right")
        for i, (label, sig, dec, unit) in enumerate((("cost today", "KPI/Cost_Day", 2, "EUR"),
                                                     ("cost yesterday", "KPI/Cost_Yest", 2, "EUR"),
                                                     ("electricity 17-20 h", "KPI/E_17_20", 1, "kWh"),
                                                     ("import today", "KPI/E_Imp_Day", 1, "kWh"),
                                                     ("export today", "KPI/E_Exp_Day", 1, "kWh"),
                                                     ("COP of the plant today", "KPI/COP_Plant_Day", 2, ""))):
            yy = y1 + 60 + i * 20
            self.text(x + 16, yy + 1, label, size=12, colour=INK2)
            self.value(cols[0], yy, self.e(sig), decimals=dec, unit=unit, size=13, colour=INK, align="Right")
            if base:
                self.value(cols[1], yy, self.e(sig, base), decimals=dec, unit=unit, size=13, colour=GREY, align="Right")
        self.text(cols[2] - 20, y1 + 38, "saving", size=12, bold=True, colour=INK2)
        self.script_text(cols[2] - 20, y1 + 56, self.e("KPI/Saving_Pct"),
                         f't.setAttribute("Content",v.toFixed(1)+" %");t.setAttribute("Stroke",v>=0?"{OK_C}":"{WARN}");',
                         size=28, colour=OK_C)
        self.text(cols[2] - 20, y1 + 92, "of today's cost", size=11, colour=GREY)
        # heat pumps: COP, SPF, starts
        x = 792; self.card(x, y1, 800, h2, "Heat pumps")
        hdr = (("COP now", 2), ("COP today", 2), ("SPF since 1 Sep", 2), ("starts today", 0), ("run hours", 0), ("heat kWh", 0))
        sigs = ("Count/COP_Now", "Count/COP_Day", "Count/SPF", "Count/Starts_Day", "Count/Run_H", "Count/E_Heat")
        for j, (label, _d) in enumerate(hdr):
            self.text(x + 200 + j * 100, y1 + 38, label, size=11, bold=True, colour=GREY, align="Right")
        for i, h in enumerate(HPS):
            yy = y1 + 62 + i * 26
            self.text(x + 16, yy, h["id"], size=14, bold=True)
            self.text_by(x + 70, yy + 1, self.u(h["id"], "State/State"), HPSTATE, size=11, default="-")
            for j, (sig, (_l, dec)) in enumerate(zip(sigs, hdr)):
                self.value(x + 200 + j * 100, yy, self.u(h["id"], sig), decimals=dec, size=14, colour=INK, align="Right")


# --- output -------------------------------------------------------------------------------------------------------
def offline_samples(pg, b, unit=None, cp=MAIN):
    out = {}
    for name, target in pg.map.items():
        if target.startswith("link:"):
            continue
        t = target.replace("{U}", f"{B}/{cp}/Units/{unit}").replace("{C}", f"{B}/{cp}")
        try:
            out[name] = b.get(t[len(SRV) + 1:])
        except KeyError:
            pass
    return out


def alarm_samples(pg, b, unit=None, cp=MAIN):
    """Alarm blocks are not signals of autsim: their state from the condition they watch (1 = alarm)."""
    out = {}
    for name, target in pg.map.items():
        if "/Alarms/" not in target:
            continue
        a = target.rsplit("/", 1)[1]
        if a not in ALARM_COND:
            continue
        base = target.replace("{U}", f"{B}/{cp}/Units/{unit}").replace("{C}", f"{B}/{cp}")
        base = base.split("/Alarms/")[0][len(SRV) + 1:]
        try:
            out[name] = 1 if b.get(f"{base}/{ALARM_COND[a]}") >= 0.5 else 0
        except KeyError:
            pass
    return out


def previews(pages):
    import importlib.util
    from tgml_live_preview import preview
    spec = importlib.util.spec_from_file_location("hp_test", os.path.join(HERE, "test.py"))
    ht = importlib.util.module_from_spec(spec); spec.loader.exec_module(ht)
    out = []
    o, p, pp = pages["Overview"], pages["Prices"], pages["Popup"]

    def shot(pg, png, b, unit=None):
        preview(os.path.join(HERE, f"{pg.name}.tgml"), {**offline_samples(pg, b, unit), **alarm_samples(pg, b, unit)},
                os.path.join(HERE, png)); out.append(png)

    def until_hour(t, hf):
        t.b.run(max(1, (hf * 3600 - t.b.get(f"{F}/Site/Clock/Tod")) / 10))

    # 1: test 13's price day (0..+4 degC, test prices, both copies): a cheap night hour, then an expensive evening
    t = ht.T("HMI13", ("Main", "Base")); t.stage(base=0, sine=(2, 2), energy=True, tank_a=(38, 33))
    t.set({f"{F}/Price/Set/Test": 1})
    until_hour(t, 3.5)
    shot(o, "Overview_preview_cheap.png", t.b); shot(p, "Prices_preview_cheap.png", t.b)
    shot(pp, f"Popup_preview_{HPS[0]['id']}.png", t.b, HPS[0]["id"])
    until_hour(t, 18.5)
    shot(o, "Overview_preview_expensive.png", t.b); shot(p, "Prices_preview_expensive.png", t.b)
    shot(pp, f"Popup_preview_{HPS[1]['id']}.png", t.b, HPS[1]["id"])
    # 2: test 14's spring day with PV and the surplus window 09-17: noon
    t = ht.T("HMI14", ("Main", "Base")); t.stage(base=0, tout=5, energy=True, pv=True, tank_a=(36, 32))
    t.set({**{f"{F}/Price/Set/P{j:02d}": 10 for j in range(48)}, f"{F}/Price/Set/Start": 0,
           f"{F}/Price/Set/Count": 48, f"{F}/Price/Set/Test": 0, f"{F}/{MAIN}/Energy/Set/Sur_From": 9,
           f"{F}/{MAIN}/Energy/Set/Sur_To": 17})
    until_hour(t, 12.5)
    shot(p, "Prices_preview_pv.png", t.b)
    # 3: a cold morning, then HP02 faults and sensor B2 fails (tests 10, 11)
    t = ht.T("HMI10"); t.stage(base=6 * 3600, tout=-10, tank_a=(45, 40))
    until_hour(t, 7.5)
    t.set({f"{F}/{MAIN}/Units/{HPS[1]['id']}/Sim/Set/Fault": 1, f"{F}/{MAIN}/Model/Set/B2_Fail": 1})
    until_hour(t, 7.7)
    shot(o, "Overview_preview_fault.png", t.b)
    shot(pp, f"Popup_preview_{HPS[1]['id']}_fault.png", t.b, HPS[1]["id"])
    return out


def main():
    pages = {}
    o = Overview("Overview", 1600, 900); o.build(); pages["Overview"] = o
    p = Prices("Prices", 1600, 900); p.build(); pages["Prices"] = p
    u = Popup(); u.build(); pages["Popup"] = u
    binds = []
    for name, pg in pages.items():
        pg.g.save(os.path.join(HERE, f"{name}.tgml"))
        if name == "Popup":
            continue
        for bn, tgt in pg.map.items():
            binds.append([f"{F}/{name}", bn, tgt[5:] + "/" if tgt.startswith("link:") else tgt])
    for cp in COPIES:
        for h in HPS:
            base = f"{B}/{cp}/Units/{h['id']}"
            for bn, tgt in u.map.items():
                binds.append([f"{F}/{cp}/Units/{h['id']}/Popup", bn, tgt.replace("{U}", base).replace("{C}", f"{B}/{cp}")])
    json.dump(binds, open(os.path.join(HERE, "hmi_binds.json"), "w"), indent=0)
    print(", ".join(f"{n}.tgml {len(pg.map)} binds" for n, pg in pages.items()) +
          f"; hmi_binds.json {len(binds)} (pop-up x {len(COPIES) * len(HPS)})")
    if "--no-preview" not in sys.argv:
        print("previews: " + ", ".join(previews(pages)))


if __name__ == "__main__":
    main()
