#!/usr/bin/env python3
"""make_hmi.py - the floor plan page and the shared room pop-up of the conference room floor (EBO 7.1 graphics).

    Plan.tgml          graphic /Server 1/Floor1/Plan: the drawn floor, every room coloured by its comfort state,
                       occupancy, forced mode, interlock, sensor fault, rogue zone and alarm marked, the supply air
                       duct with a branch and a VAV damper per room (air marks run while air flows), the floor card.
    Popup.tgml         ONE room pop-up, loaded into every room folder as /Server 1/Floor1/<room>/Popup; its bind
                       names are the same in every copy and are bound relative to that room folder. So every room
                       has its OWN pop-up object whose bindings point into that room only; there is no "selected
                       room" value anywhere, and two operators with different rooms open cannot write into each
                       other's room (no selection, nothing to steer).
    plan_binds.json    bind name -> absolute target; "link:<path>" = a Link (bound to an object, not a value).
    popup_binds.json   bind name -> target relative to the room folder; "link:<path>" as above.
    Plan_preview.png, Popup_preview.png, Popup_preview_CR106.png   rendered with sample values (tgml_live_preview.py)

    python3 make_hmi.py [--no-preview]

Every bound signal is checked against room_io.json / floor_io.json (and the alarm blocks Alm_* of make_room.py);
an unknown one stops the script. Notes: HMI_NOTES.md.
"""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "scripts"))
from tgml import Graphic                                                                    # noqa: E402

CFG = json.load(open(os.path.join(HERE, "rooms.json")))
ROOM_IO = json.load(open(os.path.join(HERE, "room_io.json")))
FLOOR_IO = json.load(open(os.path.join(HERE, "floor_io.json")))
# alarm blocks are public but left out of room_io.json (make_room.py, public()): take their names from the source
ALARMS = re.findall(r'\("(Alm_\w+)", \w+, "([^"]+)"', open(os.path.join(HERE, "make_room.py")).read())
SIGNALS = {"Room": set(ROOM_IO["Room"]) | {f"Alarms/{a}" for a, _ in ALARMS}, "Sim": set(ROOM_IO["RoomSim"]),
           "Floor": set(FLOOR_IO)}
SRV, FL = CFG["server"], CFG["floor"]
AHU = CFG["ahu"]
DEG = "\xb0C"

# --- palette: dark text on light fills, nothing under 11 px --------------------------------------------------------
BG = "#EEF0F3"; CARD = "#FFFFFF"; EDGE = "#C9CED6"; INK = "#1F2329"; INK2 = "#3C4043"; GREY = "#5F6368"
VAL = "#0B57D0"; OK_C = "#1E6B34"; ALM = "#D93025"; AMBER_INK = "#9A4A00"
COLD_F, OK_F, WARM_F, FAULT_F, NONE_F = "#CFE0FA", "#D5EFDB", "#FCDDC6", "#DADCE0", "#F1F3F4"
DUCT_F, DUCT_E, AIR = "#DCE9FB", "#7BA7E0", "#2F6DB5"
CHIPS = [("Ovr_Active", "forced", "#FBBC04", INK), ("Interlock", "interlock", "#6A1B9A", "#FFFFFF"),
         ("Rogue", "rogue", "#5D4037", "#FFFFFF"), ("Any_Alarm", "ALARM", ALM, "#FFFFFF"),
         ("Valve_Manual", "manual", "#E37400", "#FFFFFF")]          # one mark per cause, each its own chip
CHIP_MOD = {"Rogue": "Alarms", "Any_Alarm": "Alarms"}
CHIP_TEXT = {"Ovr_Active": "mode override in force", "Interlock": "cooling held back",
             "Rogue": "left out of the reset", "Valve_Manual": "a valve in manual"}
MODES = [(1, "occupied", OK_C), (2, "standby", INK2), (3, "unoccupied", INK2)]


class Binds:
    """Bind names of one graphic and their targets; every target is checked against the program's public signals."""

    def __init__(self):
        self.map = {}

    def add(self, name, target, prog=None, sig=None):
        if prog and sig not in SIGNALS[prog]:
            raise SystemExit(f"unknown signal {prog}:{sig} (bind {name}) - not in room_io.json / floor_io.json")
        if self.map.get(name, target) != target:
            raise SystemExit(f"bind {name} used for two targets: {self.map[name]} / {target}")
        self.map[name] = target
        return name


# =====================================================================================================================
# floor plan page
# =====================================================================================================================
W, H = 1100, 848
DUCT_N, DUCT_S, RISER = 334, 560, 178                      # north / south duct top, riser left (plan coordinates)


class Plan:
    def __init__(self):
        self.g = Graphic(W, H, background=BG)
        self.b = Binds()

    # bind helpers ----------------------------------------------------------------------------------------------
    def r(self, room, sig):
        return self.b.add(f"{room}_{sig.split('/')[-1]}", f"{SRV}/{FL}/{room}/Room/{sig}", "Room", sig)

    def f(self, sig):
        return self.b.add(f"FL_{sig.split('/')[-1]}", f"{SRV}/{FL}/Floor/{sig}", "Floor", sig)

    def ahu_te2(self):
        return self.b.add(f"{AHU['folder']}_TE2", f"{SRV}/{AHU['folder']}/{AHU['program']}/{AHU['t_sup']}")

    def t(self, x, y, s, size=12, bold=False, colour=INK, align="Left"):
        self.g.text(x, y, s, size=size, bold=bold, colour=colour, align=align)

    def card(self, x, y, w, h, title=None):
        self.g.rect(x, y, w, h, fill=CARD, stroke=EDGE, radius=8)
        if title:
            self.t(x + 16, y + 10, title, size=15, bold=True)

    # page --------------------------------------------------------------------------------------------------------
    def build(self):
        g = self.g
        self.header()
        self.card(8, 72, 736, 768, "Floor plan")
        BX0, BY0, BX1, BY1 = 24, 120, 728, 792
        g.rect(BX0, BY0, BX1 - BX0, BY1 - BY0, fill="#E6E8EC", stroke=INK, sw=3)          # corridors = the floor
        g.rect(204, 356, 344, 200, fill="#D3D7DC", stroke=GREY, sw=1.5)                     # core
        g.rect(214, 366, 84, 54, fill="None", stroke=GREY)
        for i in range(1, 7):
            g.line(214 + 12 * i, 366, 214 + 12 * i, 420, GREY, 1)                           # stairs
        g.rect(470, 366, 68, 54, fill="None", stroke=GREY)                                  # lifts
        g.line(470, 366, 538, 420, GREY, 1); g.line(470, 420, 538, 366, GREY, 1)
        self.t(376, 440, "core", size=13, bold=True, colour=INK2, align="Center")
        self.t(376, 460, "stairs, lifts, WC, shafts", size=11, colour=INK2, align="Center")
        g.rect(588, 356, 140, 200, fill="#F5F0E6", stroke=GREY, sw=1.5)                     # lounge, no room control
        self.t(658, 448, "lounge", size=12, colour=INK2, align="Center")
        # supply air duct from the AHU: in at the west wall, north corridor, riser in the west corridor, south corridor
        run = self.f("Reset/AHU_Run")
        g.rect(16, DUCT_N, 712, 12, fill=DUCT_F, stroke=DUCT_E)
        g.rect(RISER, DUCT_N + 12, 12, DUCT_S - DUCT_N - 12, fill=DUCT_F, stroke=DUCT_E)
        g.rect(RISER, DUCT_S, 550, 12, fill=DUCT_F, stroke=DUCT_E)
        g.flow(17, DUCT_N + 4, 710, run, colour=AIR, seconds=2.0, thick=4)
        g.flow(RISER + 4, DUCT_N + 12, DUCT_S - DUCT_N - 12, run, vertical=True, colour=AIR, seconds=2.0, thick=4)
        g.flow(RISER + 12, DUCT_S + 4, 538, run, colour=AIR, seconds=2.0, thick=4)
        g.polygon([(4, DUCT_N - 1), (4, DUCT_N + 13), (15, DUCT_N + 6)], fill=AIR, stroke=AIR)
        self.t(28, 319, f"supply air from {AHU['folder']}", size=11, colour=INK2)
        self.t(432, 319, "corridor", size=11, colour=INK2, align="Center")
        self.t(600, 578, "corridor", size=11, colour=INK2, align="Center")
        for r in CFG["rooms"]:
            self.room(r)
        self.floor_card()

    def header(self):
        g = self.g
        self.card(8, 8, 1084, 56)
        self.t(24, 24, CFG["title"].replace("  ", " "), size=17, bold=True)
        self.t(262, 27, "Building schedule", size=12, colour=INK2)
        g.state(370, 26, self.f("Sched/Sched_Eff"), "in use", "closed", size=13, on=OK_C, off=INK2)
        self.t(452, 27, "Outdoor (model)", size=12, colour=INK2)
        ot = self.f("Env/OT")
        g.value(552, 25, ot, 1, DEG, size=14)
        g.step_button(616, 22, ot, -5, "-5", w=32, h=24, lo=-40, hi=40)
        g.step_button(652, 22, ot, 5, "+5", w=32, h=24, lo=-40, hi=40)
        self.t(710, 27, f"Supply air {AHU['folder']}", size=12, colour=INK2)
        g.value(826, 25, self.ahu_te2(), 1, DEG, size=14)
        self.t(900, 27, f"{AHU['folder']}", size=12, colour=INK2)
        g.state(950, 26, self.f("Reset/AHU_Run"), "running", "stopped", size=13, on=OK_C, off=INK2)

    def room(self, r):
        g, n = self.g, r["name"]
        x, y, w, h = r["plan"]
        wide = w >= 200
        # fill by comfort; grey while the temperature sensor is faulted (comfort is then computed from a bad value)
        g.multi(x + 2, y + 2, w - 4, h - 4, {"C": self.r(n, "Ctrl/Comfort"), "B": self.r(n, "Ctrl/T_Bad")},
                [f'<Rectangle Fill="{NONE_F}" Height="{h - 4}" Left="0" Stroke="{GREY}" StrokeWidth="1" Top="0" '
                 f'Width="{w - 4}"/>'],
                f'el("Rectangle",0).setAttribute("Fill",B>=0.5?"{FAULT_F}":(C<0.5?"{COLD_F}":(C>1.5?"{WARM_F}":"{OK_F}")));',
                init={"C": -1})
        g.outline_by(x + 6, y + 6, w - 12, h - 12, self.r(n, "Ctrl/Occ"), "#1E8E3E", sw=3)
        g.outline_by(x + 3, y + 3, w - 6, h - 6, self.r(n, "Alarms/Any_Alarm"), ALM, sw=3)
        self.branch(r)
        # name (click: the room's pop-up), label, person
        g.link(x + 10, y + 10, 60, 22, self.b.add(f"{n}_POP", f"link:{SRV}/{FL}/{n}/Popup"), n,
               command="OpenInNewWindow", size=13)
        if wide:
            self.t(x + 78, y + 13, r["label"], size=13, bold=True)
        self.person(x + w - 44, y + 10, self.r(n, "Ctrl/Occ"))
        # values; a faulted sensor shows "fault", never a number
        g.value_or_fault(x + 10, y + 38, self.r(n, "Inputs/T"), self.r(n, "Ctrl/T_Bad"), 1, DEG, size=20, w=110)
        g.value_or_fault(x + 10, y + 66, self.r(n, "Inputs/CO2"), self.r(n, "Ctrl/CO2_Bad"), 0, "ppm", size=13,
                         colour=INK, w=90)
        rh = (x + 112, y + 66) if wide else (x + 10, y + 84)
        g.value_or_fault(*rh, self.r(n, "Inputs/RH"), self.r(n, "Ctrl/RH_Bad"), 0, "%RH", size=13, colour=INK, w=70)
        g.text_by(x + 10, y + (86 if wide else 104), self.r(n, "Ctrl/Mode"), MODES, size=12, default="")
        if wide:
            self.t(x + 112, y + 87, "air", size=11, colour=INK2)
            g.value(x + 134, y + 86, self.r(n, "Inputs/Flow"), 0, "L/s", size=12, colour=INK)
            bw = w - 62
            self.t(x + 10, y + 103, "flow", size=11, colour=INK2)
            g.bar_scaled(x + 44, y + 105, self.r(n, "Inputs/Flow"), self.r(n, "Set/Q_Max"), w=bw, h=8,
                         mark=self.r(n, "Air/VAV_Cmd"))
            self.t(x + 10, y + 117, "heat", size=11, colour=INK2)
            g.bar(x + 44, y + 119, self.r(n, "Ctrl/HV_Cmd"), w=bw, h=8, colour="#D9534F")
            self.t(x + 10, y + 131, "cool", size=11, colour=INK2)
            g.bar(x + 44, y + 133, self.r(n, "Ctrl/CV_Cmd"), w=bw, h=8, colour="#3B82D6")
        else:
            self.t(x + 10, y + 124, r["label"], size=13, bold=True)
        # marks: forced mode, interlock acting, rogue zone, alarm
        # wide cards: three chips a row; narrow ones two a row, three rows (the third under the mode text)
        cols = 3 if wide else 2
        rows = -(-len(CHIPS) // cols)
        for i, (sig, word, fill, ink) in enumerate(CHIPS):
            col, row = i % cols, i // cols
            g.chip(x + 10 + (0, 52, 116)[col], y + h - 6 - 23 * (rows - row), 48 if col == 0 else 60, 20,
                   self.r(n, f"{CHIP_MOD.get(sig, 'Ctrl')}/{sig}"), word, fill=fill, ink=ink)

    def person(self, x, y, b):
        """Head and shoulders, green while the room is occupied."""
        on, off = "#1E8E3E", "#FFFFFF"
        self.g.items.append(f'<Ellipse Fill="{off}" Height="9" Left="{x + 4}" Stroke="{INK2}" StrokeWidth="1.2" Top="{y}" '
                            f'Width="9">{self.g._fill_bind(b, on, off)}</Ellipse>')
        self.g.polygon([(x, y + 22), (x + 2, y + 13), (x + 15, y + 13), (x + 17, y + 22)], fill=off, stroke=INK2, sw=1.2,
                       bind=b, on=on, off=off)

    def branch(self, r):
        """The room's branch from the duct, its VAV damper (blade by the damper position) and the diffuser strip
        along the room's right side; marks run toward the room while it has airflow (Flow 1 L/s or more)."""
        g, n = self.g, r["name"]
        x, y, w, h = r["plan"]
        flow, dmp = self.r(n, "Inputs/Flow"), self.r(n, "Inputs/Damper")
        dx = x + w - 15
        if y + h <= DUCT_N:                                   # north rooms: up from the north duct
            g.rect(dx, y + 42, 10, DUCT_N - y - 42, fill=DUCT_F, stroke=DUCT_E)
            g.flow(dx + 3, y + 42, -(DUCT_N - y - 42), flow, vertical=True, colour=AIR, seconds=3.0, thick=4)
            g.damper(dx + 5, 325, dmp, r=6, flow="v")
            tx, ty = (dx + 18, 318) if dx + 60 < 728 else (dx - 34, 318)
        elif y >= DUCT_S + 12:                                # south rooms: down from the south duct
            g.rect(dx, DUCT_S + 12, 10, y + h - 10 - DUCT_S - 12, fill=DUCT_F, stroke=DUCT_E)
            g.flow(dx + 3, DUCT_S + 12, y + h - 10 - DUCT_S - 12, flow, vertical=True, colour=AIR, seconds=3.0, thick=4)
            g.damper(dx + 5, 584, dmp, r=6, flow="v")
            tx, ty = (dx + 18, 577) if dx + 60 < 728 else (dx - 34, 577)
        else:                                                 # beside the riser: a branch across to it
            by = y + h // 2
            g.rect(dx, y + 42, 10, h - 52, fill=DUCT_F, stroke=DUCT_E)
            g.flow(dx + 3, y + 42, h - 52, flow, vertical=True, colour=AIR, seconds=3.0, thick=4)
            g.rect(dx + 10, by - 5, RISER - dx - 10, 10, fill=DUCT_F, stroke=DUCT_E)
            g.flow(dx + 10, by - 2, -(RISER - dx - 10), flow, colour=AIR, seconds=3.0, thick=4)
            g.damper(dx + 21, by, dmp, r=6, flow="h")
            tx = None                                          # the west corridor is too narrow for the number
        if tx is not None:
            g.value(tx, ty, dmp, 0, "%", size=11, colour=INK, bold=False)

    def floor_card(self):
        g = self.g
        SX, SW = 752, 340
        self.card(SX, 72, SW, 768, f"{FL.replace('Floor', 'Floor ')}")
        x0 = SX + 16
        for xx, s in ((SX + 112, "average"), (SX + 196, "lowest"), (SX + 268, "highest")):
            self.t(xx, 106, s, size=11, colour=INK2)
        nr = self.f("Agg/N_Rooms")
        y = 124
        for q, lab, dec, unit in (("T", "Temperature", 1, DEG), ("CO2", "CO2", 0, "ppm"), ("RH", "Humidity", 0, "%RH")):
            self.t(x0, y + 1, lab, size=12)
            n_q = self.f(f"Agg/N_{q}")
            for xx, k in ((SX + 112, "Avg"), (SX + 196, "Min"), (SX + 268, "Max")):
                self.agg_value(xx, y, self.f(f"Agg/{q}_{k}"), n_q, dec, unit)
            self.of_rooms(x0, y + 19, n_q, nr, "counted: {N} of {M} rooms (good sensor)")
            y += 42
        g.line(x0, y, SX + SW - 16, y, EDGE, 1)
        y += 10
        rows = [("Occupied rooms", lambda yy: self.of_rooms(SX + 200, yy, self.f("Agg/Occupied"), nr, "{N} of {M}", size=13,
                                                             bold=True, warn=False)),
                ("Rooms in alarm", lambda yy: self.count(SX + 200, yy, self.f("Agg/In_Alarm"))),
                ("Total airflow", lambda yy: g.value(SX + 200, yy, self.f("Agg/Flow_Total"), 0, "L/s", size=13)),
                ("Total airflow set", lambda yy: g.value(SX + 200, yy, self.f("Agg/Flow_SP_Total"), 0, "L/s", size=13)),
                (f"{AHU['folder']} supply air", lambda yy: g.value(SX + 200, yy, self.ahu_te2(), 1, DEG, size=13)),
                ("AHU run request", lambda yy: g.state(SX + 200, yy, self.f("Sched/AHU_Request"), "requested", "none",
                                                       size=13, on=OK_C, off=INK2)),
                ("After hours", lambda yy: g.state(SX + 200, yy, self.f("Sched/After_Hours"), "YES, room in use", "no",
                                                   size=13, on=AMBER_INK, off=INK2))]
        for lab, fn in rows:
            self.t(x0, y + 1, lab, size=12); fn(y); y += 21
        g.line(x0, y + 2, SX + SW - 16, y + 2, EDGE, 1)
        y += 12
        self.t(x0, y, "Duct pressure reset", size=13, bold=True); y += 24
        rows = [("Pressure set value", lambda yy: g.value(SX + 200, yy, self.f("Reset/P_Reset_SP"), 0, "Pa", size=13)),
                ("Reset", lambda yy: g.state(SX + 200, yy, self.f("Reset/Reset_Hold"), "held (AHU start)", "active",
                                             size=13, on=AMBER_INK, off=OK_C)),
                ("Most open damper used", lambda yy: g.value(SX + 200, yy, self.f("Agg/Damper_Max_Used"), 0, "%", size=13)),
                ("Most open damper, all", lambda yy: g.value(SX + 200, yy, self.f("Agg/Damper_Max"), 0, "%", size=13,
                                                             colour=INK2, bold=False)),
                ("Rogue zones (left out)", lambda yy: self.count(SX + 200, yy, self.f("Agg/Rogue_Zones")))]
        for lab, fn in rows:
            self.t(x0, y + 1, lab, size=12); fn(y); y += 21
        # the rogue rooms by name: one chip per room, shown while that room is a rogue zone
        for i, r in enumerate(CFG["rooms"]):
            g.chip(x0 + (i % 4) * 64, y + (i // 4) * 24, 58, 20, self.r(r["name"], "Alarms/Rogue"), r["name"],
                   fill="#5D4037", ink="#FFFFFF", size=12)
        y += 46
        g.line(x0, y, SX + SW - 16, y, EDGE, 1)
        y += 10
        self.t(x0, y, "Legend", size=13, bold=True); y += 20
        for fill, s in ((COLD_F, "below heating set value"), (OK_F, "comfortable"), (WARM_F, "above cooling set value"),
                        (FAULT_F, "temperature sensor fault")):
            g.rect(x0, y, 22, 14, fill=fill, stroke=GREY)
            self.t(x0 + 30, y, s, size=12); y += 18
        g.rect(x0, y, 22, 14, fill="None", stroke="#1E8E3E", sw=3); self.t(x0 + 30, y, "occupied", size=12)
        g.rect(x0 + 110, y, 22, 14, fill="None", stroke=ALM, sw=3); self.t(x0 + 140, y, "in alarm (frames)", size=12)
        y += 20
        leg = [c for c in CHIPS if c[0] in CHIP_TEXT]
        for i, (sig, word, fill, ink) in enumerate(leg):
            yy = y + i * 21
            g.rect(x0, yy, 60, 20, fill=fill, stroke="None", radius=3)
            self.t(x0 + 30, yy + 3, word, size=11, bold=True, colour=ink, align="Center")
            self.t(x0 + 70, yy + 3, CHIP_TEXT[sig], size=12)
        y += 21 * len(leg)
        self.t(x0, y, "Damper: blade along the duct = open, across = shut.", size=11, colour=INK2)
        self.t(x0, y + 16, "Bar tick = airflow set value. Click a room name.", size=11, colour=INK2)
        assert y + 32 <= 832, y

    def of_rooms(self, x, y, n, m, fmt, size=11, bold=False, warn=True):
        """'N of M' text; amber when fewer than all rooms count."""
        s = fmt.replace("{N}", '"+N.toFixed(0)+"').replace("{M}", '"+M.toFixed(0)+"')
        t = (f'<Text FontFamily="Arial" FontSize="{size}" FontWeight="{"Bold" if bold else "Normal"}" Left="0" '
             f'Stroke="{INK2}" Top="0">--</Text>')
        col = f'N<M?"{AMBER_INK}":"{INK2}"' if warn else f'"{VAL}"'
        self.g.multi(x, y, 240, size + 5, {"N": n, "M": m}, [t],
                     f'var t=el("Text",0);t.setAttribute("Content","{s}");t.setAttribute("Stroke",{col});')

    def agg_value(self, x, y, v, n, dec, unit, size=13):
        """A floor aggregate, or "no value" (grey) while no room counts (N = 0): the program then holds 0, which
        must not read as a measured 0.0."""
        t = f'<Text FontFamily="Arial" FontSize="{size}" FontWeight="Bold" Left="0" Stroke="{VAL}" Top="0">--</Text>'
        self.g.multi(x, y, 80, size + 6, {"A": v, "N": n}, [t],
                     f'var t=el("Text",0);if(N<0.5){{t.setAttribute("Content","no value");t.setAttribute("Stroke","{INK2}");}}'
                     f'else{{t.setAttribute("Content",A.toFixed({dec})+" {unit}");t.setAttribute("Stroke","{VAL}");}}')

    def count(self, x, y, b):
        """A count, red while above 0."""
        t = f'<Text FontFamily="Arial" FontSize="13" FontWeight="Bold" Left="0" Stroke="{VAL}" Top="0">--</Text>'
        self.g.multi(x, y, 60, 18, {"A": b}, [t],
                     f'var t=el("Text",0);t.setAttribute("Content",A.toFixed(0));t.setAttribute("Stroke",A>0.5?"{ALM}":"{VAL}");')


# =====================================================================================================================
# room pop-up (one drawing for every room; binds relative to the room folder)
# =====================================================================================================================
PW, PH = 760, 668


class Popup:
    def __init__(self):
        self.g = Graphic(PW, PH, background=BG)
        self.b = Binds()

    def r(self, sig):
        return self.b.add(sig.split("/")[-1].upper(), f"Room/{sig}", "Room", sig)

    def s(self, sig):
        return self.b.add("SIM_" + sig.split("/")[-1].upper(), f"Sim/{sig}", "Sim", sig)

    def t(self, x, y, s, size=12, bold=False, colour=INK, align="Left"):
        self.g.text(x, y, s, size=size, bold=bold, colour=colour, align=align)

    def panel(self, x, y, w, h, title, fill=CARD, edge=EDGE):
        self.g.rect(x, y, w, h, fill=fill, stroke=edge, radius=8)
        self.t(x + 12, y + 9, title, size=14, bold=True)

    def build(self):
        g = self.g
        LX, RX, CW = 8, 384, 368
        # header: a shared drawing has no room name of its own (HMI_NOTES.md); area and airflow limit identify it
        g.rect(8, 8, 744, 50, fill=CARD, stroke=EDGE, radius=8)
        self.t(20, 22, "Conference room", size=17, bold=True)
        self.t(182, 26, "area", size=12, colour=INK2)
        g.value(214, 24, self.s("Room/Area"), 0, "m\xb2", size=14, colour=INK)
        g.text_by(290, 24, self.r("Ctrl/Mode"), MODES, size=14, default="")
        g.state(400, 24, self.r("Alarms/Any_Alarm"), "ALARM", "no alarm", size=14, on=ALM, off=INK2)
        g.link(624, 18, 116, 30, self.b.add("TREND", "link:Logs/Chart"), "Trend chart", command="OpenInNewWindow")
        self.occupancy(LX, 66, CW)
        self.air_quality(LX, 234, CW)
        self.ventilation(LX, 398, CW)
        self.bench(LX, 556, CW)
        self.temperature(RX, 66, CW)
        self.safety(RX, 310, CW)
        self.setvalues(RX, 402, CW)
        self.alarms(RX, 538, CW)

    def occupancy(self, x, y, w):
        g = self.g
        self.panel(x, y, w, 160, "Occupancy")
        self.t(x + 12, y + 36, "PIR", size=12, colour=INK2)
        g.state(x + 120, y + 35, self.r("Inputs/PIR"), "movement", "no movement", size=13, on=OK_C, off=INK2)
        self.t(x + 12, y + 56, "Presence (held)", size=12, colour=INK2)
        g.state(x + 120, y + 55, self.r("Ctrl/Occ"), "occupied", "free", size=13, on=OK_C, off=INK2)
        self.t(x + 12, y + 76, "Mode", size=12, colour=INK2)
        g.text_by(x + 120, y + 75, self.r("Ctrl/Mode"), MODES, size=13, default="")
        ovr = self.r("Set/Mode_Ovr")
        for i, lab in enumerate(("Auto", "Occ.", "Stby", "Unocc")):
            g.set_button(x + 12 + i * 87, y + 98, 80, 26, ovr, i, lab, colour=VAL if i == 0 else "#E37400")
        g.state(x + 12, y + 134, self.r("Ctrl/Ovr_Active"), "override active", "no override", size=13, on=AMBER_INK,
                off=INK2)
        t = f'<Text FontFamily="Arial" FontSize="12" FontWeight="Normal" Left="0" Stroke="{INK2}" Top="0"></Text>'
        g.multi(x + 150, y + 135, 210, 18, {"A": self.r("Ctrl/Ovr_T"), "B": self.r("Set/Ovr_Time"),
                                             "S": self.r("Ctrl/Ovr_Active")}, [t],
                'var s="";if(S>=0.5){if(B<0.5)s="does not expire";else{var m=Math.max(0,Math.round((B-A)/60));'
                's="expires in "+Math.floor(m/60)+" h "+(m%60)+" min";}}el("Text",0).setAttribute("Content",s);')

    def air_quality(self, x, y, w):
        g = self.g
        self.panel(x, y, w, 156, "Air quality")
        self.t(x + 12, y + 40, "CO2", size=12, colour=INK2)
        g.value_or_fault(x + 50, y + 36, self.r("Inputs/CO2"), self.r("Ctrl/CO2_Bad"), 0, "ppm", size=20, w=120)
        self.t(x + 196, y + 40, "RH", size=12, colour=INK2)
        g.value_or_fault(x + 228, y + 36, self.r("Inputs/RH"), self.r("Ctrl/RH_Bad"), 0, "%RH", size=20, w=120)
        for i, (sig, lab, unit, step, lo, hi) in enumerate((("Set/CO2_SP", "CO2 set value", "ppm", 50, 400, 2000),
                                                            ("Set/CO2_Lim", "CO2 limit", "ppm", 50, 500, 3000),
                                                            ("Set/RH_Lim", "RH limit", "%RH", 5, 30, 90))):
            yy = y + 72 + i * 28
            b = self.r(sig)
            self.t(x + 12, yy + 3, lab, size=12)
            g.value(x + 140, yy + 2, b, 0, unit, size=13)
            g.step_button(x + 248, yy, b, -step, f"-{step}", w=50, h=24, lo=lo, hi=hi)
            g.step_button(x + 304, yy, b, step, f"+{step}", w=50, h=24, lo=lo, hi=hi)

    def ventilation(self, x, y, w):
        g = self.g
        self.panel(x, y, w, 150, "Ventilation (VAV)")
        self.t(x + 12, y + 40, "Airflow", size=12, colour=INK2)
        flow, vav, qmax = self.r("Inputs/Flow"), self.r("Air/VAV_Cmd"), self.r("Set/Q_Max")
        g.value(x + 70, y + 36, flow, 0, "L/s", size=20)
        self.t(x + 200, y + 40, "set value", size=12, colour=INK2)
        g.value(x + 262, y + 39, vav, 0, "L/s", size=13)
        g.bar_scaled(x + 12, y + 68, flow, qmax, w=w - 24, h=12, mark=vav)
        self.t(x + 12, y + 86, "0", size=11, colour=INK2)
        self.t(x + w / 2, y + 86, "tick = set value", size=11, colour=INK2, align="Center")
        self.t(x + w - 74, y + 86, "max", size=11, colour=INK2, align="Right")
        g.value(x + w - 12, y + 85, qmax, 0, "L/s", size=11, colour=INK2, bold=False, align="Right")
        self.t(x + 12, y + 108, "Damper", size=12, colour=INK2)
        g.damper(x + 82, y + 115, self.r("Inputs/Damper"), r=8, flow="h")
        g.value(x + 98, y + 107, self.r("Inputs/Damper"), 0, "%", size=13)
        self.t(x + 176, y + 108, "Supply air", size=12, colour=INK2)
        g.value(x + 250, y + 107, self.r("Inputs/T_Sup"), 1, DEG, size=13)
        self.t(x + 12, y + 128, "Mode minimum", size=12, colour=INK2)
        g.value(x + 110, y + 127, self.r("Air/Q_Min"), 0, "L/s", size=13, colour=INK, bold=False)
        self.t(x + 176, y + 128, "Demand", size=12, colour=INK2)
        g.value(x + 250, y + 127, self.r("Air/Demand"), 2, "", size=13, colour=INK, bold=False)

    def bench(self, x, y, w):
        g = self.g
        self.panel(x, y, w, 100, "Bench test (room model)", fill="#FFF8E1", edge="#F2B400")
        self.t(x + w - 12, y + 11, "not on a real room", size=11, colour=AMBER_INK, align="Right")
        ppl = self.s("Test/People")
        self.t(x + 12, y + 40, "People in the room", size=12)
        g.step_button(x + 150, y + 36, ppl, -1, "-1", w=40, h=24, lo=0, hi=30)
        g.value(x + 200, y + 38, ppl, 0, "", size=14)
        g.step_button(x + 236, y + 36, ppl, 1, "+1", w=40, h=24, lo=0, hi=30)
        g.toggle(x + 12, y + 68, 160, 24, self.s("Test/T_Broken"), "T sensor broken", ALM)
        g.toggle(x + 186, y + 68, 170, 24, self.s("Test/VAV_Fail"), "VAV box fails", ALM)

    def temperature(self, x, y, w):
        g = self.g
        self.panel(x, y, w, 236, "Temperature")
        tb = self.r("Ctrl/T_Bad")
        g.value_or_fault(x + 12, y + 34, self.r("Inputs/T"), tb, 1, DEG, size=26, w=140, fault="sensor fault")
        t = f'<Text FontFamily="Arial" FontSize="13" FontWeight="Bold" Left="0" Stroke="{INK2}" Top="0">-</Text>'
        words = [("below heating set value", "#1A57B5"), ("comfortable", OK_C), ("above cooling set value", "#B3471B")]
        js = ("var t=el(\"Text\",0);var w=[" + ",".join(f'"{s}"' for s, _ in words) + "];var k=[" +
              ",".join(f'"{c}"' for _, c in words) + "];var i=Math.round(C);if(B>=0.5){t.setAttribute(\"Content\","
              "\"\");}else if(i>=0&&i<=2){"
              "t.setAttribute(\"Content\",w[i]);t.setAttribute(\"Stroke\",k[i]);}")
        g.multi(x + 180, y + 44, 180, 18, {"C": self.r("Ctrl/Comfort"), "B": tb}, [t], js)
        self.t(x + 12, y + 74, "heating set", size=12, colour=INK2)
        g.value(x + 92, y + 73, self.r("Ctrl/H_SP"), 1, DEG, size=13)
        self.t(x + 190, y + 74, "cooling set", size=12, colour=INK2)
        g.value(x + 270, y + 73, self.r("Ctrl/C_SP"), 1, DEG, size=13)
        off = self.r("Set/Offset")
        self.t(x + 12, y + 102, "Offset", size=12, colour=INK2)
        g.value(x + 92, y + 101, off, 1, "K", size=13)
        g.step_button(x + 190, y + 98, off, -0.5, "-0.5", w=56, h=24, lo=-3, hi=3)
        g.step_button(x + 252, y + 98, off, 0.5, "+0.5", w=56, h=24, lo=-3, hi=3)
        for i, (cmd, man, lab, col) in enumerate((("Ctrl/HV_Cmd", "Set/HV_Man", "Heating", "#D9534F"),
                                                  ("Ctrl/CV_Cmd", "Set/CV_Man", "Cooling", "#3B82D6"))):
            yy = y + 134 + i * 24
            self.t(x + 12, yy, f"{lab} valve", size=12, colour=INK2)
            g.bar(x + 112, yy + 2, self.r(cmd), w=180, h=12, colour=col)
            g.value(x + 300, yy, self.r(cmd), 0, "%", size=13)
        for i, (man, lab) in enumerate((("Set/HV_Man", "Heating manual"), ("Set/CV_Man", "Cooling manual"))):
            yy = y + 184 + i * 26
            b = self.r(man)
            self.t(x + 12, yy + 4, lab, size=12, colour=INK2)
            t = f'<Text FontFamily="Arial" FontSize="13" FontWeight="Bold" Left="0" Stroke="{VAL}" Top="0">-</Text>'
            g.multi(x + 112, yy + 3, 56, 18, {"A": b}, [t],
                    f'var t=el("Text",0);t.setAttribute("Content",A<0?"auto":A.toFixed(0)+" %");'
                    f't.setAttribute("Stroke",A<0?"{INK2}":"{AMBER_INK}");')
            g.set_button(x + 170, yy, 60, 24, b, -1, "Auto", colour=VAL)
            g.step_button(x + 238, yy, b, -10, "-10", w=52, h=24, lo=0, hi=100)
            g.step_button(x + 296, yy, b, 10, "+10", w=52, h=24, lo=0, hi=100)

    def safety(self, x, y, w):
        g = self.g
        self.panel(x, y, w, 84, "Valve safety")
        g.lamp(x + 12, y + 35, self.r("Ctrl/Interlock"), d=14, on="#6A1B9A")
        self.t(x + 32, y + 35, "Interlock acting", size=12)
        g.lamp(x + 190, y + 35, self.r("Ctrl/Valve_Manual"), d=14, on="#E37400")
        self.t(x + 210, y + 35, "Manual valve value", size=12)
        g.lamp(x + 12, y + 59, self.r("Ctrl/Cond_Risk"), d=14, on=ALM)
        self.t(x + 32, y + 59, "Condensation risk", size=12)
        self.t(x + 150, y + 60, "dew point", size=11, colour=INK2)
        g.value_or_fault(x + 204, y + 58, self.r("Ctrl/Dew_Point"), self.r("Ctrl/T_Bad"), 1, DEG, size=12, w=56,
                         fault="--", fault_colour=INK2, bad2=self.r("Ctrl/RH_Bad"))   # no dew point from a bad T or RH
        self.t(x + 262, y + 60, "CHW", size=11, colour=INK2)
        g.value(x + 292, y + 58, self.r("Set/CHW_T"), 1, DEG, size=12, colour=INK, bold=False)

    def setvalues(self, x, y, w):
        g = self.g
        self.panel(x, y, w, 128, "Comfort set values")
        self.t(x + 150, y + 30, "heating", size=11, colour=INK2, align="Center")
        self.t(x + 284, y + 30, "cooling", size=11, colour=INK2, align="Center")
        for i, (mode, lab) in enumerate((("Occ", "occupied"), ("Stby", "standby"), ("Unocc", "unoccupied"))):
            yy = y + 46 + i * 26
            self.t(x + 12, yy + 4, lab, size=12)
            for k, side in enumerate("HC"):
                b = self.r(f"Set/{side}_{mode}")
                x0 = x + 96 + k * 134
                g.step_button(x0, yy, b, -0.5, "-", w=26, h=22, lo=5, hi=35)
                g.value(x0 + 54, yy + 3, b, 1, DEG, size=13, align="Center")
                g.step_button(x0 + 82, yy, b, 0.5, "+", w=26, h=22, lo=5, hi=35)

    def alarms(self, x, y, w):
        g = self.g
        self.panel(x, y, w, 118, "Alarms")
        short = {"Alm_CO2": "CO2 high", "Alm_Temp": "Temperature deviation", "Alm_Sensor": "Sensor fault",
                 "Alm_VAV": "Airflow deviation", "Alm_HV": "Heating valve fault", "Alm_CV": "Cooling valve fault",
                 "Alm_Cond": "Condensation guard", "Alm_Link": "Input link fault"}
        for i, (nm, _) in enumerate(ALARMS):
            col, row = divmod(i, 4)
            xx, yy = x + 12 + col * 186, y + 34 + row * 21
            g.alarm_state(xx, yy, self.r(f"Alarms/{nm}"), d=14)
            self.t(xx + 20, yy, short[nm], size=12)
        self.t(x + w - 12, y + 12, "blinking = not acknowledged", size=11, colour=INK2, align="Right")


# =====================================================================================================================
# sample values for the previews (plausible, with one room of each special case)
# =====================================================================================================================
ROOM_SAMPLES = {
    #        T     CO2  RH  Comf Mode Occ Flow VAV  Dmp HV  CV  Ovr Ilk T_Bad CO2_Bad Rogue Alarm
    "CR101": (21.8, 760, 38, 1, 1, 1, 118, 120, 62, 0, 35, 0, 0, 0, 0, 0, 0),
    "CR102": (23.1, 520, 36, 1, 1, 0, 77, 77, 48, 0, 0, 1, 0, 0, 0, 0, 0),
    "CR103": (24.9, 980, 44, 2, 1, 1, 90, 92, 96, 0, 100, 0, 0, 0, 0, 0, 0),
    "CR104": (19.2, 430, 33, 0, 2, 0, 12, 12, 18, 100, 0, 0, 1, 0, 0, 0, 0),
    "CR105": (21.0, 425, 34, 1, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    "CR106": (-40.0, 440, 35, 0, 2, 0, 6, 6, 12, 30, 0, 0, 0, 1, 0, 1, 1),
    "CR107": (22.2, 430, 35, 1, 2, 0, 15, 15, 21, 0, 0, 0, 0, 0, 0, 0, 0),
    "CR108": (21.6, 5000, 40, 1, 1, 1, 40, 43, 70, 0, 0, 0, 0, 0, 1, 0, 0),
}
KEYS = ["T", "CO2", "RH", "Comfort", "Mode", "Occ", "Flow", "VAV_Cmd", "Damper", "HV_Cmd", "CV_Cmd", "Ovr_Active",
        "Interlock", "T_Bad", "CO2_Bad", "Rogue", "Any_Alarm"]


def plan_samples():
    s = {}
    for r in CFG["rooms"]:
        v = dict(zip(KEYS, ROOM_SAMPLES[r["name"]]))
        for k, val in v.items():
            s[f"{r['name']}_{k}"] = val
        s[f"{r['name']}_RH_Bad"] = 0
        s[f"{r['name']}_Valve_Manual"] = 1 if r["name"] == "CR101" else 0     # CR101's cooling in manual (pop-up)
        s[f"{r['name']}_Q_Max"] = r["q_max"]
    s.update({"FL_Sched_Eff": 1, "FL_OT": 2.0, f"{AHU['folder']}_TE2": 19.4, "FL_AHU_Run": 1,
              "FL_N_T": 7, "FL_N_Rooms": 8, "FL_T_Avg": 22.0, "FL_T_Min": 19.2, "FL_T_Max": 24.9,
              "FL_N_CO2": 7, "FL_CO2_Avg": 573, "FL_CO2_Min": 425, "FL_CO2_Max": 980,
              "FL_N_RH": 8, "FL_RH_Avg": 37, "FL_RH_Min": 33, "FL_RH_Max": 44,
              "FL_Occupied": 3, "FL_In_Alarm": 1, "FL_Flow_Total": 358, "FL_Flow_SP_Total": 365,
              "FL_AHU_Request": 1, "FL_After_Hours": 0, "FL_P_Reset_SP": 84, "FL_Reset_Hold": 0,
              "FL_Damper_Max_Used": 96, "FL_Damper_Max": 96, "FL_Rogue_Zones": 1})
    return s


def popup_samples(room):
    r = next(x for x in CFG["rooms"] if x["name"] == room)
    v = dict(zip(KEYS, ROOM_SAMPLES[room]))
    s = {k.upper(): val for k, val in v.items()}
    s.update({"PIR": v["Occ"], "OCC": v["Occ"], "RH_BAD": 0, "MODE_OVR": 1 if v["Ovr_Active"] else 0, "OVR_T": 840,
              "OVR_TIME": 14400, "H_SP": 21.0 if v["Mode"] == 1 else 19.0, "C_SP": 24.0 if v["Mode"] == 1 else 26.0,
              "OFFSET": 0.0, "HV_MAN": -1, "CV_MAN": 40 if v["CV_Cmd"] else -1, "VALVE_MANUAL": 1 if v["CV_Cmd"] else 0,
              "COND_RISK": 0, "DEW_POINT": 7.1, "CHW_T": 15.0, "Q_MAX": r["q_max"], "Q_MIN": r["q_occ"] if v["Mode"] == 1
              else r["q_stby"], "DEMAND": 0.15, "T_SUP": 19.4, "CO2_SP": 800, "CO2_LIM": 1000, "RH_LIM": 60,
              "H_OCC": 21, "C_OCC": 24, "H_STBY": 19, "C_STBY": 26, "H_UNOCC": 16, "C_UNOCC": 28,
              "SIM_AREA": r["area"], "SIM_PEOPLE": 6 if v["Occ"] else 0, "SIM_T_BROKEN": v["T_Bad"], "SIM_VAV_FAIL": 0,
              "ALM_CO2": 0, "ALM_TEMP": 0, "ALM_SENSOR": 1 if v["T_Bad"] else 0, "ALM_VAV": 0, "ALM_HV": 0, "ALM_CV": 0,
              "ALM_COND": 0})
    return s


def check(path, g):
    import xml.etree.ElementTree as ET
    root = ET.parse(path).getroot()
    allowed = {"Tgml", "Rectangle", "Line", "Ellipse", "Polygon", "Path", "Text", "Component", "Group", "Bind",
               "ConvertValue", "Script", "Animate", "Rotate", "Translate", "Link"}
    tags = {e.tag for e in root.iter()}
    assert tags <= allowed, tags - allowed
    for e in root.iter("Text"):
        assert float(e.get("FontSize", 12)) >= 11, ("text under 11 px", e.text)
    return sum(1 for _ in root.iter())


def main():
    pl = Plan(); pl.build()
    pp = Popup(); pp.build()
    for obj, binds, name in ((pl, pl.b.map, "Plan"), (pp, pp.b.map, "Popup")):
        used = set(obj.g.binds)
        assert used == set(binds), ("bind names without target", used - set(binds), "unused", set(binds) - used)
        out = os.path.join(HERE, f"{name}.tgml")
        obj.g.save(out)
        n = check(out, obj.g)
        with open(os.path.join(HERE, f"{name.lower()}_binds.json"), "w") as f:
            json.dump(dict(sorted(binds.items())), f, indent=1, ensure_ascii=False)
        links = sum(1 for v in binds.values() if v.startswith("link:"))
        print(f"{name}.tgml: {obj.g.w} x {obj.g.h}, {n} XML elements, {len(binds)} binding points ({links} links)")
    if "--no-preview" not in sys.argv:
        from tgml_live_preview import preview
        preview(os.path.join(HERE, "Plan.tgml"), plan_samples(), os.path.join(HERE, "Plan_preview.png"))
        preview(os.path.join(HERE, "Popup.tgml"), popup_samples("CR101"), os.path.join(HERE, "Popup_preview.png"))
        preview(os.path.join(HERE, "Popup.tgml"), popup_samples("CR106"), os.path.join(HERE, "Popup_preview_CR106.png"))
        print("Plan_preview.png, Popup_preview.png (CR101), Popup_preview_CR106.png (sensor fault)")


if __name__ == "__main__":
    main()
