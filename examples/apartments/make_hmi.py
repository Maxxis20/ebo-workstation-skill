#!/usr/bin/env python3
"""make_hmi.py [--stage S1..S4] [--only ...] [--style 1|2] [--no-preview] - the pages of the apartment block.

    Overview.tgml    <site>/Pages/Overview: the building elevation (three stairwells side by side, five floors, N and S
                     apartment per floor), each tile coloured by its temperature state, its id (a button that opens
                     its pop-up), temperature (or "fault"), RH, markers for humidity high, leak, stale sensor,
                     battery low, alarm; the building card (building temperature, valid apartments, coldest and
                     warmest with their id, apartments in alarm, outdoor, curve shift and its state, water today,
                     active leaks, disinfection scald warning); the ventilation strip (three fans: speed, pressure
                     against set value, mode, fault).
    Popup.tgml       ONE apartment pop-up, loaded into the template folder and copied with it into every apartment
                     (<site>/Apts/<id>/Popup); its bind names are the same in every copy and bound relative to the
                     apartment's folder, so a write from it lands in its own apartment only.
    Heating.tgml     the heating curve with the shifted curve and the present point, the shift and its parts, the
                     substation schematic (plate exchanger, TV1 bow-tie, P1, flow marks only while running), alarms.
    Water.tgml       main meter, billing difference, night minimum, building burst and main valve, leak list.
    DHW.tgml         six risers with their returns coloured against 55 / 50 degC, P2, legionella, disinfection.
                     All four pages carry a button row to the others; trend buttons open the charts in <site>/Logs
                     (SiteLogs.xml, make_iot.py): TGML has no trend element.
    hmi_binds.json   {"pages": {page: {bind: target below the site}}, "popup": {bind: "@/..." (@ = apartment folder)}};
                     a target ending in "/" is an object (a Link). make_binds.py turns these into bindings.
    Overview_preview.png (style 1), Overview_preview_style2.png, Popup_preview_<id>.png (two apartments),
    Heating_preview.png, Water_preview.png, DHW_preview.png
                     rendered by tgml_live_preview.py with values of the OFFLINE model (autsim.py) after two
                     simulated days, with a window, a stale sensor, a leak and a low battery injected, a building
                     burst and a disinfection running (samples_from_model).

Every bound signal is checked against the *_io.json files (and the Alm_* alarm blocks of the generators).
"""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "scripts"))
from tgml import Graphic                                                                    # noqa: E402
from make_binds import apartments, CFG                                                      # noqa: E402

ONLY = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else None
STAGE = sys.argv[sys.argv.index("--stage") + 1] if "--stage" in sys.argv else None
STYLE = int(sys.argv[sys.argv.index("--style") + 1]) if "--style" in sys.argv else 1
SITE, AF = CFG["site"], CFG["apartments_folder"]
DEG = "\xb0C"

IO = {}
for f in ("apt_io.json", "sub_io.json", "fan_io.json"):
    IO.update(json.load(open(os.path.join(HERE, f))))
IO["Bldg"] = json.load(open(os.path.join(HERE, "bldg_io.json")))
for prog, src in (("Apt", "make_apt.py"), ("Sub", "make_substation.py"), ("Fan", "make_fan.py"), ("Bldg", "make_building.py")):
    for a in re.findall(r'"(Alm_\w+)"', open(os.path.join(HERE, src)).read()):
        IO[prog][f"Alarms/{a}"] = "ALARM"
PROG_OF = {"Apt": "Apt", "Sim": "Sim", "Site": "Site", "Sub": "Sub", "SubSim": "SubSim", "Bldg": "Bldg", "Fan": "Fan",
           "FanSim": "FanSim"}

# palette: dark ink on light fills, nothing under 11 px
BG, CARD, EDGE, INK, INK2, GREY, VAL = "#EEF0F3", "#FFFFFF", "#C9CED6", "#1F2329", "#3C4043", "#5F6368", "#0B57D0"
ALM, OKC = "#D93025", "#1E6B34"
TILE = {1: {0: "#DADCE0", 1: "#CFE0FA", 2: "#D5EFDB", 3: "#FDE7C2", 4: "#F9CFCB"},       # style 1: filled tiles
        2: {0: "#DADCE0", 1: "#1A73E8", 2: "#34A853", 3: "#F29900", 4: "#D93025"}}       # style 2: coloured band
STATE_WORD = [(0, "no value", GREY), (1, "cold", "#174EA6"), (2, "ok", OKC), (3, "warm", "#9A4A00"), (4, "hot", ALM)]


class Binds:
    def __init__(self, popup=False):
        self.map, self.popup = {}, popup

    def add(self, name, target):
        """target: 'Prog/Module/Signal' below an apartment folder ('Apt/...') for the pop-up, or below the site
        ('Apts/A11/Apt/...', 'Bldg/...', 'Substation/Sub/...'); ending in '/' = an object (Link)."""
        if not target.endswith("/"):
            parts = target.split("/")
            i = next(k for k, p in enumerate(parts) if p in PROG_OF)
            prog, sig = parts[i], "/".join(parts[i + 1:])
            if sig not in IO[PROG_OF[prog]]:
                raise SystemExit(f"bind {name}: unknown signal {prog}:{sig}")
        full = ("@/" + target) if self.popup else target
        if self.map.get(name, full) != full:
            raise SystemExit(f"bind {name} used for two targets")
        self.map[name] = full
        return name


# =====================================================================================================================
W, Hh = 1320, 900
TW, TH, GAPX, GAPY = 152, 92, 8, 8
X0, Y0 = 24, 86


def overview(apts):
    g, b = Graphic(W, Hh, background=BG), Binds()
    t = lambda x, y, s, size=12, bold=False, colour=INK, align="Left": g.text(x, y, s, size, bold, colour, align)
    t(24, 18, "Apartment block - overview", 22, True)
    nav(g, b, "Overview")
    t(24, 50, "Tiles: blue < 20, green 20..23, amber 23..25, red > 25 " + DEG + ", grey no valid value (stale or "
      "faulted; the value is held for display). Click an apartment id for its pop-up.", 12, False, INK2)
    have = {a["id"] for a in apts}
    for si, st in enumerate(CFG["stairs"]):
        sx = X0 + si * (2 * TW + GAPX + 22)
        g.rect(sx - 8, Y0, 2 * TW + GAPX + 16, 5 * (TH + GAPY) + 46, fill="#E3E6EA", stroke=EDGE, radius=6)
        t(sx + TW + GAPX / 2, Y0 + 6, f"Stair {st}", 15, True, INK, "Center")
        t(sx + TW / 2, Y0 + 26, "north", 11, False, GREY, "Center"); t(sx + TW * 1.5 + GAPX, Y0 + 26, "south", 11, False, GREY, "Center")
        for a in [x for x in CFG["apartments"] if x["stair"] == st]:
            x = sx + (0 if a["side"] == "N" else TW + GAPX)
            y = Y0 + 44 + (5 - a["floor"]) * (TH + GAPY)
            tile(g, b, a, x, y, a["id"] in have)
    # building card
    cx, cy, cw = 1042, Y0, 258
    g.rect(cx, cy, cw, 560, fill=CARD, stroke=EDGE, radius=8)
    t(cx + 14, cy + 12, "Building", 16, True)
    rows = [("Building temperature", "Bldg/Agg/T_Bldg", 1, DEG), ("Outdoor", "Site/Env/OT", 1, DEG),
            ("Curve shift", "Bldg/Comp/Shift", 2, "K"), ("  of it room error", "Bldg/Comp/Shift_Comp", 2, "K"),
            ("  of it solar", "Bldg/Comp/Shift_Solar", 2, "K"), ("Supply set value", "Substation/Sub/TV1/TS_SP", 1, DEG),
            ("Apartments in alarm", "Bldg/Agg/N_Alarm", 0, ""), ("Active leaks", "Bldg/Agg/N_Leak", 0, ""),
            ("Water today", "Bldg/Agg/W_Day_Apts", 0, "l")]
    y = cy + 44
    t(cx + 14, y, "Valid apartments", 12, False, INK2)
    g.value(cx + 170, y - 2, b.add("B_NV", "Bldg/Agg/N_Valid"), 0, f"of {len(apts)}", 14)
    y += 28
    for label, sig, dec, unit in rows[:1]:
        t(cx + 14, y, label, 12, False, INK2); g.value(cx + 170, y - 2, b.add("B_" + sig.split("/")[-1], sig), dec, unit, 14); y += 28
    for label, sig, idx in (("Coldest", "Bldg/Agg/T_Coldest", "Bldg/Agg/Coldest_Idx"),
                            ("Warmest", "Bldg/Agg/T_Warmest", "Bldg/Agg/Warmest_Idx")):
        t(cx + 14, y, label, 12, False, INK2)
        g.value(cx + 120, y - 2, b.add("B_" + sig.split("/")[-1], sig), 1, DEG, 14)
        g.text_by(cx + 200, y - 1, b.add("B_" + idx.split("/")[-1], idx),
                  [(i + 1, a["id"], INK) for i, a in enumerate(apts)], 13, True, INK, default="-")
        y += 28
    for label, sig, dec, unit in rows[1:]:
        t(cx + 14, y, label, 12, False, INK2)
        g.value(cx + 170, y - 2, b.add("B_" + sig.split("/")[-1], sig), dec, unit, 14)
        y += 28
    y += 6
    g.chip(cx + 14, y, 110, 20, b.add("B_Guard", "Bldg/Agg/Guard"), "cold guard", "#6A1B9A")
    g.chip(cx + 132, y, 112, 20, b.add("B_Few", "Bldg/Alarms/Few_Valid"), "too few valid", ALM)
    y += 26
    g.chip(cx + 14, y, 110, 20, b.add("B_Summer", "Substation/Sub/Outdoor/Summer"), "summer off", "#5F6368")
    y += 26
    g.chip(cx + 14, y, 230, 34, b.add("B_Dis", "Substation/Sub/DHW/Dis_Active"),
           "SCALD RISK: disinfection, 65 " + DEG, "#B3261E", size=12)
    y += 42
    # ventilation strip
    vy = Y0 + 5 * (TH + GAPY) + 64
    g.rect(X0 - 8, vy, 1010, 160, fill=CARD, stroke=EDGE, radius=8)
    t(X0 + 6, vy + 10, "Ventilation: roof extract fans, duct pressure control", 15, True)
    for i, st in enumerate(CFG["stairs"]):
        fx = X0 + 10 + i * 330
        F = f"Fan{st}/Fan/"
        t(fx, vy + 40, f"Fan {st}", 14, True)
        g.pump(fx + 4, vy + 66, b.add(f"F{st}_Run", F + "Ctrl/Run_Cmd"), d=40, direction="up")
        for k, (lab, sig, dec, unit) in enumerate((("speed", "Ctrl/Speed_Cmd", 0, "%"), ("pressure", "Ctrl/P_Good", 0, "Pa"),
                                                   ("set value", "Ctrl/SP_Act", 0, "Pa"))):
            t(fx + 60, vy + 64 + k * 22, lab, 12, False, INK2)
            g.value(fx + 140, vy + 62 + k * 22, b.add(f"F{st}_{sig.split('/')[-1]}", F + sig), dec, unit, 14)
        g.text_by(fx + 230, vy + 40, b.add(f"F{st}_Mode", F + "Ctrl/Mode"),
                  [(1, "low", INK2), (2, "normal", OKC), (3, "boost", "#9A4A00"), (4, "off", GREY)], 13)
        g.chip(fx + 230, vy + 64, 64, 18, b.add(f"F{st}_Fr", F + "Ctrl/Frost1"), "frost", "#1A73E8")
        g.chip(fx + 230, vy + 86, 64, 18, b.add(f"F{st}_Fault", F + "Alarms/Fan_Fault"), "FAULT", ALM)
    return g, b


def tile(g, b, a, x, y, built):
    i = a["id"]
    P = f"{AF}/{i}/Apt/"
    if not built:
        g.rect(x, y, TW, TH, fill="#F1F3F4", stroke=EDGE, radius=6)
        g.text(x + 8, y + 8, f"{i}  not built", 12, False, GREY)
        return
    if STYLE == 1:
        g.rect_by(x, y, TW, TH, b.add(f"{i}_St", P + "Bldg/T_State"), TILE[1], stroke="#9AA0A6", radius=6)
    else:
        g.rect(x, y, TW, TH, fill=CARD, stroke="#9AA0A6", radius=6)
        g.rect_by(x, y, 8, TH, b.add(f"{i}_St", P + "Bldg/T_State"), TILE[2], stroke="None", radius=3)
    g.link(x + 12, y + 6, 46, 22, b.add(f"{i}_Pop", f"{AF}/{i}/Popup/"), i, command="OpenInNewWindow", size=13)
    g.value_or_fault(x + 64, y + 4, b.add(f"{i}_T", P + "Inputs/T"), b.add(f"{i}_Bad", P + "Sensor/T_Bad"),
                     1, DEG, 18, INK, w=84, align="Right")
    g.value(x + 12, y + 36, b.add(f"{i}_RH", P + "Inputs/RH"), 0, "%RH", 12, INK2, False)
    g.text_by(x + TW - 8, y + 36, f"{i}_St", STATE_WORD, 11, True, align="Right")
    marks = [("Humid", "Comfort/Humid_High", "RH", "#00796B"), ("Leak", "Bldg/Leak", "LEAK", "#1A73E8"),
             ("Stale", "Sensor/Stale", "stale", "#5F6368"), ("Batt", "Sensor/Batt_Low", "batt", "#9A4A00"),
             ("Win", "Sensor/Window", "window", "#6A1B9A"), ("Alm", "Bldg/Any_Alarm", "ALARM", ALM)]
    for k, (n, sig, lab, col) in enumerate(marks):
        g.chip(x + 6 + (k % 3) * 48, y + 56 + (k // 3) * 17, 45, 15, b.add(f"{i}_{n}", P + sig), lab, col, size=11)


# =====================================================================================================================
PW, PH = 820, 640


def popup():
    g, b = Graphic(PW, PH, background=BG), Binds(popup=True)
    t = lambda x, y, s, size=12, bold=False, colour=INK, align="Left": g.text(x, y, s, size, bold, colour, align)
    A = lambda m, s: b.add(f"{m}_{s}".upper(), f"Apt/{m}/{s}")
    g.rect(16, 14, PW - 32, 64, fill=CARD, stroke=EDGE, radius=8)
    t(30, 24, "Apartment", 18, True)
    g.text_by(136, 24, b.add("INDEX", "Sim/Apt/Index"), [(i + 1, a["id"], INK) for i, a in enumerate(CFG["apartments"])],
              18, True, default="?")
    g.value(196, 27, b.add("AREA", "Sim/Apt/Area"), 0, "m2", 14, INK2, False)
    g.text_by(280, 27, A("Bldg", "T_State"), STATE_WORD, 14)
    t(30, 52, "Personal data: values of one household. Role 'apartment views' only.", 11, False, GREY)
    g.link(600, 26, 96, 30, b.add("TREND", "Logs/Chart/"), "Trend 7 d", command="OpenInNewWindow")
    g.link(704, 26, 96, 30, b.add("WLOG", "Logs/Cold/"), "Water log", command="OpenInNewWindow")
    # climate
    g.rect(16, 90, 390, 250, fill=CARD, stroke=EDGE, radius=8)
    t(30, 100, "Indoor climate", 15, True)
    t(30, 134, "Temperature", 12, False, INK2)
    g.value_or_fault(150, 128, A("Inputs", "T"), A("Sensor", "T_Bad"), 1, DEG, 22, INK, w=120)
    t(30, 170, "Humidity", 12, False, INK2)
    g.value_or_fault(150, 164, A("Inputs", "RH"), A("Sensor", "RH_Bad"), 0, "%RH", 22, INK, w=120)
    t(30, 206, "7-day mean RH", 12, False, INK2); g.value(150, 204, A("Comfort", "RH_7d"), 1, "%RH", 14)
    t(30, 230, "Moisture excess now", 12, False, INK2); g.value(150, 228, A("Comfort", "AH_Excess"), 1, "g/m3", 14)
    t(30, 254, "Month mean", 12, False, INK2); g.value(150, 252, A("Month", "Mon_T_Mean"), 1, DEG, 14)
    t(30, 278, "Hours < 20 / > 25", 12, False, INK2)
    g.value(150, 276, A("Month", "Mon_H_Lo"), 0, "h", 14); g.value(220, 276, A("Month", "Mon_H_Hi"), 0, "h", 14)
    t(30, 304, "Availability", 12, False, INK2); g.value(150, 302, A("Month", "Mon_Avail"), 1, "%", 14)
    # sensor health
    g.rect(418, 90, 386, 250, fill=CARD, stroke=EDGE, radius=8)
    t(432, 100, "Wireless sensor", 15, True)
    t(432, 134, "Last seen", 12, False, INK2); g.value(560, 132, A("Sensor", "Age"), 0, "s ago", 14)
    t(432, 160, "Battery", 12, False, INK2); g.value(560, 158, A("Inputs", "Batt"), 0, "%", 14)
    for k, (sig, lab, col) in enumerate((("Stale", "stale (> 45 min)", "#5F6368"), ("Missing", "silent (> 6 h)", ALM),
                                         ("Sensor_Fault", "range / flat fault", ALM), ("Batt_Low", "battery low", "#9A4A00"),
                                         ("Window", "window open", "#6A1B9A"))):
        g.lamp(432, 190 + k * 28, A("Sensor", sig), 16, col)
        t(456, 190 + k * 28, lab, 12, False, INK)
    # water
    g.rect(16, 352, 390, 270, fill=CARD, stroke=EDGE, radius=8)
    t(30, 362, "Water", 15, True)
    t(150, 392, "cold", 12, True, "#1A73E8"); t(250, 392, "hot", 12, True, "#D93025")
    for k, (lab, per) in enumerate((("Today", "Day"), ("Yesterday", "Last_Day"), ("This month", "Month"),
                                    ("Last month", "Last_Month"))):
        y = 416 + k * 26
        t(30, y, lab, 12, False, INK2)
        g.value(150, y - 2, A("Water", f"Cold_{per}"), 0, "l", 14); g.value(250, y - 2, A("Water", f"Hot_{per}"), 0, "l", 14)
    t(30, 526, "Day bars, 0..600 l", 12, False, INK2)
    for k, (lab, per) in enumerate((("today", "Day"), ("yesterday", "Last_Day"))):
        y = 548 + k * 26
        t(30, y, lab, 11, False, INK2)
        g.bar(110, y + 2, A("Water", f"Cold_{per}"), w=130, h=12, full=600, colour="#1A73E8")
        g.bar(250, y + 2, A("Water", f"Hot_{per}"), w=130, h=12, full=600, colour="#D93025")
    t(30, 600, "Flow now", 12, False, INK2); g.value(150, 598, A("Water", "Flow_Lpm"), 1, "l/min", 14)
    # leak and alarms
    g.rect(418, 352, 386, 270, fill=CARD, stroke=EDGE, radius=8)
    t(432, 362, "Leak watch and alarms", 15, True)
    g.text_by(432, 390, A("Leak", "Leak_Type"), [(0, "no leak", OKC), (1, "night flow", "#9A4A00"),
                                                 (2, "running toilet / drip", ALM), (3, "BURST", ALM),
                                                 (4, "LEAK SENSOR WET", ALM)], 14)
    t(632, 392, "lost", 12, False, INK2); g.value(670, 390, A("Leak", "Leak_Lost"), 0, "l", 14)
    alarms = [("Alm_Wet", "leak sensor wet"), ("Alm_Burst", "burst"), ("Alm_Running", "running continuously"),
              ("Alm_Night", "night flow 3 nights"), ("Alm_Cold", "too cold (6 h)"), ("Alm_Warm", "too warm (6 h)"),
              ("Alm_Humid", "humidity high"), ("Alm_Moist", "moisture excess"), ("Alm_Silent", "sensor silent"),
              ("Alm_Sensor", "sensor fault"), ("Alm_Batt", "battery low")]
    for k, (n, lab) in enumerate(alarms):
        x, y = 432 + (k // 6) * 190, 422 + (k % 6) * 26
        g.alarm_state(x, y, A("Alarms", n), 16)
        t(x + 24, y, lab, 12, False, INK)
    t(432, 584, "Lamp: red alarm, steady = acknowledged, ring = gone, not acknowledged.", 11, False, GREY)
    t(432, 600, "Acknowledge in the alarm view (filter: this apartment).", 11, False, GREY)
    return g, b


# =====================================================================================================================
# heating, water and DHW pages (same size as the overview); a button row to move between the four pages
NAV = ["Overview", "Heating", "Water", "DHW"]
SUB, HOT, COLDP, FLOWC = "Substation/Sub/", "#D93025", "#1A73E8", "#FFFFFF"
HM_JS = ('function hm(s){var h=s-24*Math.floor(s/24);var H=Math.floor(h);var M=Math.floor((h-H)*60+0.5);'
         'if(M>=60){M-=60;H=(H+1)%24;}return (H<10?"0":"")+H+":"+(M<10?"0":"")+M;}')


def nav(g, b, current):
    """Four buttons top right: the page shown is filled, the others open their page (a Link bound to the graphic)."""
    x0 = W - 24 - len(NAV) * 104 + 8
    for k, p in enumerate(NAV):
        x = x0 + k * 104
        if p == current:
            g.rect(x, 14, 96, 30, fill=VAL, stroke=VAL, radius=4)
            g.text(x + 48, 21.5, p, 13, True, "#FFFFFF", "Center")
        else:
            g.link(x, 14, 96, 30, b.add(f"NAV_{p}", f"Pages/{p}/"), p, command=None)


def card(g, x, y, w, h, title):
    g.rect(x, y, w, h, fill=CARD, stroke=EDGE, radius=8)
    g.text(x + 14, y + 12, title, 16, True)


def flow_when(g, x, y, length, name, vertical=False):
    """Flow marks that run along a pipe while `name` is 1 or more, and are not drawn at all below that. (x, y) is
    where the flow starts; a negative length runs left (up when vertical)."""
    if length < 0:                                  # Graphic.flow places its box from (x, y) on: give it the far end
        x, y = (x, y + length) if vertical else (x + length, y)
    g.flow(x, y, length, name, vertical=vertical, colour=FLOWC, thick=4)
    it = g.items[-1]
    g.items[-1] = it.replace('<Component Clip="True"', '<Component Clip="True" Visibility="Hidden"', 1).replace(
        "<Group>", g.visible_by(name) + "<Group>", 1)


def hx(g, x, y, w, h):
    """Plate heat exchanger: a rectangle with a diagonal."""
    g.rect(x, y, w, h, fill="#F8F9FA", stroke="#3C4043", sw=2)
    g.line(x, y + h, x + w, y, "#3C4043", 2)


def bowtie(g, cx, cy, s, name, label_val=None):
    """Two-way valve as a bow-tie (two triangles tip to tip) with an actuator stem; green while open (>= 1 %)."""
    g.polygon([(cx - s, cy - s * 0.7), (cx, cy), (cx - s, cy + s * 0.7)], fill="#BDC1C6", stroke="#3C4043", bind=name,
              on="#34A853", off="#BDC1C6")
    g.polygon([(cx + s, cy - s * 0.7), (cx, cy), (cx + s, cy + s * 0.7)], fill="#BDC1C6", stroke="#3C4043", bind=name,
              on="#34A853", off="#BDC1C6")
    g.line(cx, cy, cx, cy - s * 1.3, "#3C4043", 2)
    g.rect(cx - s * 0.7, cy - s * 2.1, s * 1.4, s * 0.8, fill="#E8EAED", stroke="#3C4043")


def temp_box(g, x, y, w, h, name, lo=50.0, ok=55.0, size=16, unit=DEG):
    """Value in a box coloured against two limits: >= ok green, lo .. ok amber, < lo red (DHW returns)."""
    items = [f'<Rectangle Fill="#F1F3F4" Height="{h}" Left="0" RadiusX="4" RadiusY="4" Stroke="#9AA0A6" StrokeWidth="1" '
             f'Top="0" Width="{w}"/>',
             f'<Text FontFamily="Arial" FontSize="{size}" FontWeight="Bold" HorizontalAlign="Center" Left="{w / 2}" '
             f'Stroke="{INK}" Top="{(h - size) / 2 - 1:.1f}">--</Text>']
    g.multi(x, y, w, h, {"A": name}, items,
            f'var f=A>={ok}?"#D5EFDB":(A>={lo}?"#FDE7C2":"#F9CFCB");var k=A>={ok}?"{OKC}":(A>={lo}?"#9A4A00":"{ALM}");'
            f'el("Rectangle",0).setAttribute("Fill",f);var t=el("Text",0);t.setAttribute("Stroke",k);'
            f't.setAttribute("Content",A.toFixed(1)+" {unit}");')


def label_value(g, b, x, y, label, bind, target, dec=1, unit="", size=15, dx=150, colour=VAL):
    g.text(x, y + (size - 12) / 2 + 1, label, 12, False, INK2)
    g.value(x + dx, y, b.add(bind, target), dec, unit, size, colour)


# ---------------------------------------------------------------------------------------------------------------------
from make_substation import CURVE, RISERS                                                   # noqa: E402

PX0, PY0, PW_, PH_ = 84, 150, 540, 320                  # curve plot box
OT_R, TS_R = (-30.0, 25.0), (10.0, 80.0)
cx_ = lambda ot: PX0 + (ot - OT_R[0]) * PW_ / (OT_R[1] - OT_R[0])
cy_ = lambda ts: PY0 + PH_ - (ts - TS_R[0]) * PH_ / (TS_R[1] - TS_R[0])
KY = PH_ / (TS_R[1] - TS_R[0])                          # px per K on the supply axis


def heating():
    g, b = Graphic(W, Hh, background=BG), Binds()
    t = lambda x, y, s, size=12, bold=False, colour=INK, align="Left": g.text(x, y, s, size, bold, colour, align)
    t(24, 18, "Heating - curve, shift and substation", 22, True)
    nav(g, b, "Heating")
    t(24, 50, "Supply set value = heating curve (filtered outdoor) + shift from the apartments + manual shift, held "
      "within its limits. Flow marks run only while the pump runs.", 12, False, INK2)
    # --- the curve -----------------------------------------------------------------------------------------------
    card(g, 16, 86, 640, 474, "Heating curve")
    g.rect(PX0, PY0, PW_, PH_, fill="#FBFBFC", stroke="#C9CED6")
    for ot in range(-30, 26, 5):
        x = cx_(ot)
        g.line(x, PY0, x, PY0 + PH_, "#E8EAED" if ot else "#BDC1C6", 1)
        t(x, PY0 + PH_ + 6, f"{ot:+d}" if ot else "0", 11, False, GREY, "Center")
    for ts in range(10, 81, 10):
        y = cy_(ts)
        g.line(PX0, y, PX0 + PW_, y, "#E8EAED", 1)
        t(PX0 - 6, y - 7, str(ts), 11, False, GREY, "Right")
    t(PX0 + PW_ / 2, PY0 + PH_ + 24, "outdoor, filtered (" + DEG + ")", 12, False, INK2, "Center")
    t(PX0 - 50, PY0 - 22, "supply (" + DEG + ")", 12, False, INK2)
    # limits TS_Min / TS_Max as thin lines that follow their values
    for nm, sig in (("LIM_LO", "TV1/TS_Min"), ("LIM_HI", "TV1/TS_Max")):
        g.multi(PX0, PY0, PW_, PH_, {"A": b.add(nm, SUB + sig)},
                [f'<Line Stroke="#9AA0A6" StrokeWidth="1.5" X1="0" X2="{PW_}" Y1="0" Y2="0"/>',
                 f'<Text FontFamily="Arial" FontSize="11" FontWeight="Normal" HorizontalAlign="Right" Left="{PW_ - 4}" '
                 f'Stroke="{GREY}" Top="0">limit</Text>'],
                f'var y={PH_}-(A-({TS_R[0]}))*{KY:.4f};if(y<0)y=0;if(y>{PH_})y={PH_};var l=el("Line",0);'
                f'l.setAttribute("Y1",y);l.setAttribute("Y2",y);var t=el("Text",0);t.setAttribute("Top",'
                f'{"y+3" if nm == "LIM_LO" else "y-15"});t.setAttribute("Content","limit "+A.toFixed(0));')
    # the shifted curve: the same line moved up / down by shift + manual shift
    sh_items = []
    for (x1, y1), (x2, y2) in zip(CURVE, CURVE[1:]):
        sh_items.append(f'<Line Stroke="#F29900" StrokeWidth="3" X1="{cx_(x1) - PX0:.1f}" X2="{cx_(x2) - PX0:.1f}" '
                        f'Y1="{cy_(y1) - PY0:.1f}" Y2="{cy_(y2) - PY0:.1f}"/>')
    g.multi(PX0, PY0, PW_, PH_, {"A": b.add("H_Shift", "Bldg/Comp/Shift"), "B": b.add("H_ShMan", SUB + "TV1/Shift_Man")},
            sh_items, f'c.setAttribute("Top",{PY0}-(A+B)*{KY:.4f});')
    for (x1, y1), (x2, y2) in zip(CURVE, CURVE[1:]):
        g.line(cx_(x1), cy_(y1), cx_(x2), cy_(y2), "#174EA6", 3)
    for x, y in CURVE:
        g.items.append(f'<Ellipse Fill="#174EA6" Height="7" Left="{cx_(x) - 3.5:.1f}" Stroke="None" Top="{cy_(y) - 3.5:.1f}" '
                       f'Width="7"/>')
    # the present point: set value at the filtered outdoor temperature, and the measured supply as a ring
    pt = [f'<Line Stroke="#D93025" StrokeWidth="1" X1="0" X2="0" Y1="{PH_}" Y2="0"/>',
          f'<Line Stroke="#D93025" StrokeWidth="1" X1="0" X2="0" Y1="0" Y2="0"/>',
          f'<Ellipse Fill="None" Height="18" Left="0" Stroke="#3C4043" StrokeWidth="2" Top="0" Width="18"/>',
          f'<Ellipse Fill="#D93025" Height="12" Left="0" Stroke="#FFFFFF" StrokeWidth="1.5" Top="0" Width="12"/>',
          f'<Text FontFamily="Arial" FontSize="13" FontWeight="Bold" Left="0" Stroke="#B3261E" Top="0">--</Text>']
    g.multi(PX0, PY0, PW_, PH_, {"A": b.add("H_OTF", SUB + "Outdoor/OT_F"), "B": b.add("H_TSSP", SUB + "TV1/TS_SP"),
                                 "C": b.add("H_TSG", SUB + "TV1/TS_Good")}, pt,
            f'var k={PW_}/({OT_R[1]}-({OT_R[0]}));var x=(A-({OT_R[0]}))*k;if(x<0)x=0;if(x>{PW_})x={PW_};'
            f'var ys={PH_}-(B-({TS_R[0]}))*{KY:.4f};var ym={PH_}-(C-({TS_R[0]}))*{KY:.4f};'
            f'var v=el("Line",0);v.setAttribute("X1",x);v.setAttribute("X2",x);v.setAttribute("Y2",ys);'
            f'var h=el("Line",1);h.setAttribute("X2",x);h.setAttribute("Y1",ys);h.setAttribute("Y2",ys);'
            f'var r=el("Ellipse",0);r.setAttribute("Left",x-9);r.setAttribute("Top",ym-9);'
            f'var d=el("Ellipse",1);d.setAttribute("Left",x-6);d.setAttribute("Top",ys-6);'
            f'var t=el("Text",0);t.setAttribute("Left",x+12);t.setAttribute("Top",ys-22);'
            f't.setAttribute("Content",B.toFixed(1)+" {DEG}");')
    ly = 524
    g.line(34, ly + 7, 60, ly + 7, "#174EA6", 3); t(66, ly, "curve (no shift)", 12, False, INK2)
    g.line(186, ly + 7, 212, ly + 7, "#F29900", 3); t(218, ly, "curve + shift", 12, False, INK2)
    g.items.append(f'<Ellipse Fill="#D93025" Height="12" Left="324" Stroke="None" Top="{ly + 1}" Width="12"/>')
    t(342, ly, "set value now", 12, False, INK2)
    g.items.append(f'<Ellipse Fill="None" Height="14" Left="446" Stroke="#3C4043" StrokeWidth="2" Top="{ly}" Width="14"/>')
    t(466, ly, "measured supply", 12, False, INK2)
    # --- the shift and its parts ---------------------------------------------------------------------------------
    X, Y = 672, 86
    card(g, X, Y, 632, 474, "Curve shift")
    t(X + 14, Y + 50, "Shift now", 13, False, INK2)
    g.value(X + 120, Y + 42, "H_Shift", 2, "K", 26)
    t(X + 300, Y + 50, "set value", 13, False, INK2)
    g.value(X + 380, Y + 42, "H_TSSP", 1, DEG, 26)
    t(X + 14, Y + 84, "curve", 12, False, INK2); g.value(X + 60, Y + 82, b.add("H_Curve", SUB + "TV1/Curve_SP"), 1, DEG, 14)
    t(X + 140, Y + 84, "+ shift  + manual", 12, False, INK2)
    g.value(X + 250, Y + 82, "H_ShMan", 1, "K", 14)
    t(X + 320, Y + 84, "outdoor now / filtered / 24 h", 12, False, INK2)
    g.value(X + 320, Y + 102, b.add("H_OT", "Site/Env/OT"), 1, DEG, 14)
    g.value(X + 410, Y + 102, "H_OTF", 1, DEG, 14)
    g.value(X + 500, Y + 102, b.add("H_OT24", SUB + "Outdoor/OT_24h"), 1, DEG, 14)
    g.line(X + 14, Y + 132, X + 618, Y + 132, EDGE, 1)
    # parts: label, value, explanation; chips on the right
    rows = [("Room compensation", "Bldg/Comp/Shift_Comp", "3 K/K x (target - building), filtered 2 h, 1 K/h, -6..+6 K"),
            ("Solar", "Bldg/Comp/Shift_Solar", "south warmer than north by > 1 K, 10..17 h"),
            ("Night setback / boost", "Bldg/Comp/Shift_Night", "23..05 h -4 K (off by default), boost 05..07 h")]
    y = Y + 146
    for k, (lab, sig, expl) in enumerate(rows):
        t(X + 14, y + 4, lab, 14, True)
        g.value(X + 200, y, b.add("H_" + sig.split("/")[-1], sig), 2, "K", 18)
        t(X + 14, y + 26, expl, 11, False, GREY)
        y += 50 if k else 54
    # building error under compensation
    ey = Y + 146 + 4
    t(X + 300, ey, "building", 12, False, INK2); g.value(X + 362, ey - 2, b.add("H_TB", "Bldg/Agg/T_Bldg"), 1, DEG, 14)
    t(X + 440, ey, "target", 12, False, INK2); g.value(X + 486, ey - 2, b.add("H_TT", "Bldg/Comp/T_Target"), 1, DEG, 14)
    g.multi(X + 300, ey + 18, 300, 18, {"A": "H_TT", "B": "H_TB"},
            [f'<Text FontFamily="Arial" FontSize="12" FontWeight="Bold" Left="0" Stroke="{INK}" Top="0">--</Text>'],
            'var t=el("Text",0);if(B<-90){t.setAttribute("Content","building error: no value");'
            't.setAttribute("Stroke","#5F6368");}else{var e=A-B;t.setAttribute("Content","building error "+'
            '(e>0?"+":"")+e.toFixed(2)+" K ("+(e>0?"too cold":"too warm")+")");t.setAttribute("Stroke","#202124");}')
    sy = Y + 146 + 54 + 4
    g.chip(X + 300, sy, 110, 20, b.add("H_SolHold", "Bldg/Comp/Solar_Hold"), "solar active", "#F29900")
    t(X + 420, sy + 3, "south - north", 12, False, INK2)
    g.value(X + 510, sy + 1, b.add("H_SoldT", "Bldg/Comp/Solar_dT"), 1, "K", 14)
    ny = sy + 50
    g.chip(X + 300, ny, 90, 20, b.add("H_Setback", "Bldg/Comp/Setback_On"), "setback", "#5F6368")
    g.chip(X + 398, ny, 120, 20, b.add("H_Boost", "Bldg/Comp/Boost_On"), "morning boost", "#9A4A00")
    g.state(X + 526, ny + 2, b.add("H_SbEn", "Bldg/Comp/Setback_Enable"), "enabled", "not enabled", 12, OKC, GREY)
    g.line(X + 14, Y + 304, X + 618, Y + 304, EDGE, 1)
    # guard and validity
    gy = Y + 316
    t(X + 14, gy, "Cold guard", 14, True)
    t(X + 14, gy + 22, "while 3 or more apartments are below 20 " + DEG + " the shift may not step down",
      11, False, GREY)
    t(X + 300, gy + 2, "below 20 " + DEG, 12, False, INK2)
    g.value(X + 380, gy, b.add("H_NBelow", "Bldg/Agg/N_Below"), 0, "apartments", 14)
    g.chip(X + 14, gy + 44, 250, 24, b.add("H_Guard", "Bldg/Agg/Guard"), "GUARD ON: shift held, no step down",
           "#6A1B9A", size=12)
    vy = gy + 84
    t(X + 14, vy, "Valid apartments", 12, False, INK2)
    g.value(X + 130, vy - 2, b.add("H_NV", "Bldg/Agg/N_Valid"), 0, "", 14)
    g.value(X + 170, vy - 2, b.add("H_VP", "Bldg/Agg/Valid_Pct"), 0, "% (60 % needed)", 14, INK2, False)
    g.state(X + 340, vy, b.add("H_CompOK", "Bldg/Comp/Comp_OK"), "compensation active", "compensation off", 13,
            OKC, ALM)
    g.alarm_state(X + 14, vy + 30, b.add("H_AFew", "Bldg/Alarms/Alm_Few_Valid"), 16)
    t(X + 38, vy + 31, "too few valid apartment sensors (shift 0)", 12)
    # --- substation schematic --------------------------------------------------------------------------------------
    card(g, 16, 576, 900, 308, "Substation - heating circuit")
    YS, YR, HXL, HXR = 652, 820, 360, 440
    tv1 = b.add("H_TV1", SUB + "TV1/TV1_Cmd")
    p1 = b.add("H_P1", SUB + "TV1/P1_Cmd")
    g.pipe([(36, YS), (HXL, YS)], HOT); g.pipe([(HXL, YR), (36, YR)], COLDP)
    g.pipe([(HXR, YS), (800, YS)], HOT); g.pipe([(800, YR), (HXR, YR)], COLDP)
    flow_when(g, 36, YS - 2, 146, tv1); flow_when(g, 218, YS - 2, 142, tv1); flow_when(g, HXL, YR - 2, -(HXL - 36), tv1)
    flow_when(g, HXR, YS - 2, 156, p1); flow_when(g, 642, YS - 2, 158, p1); flow_when(g, 800, YR - 2, -(800 - HXR), p1)
    hx(g, HXL, 630, HXR - HXL, 212)
    t((HXL + HXR) / 2, 848, "heat exchanger", 11, False, GREY, "Center")
    t(36, 626, "district heating in", 12, False, INK2)
    t(36, 830, "district heating out", 12, False, INK2)
    bowtie(g, 200, YS, 16, tv1)
    t(226, 616, "TV1", 13, True); g.value(260, 614, tv1, 0, "%", 15)
    # primary side values between the pipes
    t(36, 686, "primary valve", 12, False, INK2)
    g.text_by(36, 704, b.add("H_Mode", SUB + "TV1/TV1_Mode"), [(1, "PI on the supply", OKC), (0, "not controlling", GREY)],
              13, default="-")
    g.chip(200, 702, 80, 20, b.add("H_Man", SUB + "TV1/TV1_Man"), "MANUAL", "#9A4A00", on=0)
    t(36, 744, "primary return", 12, False, INK2)
    g.value(36, 760, b.add("H_TRP", SUB + "Inputs/TRP"), 1, DEG, 18)
    t(130, 764, "limit", 12, False, INK2); g.value(166, 762, b.add("H_TRPLim", SUB + "TV1/TRP_Limit"), 0, DEG, 14)
    # secondary side
    g.items.append(f'<Ellipse Fill="#FFFFFF" Height="10" Left="495" Stroke="#3C4043" StrokeWidth="2" Top="{YS - 5}" Width="10"/>')
    t(470, 598, "supply", 12, False, INK2)
    g.value_or_fault(470, 612, b.add("H_TS", SUB + "Inputs/TS"), b.add("H_TSBad", SUB + "TV1/TS_Bad"), 1, DEG, 18,
                     INK, w=110)
    g.pump(598, YS - 22, p1, d=44, direction="right")
    t(620, 604, "P1", 13, True, INK, "Center")
    g.state(598, 680, p1, "running", "stopped", 13, OKC, GREY)
    t(470, 686, "set value", 12, False, INK2); g.value(470, 702, "H_TSSP", 1, DEG, 18)
    g.chip(470, 740, 200, 22, b.add("H_HL", SUB + "TV1/HL_Trip"), "HIGH LIMIT 75 " + DEG + ": TV1 SHUT", ALM, size=12)
    g.chip(680, 740, 100, 22, b.add("H_Ex", SUB + "TV1/Ex_Run"), "exercise", "#00796B", size=12)
    t(600, 768, "return", 12, False, INK2)
    g.value(600, 784, b.add("H_TR", SUB + "Inputs/TR"), 1, DEG, 18)
    g.rect(800, 626, 100, 220, fill="#F1F3F4", stroke="#5F6368", radius=6)
    t(850, 704, "Radiators", 13, True, INK, "Center")
    t(850, 724, "30 apartments", 11, False, GREY, "Center")
    t(850, 742, "5 floors", 11, False, GREY, "Center")
    # --- state and alarms ------------------------------------------------------------------------------------------
    X, Y = 932, 576
    card(g, X, Y, 372, 308, "Circuit state and alarms")
    g.state(X + 14, Y + 44, b.add("H_HeatOn", SUB + "TV1/Heat_On"), "HEATING ON", "heating off", 18, OKC, GREY)
    g.chip(X + 180, Y + 44, 176, 24, b.add("H_Summer", SUB + "Outdoor/Summer"), "SUMMER: circuit off", "#5F6368", size=12)
    t(X + 14, Y + 80, "summer when the 24 h mean > 17, back < 15 " + DEG, 11, False, GREY)
    t(X + 14, Y + 96, "exercise in summer: Monday 10:00, pump 5 min", 11, False, GREY)
    al = [("Alm_HL", "high limit 75 " + DEG + " tripped (latched)"), ("Alm_TS", "supply sensor fault"),
          ("Alm_TRP", "primary return high (> 45 " + DEG + ", 1 h)")]
    for k, (n, lab) in enumerate(al):
        g.alarm_state(X + 14, Y + 124 + k * 28, b.add("H_" + n, SUB + "Alarms/" + n), 16)
        t(X + 38, Y + 125 + k * 28, lab, 12)
    g.chip(X + 14, Y + 210, 230, 22, b.add("H_HLAct", SUB + "TV1/HL_Acting"), "high limit overrides the valve", ALM)
    t(X + 14, Y + 244, "Trend (TGML draws no curve):", 11, False, GREY)
    g.link(X + 14, Y + 262, 220, 30, b.add("H_Trend", "Logs/HeatChart/"), "Supply and outdoor trend",
           command="OpenInNewWindow")
    return g, b


# ---------------------------------------------------------------------------------------------------------------------
def water(apts):
    g, b = Graphic(W, Hh, background=BG), Binds()
    t = lambda x, y, s, size=12, bold=False, colour=INK, align="Left": g.text(x, y, s, size, bold, colour, align)
    t(24, 18, "Water - main meter, night minimum, leaks", 22, True)
    nav(g, b, "Water")
    t(24, 50, "Main meter of the building against the apartment meters; leaks found by the apartments' own leak "
      "watch. An apartment leak never shuts the main valve.", 12, False, INK2)
    W_ = SUB + "Water/"
    # main meter
    card(g, 16, 86, 420, 300, "Main meter")
    t(30, 128, "Flow now", 13, False, INK2); g.value(150, 120, b.add("W_Flow", W_ + "Main_Flow"), 0, "l/h", 26)
    for k, (lab, sig) in enumerate((("Today", "Main_Day"), ("This month", "Main_Month"), ("Last month", "Main_Last_Month"),
                                    ("Hot water make-up today", "DHW_Day"))):
        label_value(g, b, 30, 168 + k * 30, lab, "W_" + sig, W_ + sig, 0, "l", 16, dx=170)
    t(30, 296, "Trends (TGML draws no curve):", 11, False, GREY)
    g.link(30, 314, 180, 30, b.add("W_TrFlow", "Logs/WaterChart/"), "Flow, 24 h", command="OpenInNewWindow")
    g.link(222, 314, 196, 30, b.add("W_TrNight", "Logs/NightChart/"), "Night minimum, 30 n.",
           command="OpenInNewWindow")
    # billing
    card(g, 452, 86, 420, 300, "Apartments against the main meter")
    label_value(g, b, 466, 128, "Apartments today", "W_AptDay", "Bldg/Agg/W_Day_Apts", 0, "l", 16, dx=190)
    label_value(g, b, 466, 158, "Apartments this month", "W_AptMon", "Bldg/Agg/W_Month_Apts", 0, "l", 16, dx=190)
    label_value(g, b, 466, 188, "Main this month", "W_Main_Month", W_ + "Main_Month", 0, "l", 16, dx=190)
    t(466, 236, "Difference", 13, False, INK2)
    g.value(656, 228, b.add("W_Bill", "Bldg/Agg/Billing_Diff"), 2, "%", 26)
    g.level_lamp(630, 236, "W_Bill", 5.0, d=16, below=OKC, above="#F29900")
    t(466, 274, "(main - apartments) / main, this month: common use and", 11, False, GREY)
    t(466, 290, "meter under-registration; 0..5 % expected.", 11, False, GREY)
    # night minimum
    card(g, 888, 86, 416, 300, "Night minimum (02:00 - 05:00)")
    t(902, 128, "Last night", 13, False, INK2); g.value(1022, 120, b.add("W_NMin", W_ + "Night_Min"), 1, "l/h", 26)
    t(902, 158, "lowest 15-min flow of the night: a drip or a running", 11, False, GREY)
    t(902, 174, "toilet anywhere keeps it above zero", 11, False, GREY)
    label_value(g, b, 902, 202, "Limit", "W_NLim", W_ + "Night_Limit", 0, "l/h", 16, dx=170)
    label_value(g, b, 902, 232, "Nights above, in a row", "W_NHigh", W_ + "Nights_High", 0, "", 16, dx=170)
    t(1112, 234, "alarm at", 12, False, INK2)
    g.value(1166, 232, b.add("W_NCnt", W_ + "Night_Count"), 0, "", 16)
    g.alarm_state(902, 272, b.add("W_ANight", SUB + "Alarms/Alm_Night"), 18)
    t(928, 274, "night minimum high on 3 nights", 13)
    g.chip(902, 304, 250, 24, b.add("W_NAlm", W_ + "Night_Min_High"), "NIGHT FLOW: check the leak list", "#9A4A00",
           size=12)
    # burst and main valve
    card(g, 16, 402, 420, 482, "Building burst and main valve")
    g.alarm_state(30, 446, b.add("W_ABurst", SUB + "Alarms/Alm_Burst"), 18)
    t(56, 448, "building flow above the burst limit", 13)
    t(56, 470, "limit", 12, False, INK2); g.value(96, 468, b.add("W_BLim", W_ + "Burst_Limit"), 1, "l/s", 14)
    t(170, 470, "for", 12, False, INK2); g.value(196, 468, b.add("W_BDly", W_ + "Burst_Delay"), 0, "s", 14)
    g.chip(30, 498, 390, 30, b.add("W_Burst", W_ + "Main_Burst"), "BUILDING BURST", ALM, size=14)
    # main valve: pipe with a bow-tie, green open, grey shut
    vy = 590
    g.pipe([(40, vy), (412, vy)], COLDP)
    flow_when(g, 40, vy - 2, 186, "W_Flow"); flow_when(g, 246, vy - 2, 166, "W_Flow")
    bowtie(g, 236, vy, 18, b.add("W_VCmd", W_ + "Main_Valve_Cmd"))
    t(40, 560, "water main", 12, False, INK2)
    t(262, 548, "main valve", 13, True)
    g.state(262, 566, "W_VCmd", "open", "SHUT", 13, OKC, ALM)
    g.state(30, 622, b.add("W_VEn", W_ + "Main_Valve_En"), "valve enabled: shuts on a building burst",
            "valve not enabled: burst alarm only", 13, OKC, GREY)
    g.chip(30, 650, 390, 30, b.add("W_VShut", W_ + "Main_Valve_Shut"), "MAIN VALVE SHUT (latched)", ALM, size=14)
    t(30, 690, "Opened again only by the operator: Main_Valve_Reset", 11, False, GREY)
    t(30, 706, "(Substation / Sub / Water), never by itself.", 11, False, GREY)
    g.line(30, 734, 422, 734, EDGE, 1)
    t(30, 750, "Apartments with a leak", 13, False, INK2)
    g.value(220, 744, b.add("W_NLeak", "Bldg/Agg/N_Leak"), 0, "", 26)
    t(30, 790, "Apartments in alarm", 13, False, INK2)
    g.value(220, 784, b.add("W_NAlm2", "Bldg/Agg/N_Alarm"), 0, "", 26)
    # leak list: one row per apartment of the stage, two columns of up to 15
    LX, LY, LW = 452, 402, 852
    card(g, LX, LY, LW, 482, "Leak list (apartment leak watch)")
    t(LX + 300, LY + 15, "now", 12, False, INK2)
    g.multi(LX + 330, LY + 13, 120, 18, {"A": b.add("NOW_H", SUB + "DHW/Sim_Time_H")},
            [f'<Text FontFamily="Arial" FontSize="13" FontWeight="Bold" Left="0" Stroke="{INK}" Top="0">--</Text>'],
            HM_JS + 'el("Text",0).setAttribute("Content",hm(A));')
    TYPES = [(0, "no leak", GREY), (1, "night flow", "#9A4A00"), (2, "running", ALM), (3, "BURST", ALM),
             (4, "SENSOR WET", ALM)]
    cols = [("apt.", 0), ("type", 52), ("since", 172), ("lost", 336)]
    for c in range(2 if len(apts) > 15 else 1):
        for lab, dx in cols:
            t(LX + 14 + c * 420 + dx, LY + 42, lab, 11, True, GREY)
    for i, a in enumerate(apts):
        c, r = divmod(i, 15)
        x, y = LX + 14 + c * 420, LY + 60 + r * 28
        P = f"{AF}/{a['id']}/Apt/Leak/"
        ty = b.add(f"{a['id']}_LT", P + "Leak_Type")
        g.rect_by(x - 6, y - 3, 410, 26, ty, {0: "#FFFFFF", 1: "#FDE7C2", 2: "#F9CFCB", 3: "#F9CFCB", 4: "#F9CFCB"},
                  stroke="#E8EAED", radius=3)
        t(x, y + 2, a["id"], 14, True)
        g.text_by(x + 52, y + 3, ty, TYPES, 13, default="-")
        g.multi(x + 172, y + 3, 230, 18, {"A": b.add(f"{a['id']}_LS", P + "Leak_Since"), "B": "NOW_H", "C": ty,
                                          "D": b.add(f"{a['id']}_LL", P + "Leak_Lost")},
                [f'<Text FontFamily="Arial" FontSize="13" FontWeight="Normal" Left="0" Stroke="{INK}" Top="0">-</Text>',
                 f'<Text FontFamily="Arial" FontSize="13" FontWeight="Bold" HorizontalAlign="Right" Left="222" '
                 f'Stroke="{INK}" Top="0">-</Text>'],
                HM_JS + 'var s=el("Text",0),l=el("Text",1);if(C<0.5){s.setAttribute("Content","-");'
                'l.setAttribute("Content","-");}else{var ago=B-A;s.setAttribute("Content",hm(A)+'
                '(ago>=0?" ("+ago.toFixed(1)+" h ago)":""));l.setAttribute("Content",D.toFixed(0)+" l");}')
    if len(apts) <= 15:
        t(LX + 434, LY + 60, "Only the apartments of this stage are listed.", 11, False, GREY)
    return g, b


# ---------------------------------------------------------------------------------------------------------------------
def dhw():
    g, b = Graphic(W, Hh, background=BG), Binds()
    t = lambda x, y, s, size=12, bold=False, colour=INK, align="Left": g.text(x, y, s, size, bold, colour, align)
    t(24, 18, "Domestic hot water - risers and disinfection", 22, True)
    nav(g, b, "DHW")
    t(24, 50, "Circulation returns of the six risers: green 55 " + DEG + " and above, amber below 55 (legionella risk), "
      "red below 50 (high). Flow marks run only while the circulation pump runs.", 12, False, INK2)
    D = SUB + "DHW/"
    p2 = b.add("D_P2", D + "P2_Cmd")
    card(g, 16, 86, 900, 560, "Riser diagram")
    HY, CY, HXX = 214, 560, 50
    HXT, HXB = 236, 500                                  # exchanger top / bottom; three house-side connections:
    HXM, RX = (HXT + HXB) / 2, 150                       # hot out at the top, circulation return at mid-height,
    xs = [240 + i * 108 for i in range(len(RISERS))]     # cold water make-up into the bottom
    hx(g, HXX, HXT, 60, HXB - HXT)
    t(88, 506, "exchanger", 11, False, GREY)
    g.pipe([(80, HXT), (80, HY), (xs[-1], HY)], HOT)
    for x in xs:
        g.pipe([(x, HY), (x, CY)], HOT)
    g.pipe([(xs[-1], CY), (RX, CY), (RX, HXM), (HXX + 60, HXM)], "#F29900")
    g.pipe([(80, 636), (80, HXB)], COLDP)
    flow_when(g, 78, HXT - 2, -(HXT - HY - 4), p2, vertical=True)
    flow_when(g, 82, HY - 2, xs[-1] - 82, p2)
    for x in xs:
        flow_when(g, x - 2, HY + 4, CY - HY - 8, p2, vertical=True)
    flow_when(g, xs[-1], CY - 2, -(xs[-1] - 217), p2); flow_when(g, 173, CY - 2, -(173 - RX - 2), p2)
    flow_when(g, RX - 2, CY - 4, -(CY - HXM - 6), p2, vertical=True)
    flow_when(g, RX - 2, HXM - 2, -(RX - 2 - HXX - 60), p2)
    g.pump(173, CY - 22, p2, d=44, direction="left")
    t(195, 498, "P2", 13, True, INK, "Center")
    g.state(168, 514, p2, "running", "stopped", 12, OKC, GREY)
    t(160, HXM - 30, "circulation", 11, False, GREY)
    t(160, HXM - 16, "return", 11, False, GREY)
    t(90, 584, "cold water", 12, True, COLDP)
    t(90, 602, "make-up today", 11, False, GREY)
    g.value(90, 616, b.add("D_ColdDay", SUB + "Water/DHW_Day"), 0, "l", 13)
    # supply temperature and set value
    t(124, 120, "supply", 12, False, INK2)
    g.value_or_fault(124, 136, b.add("D_TDHW", SUB + "Inputs/TDHW"), b.add("D_TBad", D + "TDHW_Bad"), 1, DEG, 22, INK,
                     w=110)
    t(124, 168, "set", 12, False, INK2); g.value(154, 166, b.add("D_SP", D + "DHW_SP_Act"), 1, DEG, 14)
    t(124, 188, "valve TV2", 11, False, GREY); g.value(186, 186, b.add("D_TV2", D + "TV2_Cmd"), 0, "%", 12, INK2, False)
    for x, r in zip(xs, RISERS):
        t(x, 150, "Riser", 11, False, GREY, "Center")
        t(x, 166, r, 16, True, INK, "Center")
        st, side = r.split("-")
        t(x + 8, HY + 12, f"stair {st}", 11, False, GREY)
        t(x + 8, HY + 26, "north" if side == "N" else "south", 11, False, GREY)
        t(x + 10, 452, "return", 11, False, INK2)
        temp_box(g, x + 8, 468, 88, 30, b.add(f"D_R{st}{side}", SUB + f"Inputs/R_{st}{side}"))
    t(300, 600, "return:", 12, False, INK2)
    for k, (f, k2, lab) in enumerate((("#D5EFDB", OKC, "55 " + DEG + " and above"), ("#FDE7C2", "#9A4A00", "50 .. 55"),
                                      ("#F9CFCB", ALM, "below 50 " + DEG))):
        g.rect(352 + k * 150, 598, 16, 16, fill=f, stroke="#9AA0A6", radius=3)
        t(374 + k * 150, 600, lab, 12, False, k2)
    # last disinfection (log)
    card(g, 16, 662, 900, 222, "Last thermal disinfection (log)")
    heads = [("start", 30), ("end", 200), ("duration", 360), ("lowest return", 480), ("result", 640), ("runs", 790)]
    for lab, dx in heads:
        t(16 + dx, 706, lab, 12, False, INK2)
    g.multi(46, 724, 460, 26, {"A": b.add("D_LStart", D + "Dis_Last_Start"), "B": b.add("D_LEnd", D + "Dis_Last_End"),
                               "C": b.add("NOW_H", D + "Sim_Time_H"), "N": b.add("D_Cnt", D + "Dis_Count")},
            [f'<Text FontFamily="Arial" FontSize="20" FontWeight="Bold" Left="{dx - 30}" Stroke="{VAL}" Top="0">-</Text>'
             for dx in (30, 200, 360)],
            HM_JS + 'var a=el("Text",0),e=el("Text",1),d=el("Text",2);if(N<0.5){a.setAttribute("Content","none yet");'
            'e.setAttribute("Content","-");d.setAttribute("Content","-");}else{a.setAttribute("Content",hm(A));'
            'e.setAttribute("Content",hm(B));d.setAttribute("Content",((B-A)*60).toFixed(0)+" min");}')
    g.multi(46, 752, 300, 18, {"A": "D_LEnd", "C": "NOW_H", "N": "D_Cnt"},
            [f'<Text FontFamily="Arial" FontSize="12" FontWeight="Normal" Left="0" Stroke="{GREY}" Top="0">-</Text>'],
            'var t=el("Text",0);t.setAttribute("Content",N<0.5?"":"ended "+(C-A).toFixed(1)+" h ago");')
    g.value(496, 724, b.add("D_LLow", D + "Dis_Last_Low"), 1, DEG, 20)
    g.text_by(656, 724, b.add("D_LRes", D + "Dis_Last_Result"), [(0, "none yet", GREY), (1, "PASSED", OKC),
                                                                  (2, "FAILED", ALM)], 20, default="-")
    g.value(806, 724, "D_Cnt", 0, "", 20)
    t(46, 788, "Pass: every riser return above 60 " + DEG + " for 10 min; fail: not within 2 h. The rows are also in "
      "the trend logs of these values.", 11, False, GREY)
    t(46, 806, "Weekly run:", 12, False, INK2)
    g.text_by(126, 805, b.add("D_Day", D + "Dis_Day"), [(1, "Monday", INK), (2, "Tuesday", INK), (3, "Wednesday", INK),
                                                        (4, "Thursday", INK), (5, "Friday", INK), (6, "Saturday", INK),
                                                        (7, "Sunday", INK)], 13, default="-")
    g.multi(212, 805, 60, 18, {"A": b.add("D_Hour", D + "Dis_Hour")},
            [f'<Text FontFamily="Arial" FontSize="13" FontWeight="Bold" Left="0" Stroke="{INK}" Top="0">-</Text>'],
            HM_JS + 'el("Text",0).setAttribute("Content",hm(A));')
    g.state(280, 806, b.add("D_En", D + "Dis_Enable"), "enabled", "DISABLED", 13, OKC, ALM)
    g.link(46, 836, 260, 30, b.add("D_Trend", "Logs/DhwChart/"), "Trend: supply and lowest return",
           command="OpenInNewWindow")
    t(316, 845, "(TGML draws no curve: the button opens the trend chart)", 11, False, GREY)
    # legionella and disinfection state
    X, Y = 932, 86
    card(g, X, Y, 372, 798, "Legionella and disinfection")
    t(X + 14, Y + 50, "Lowest return", 13, False, INK2)
    temp_box(g, X + 150, Y + 40, 130, 36, b.add("D_RMin", D + "R_Min"), size=22)
    al = [("Alm_Leg", "return below 55 " + DEG + " for 1 h"), ("Alm_Leg_Hi", "return below 50 " + DEG + " for 30 min"),
          ("Alm_Dis_Fail", "disinfection failed"), ("Alm_TDHW", "supply sensor fault (TV2 shut)")]
    for k, (n, lab) in enumerate(al):
        g.alarm_state(X + 14, Y + 98 + k * 30, b.add("D_" + n, SUB + "Alarms/" + n), 18)
        t(X + 42, Y + 100 + k * 30, lab, 13)
    g.line(X + 14, Y + 226, X + 358, Y + 226, EDGE, 1)
    t(X + 14, Y + 240, "Thermal disinfection", 15, True)
    g.text_by(X + 14, Y + 268, b.add("D_State", D + "Dis_State"),
              [(0, "idle, no run yet", GREY), (1, "RUNNING: heating up to 65 " + DEG, "#B3261E"),
               (2, "RUNNING: holding above 60 " + DEG, "#B3261E"), (3, "idle, last run passed", OKC),
               (4, "idle, LAST RUN FAILED", ALM)], 16, default="-")
    g.chip(X + 14, Y + 300, 344, 50, b.add("D_Active", D + "Dis_Active"), "SCALD RISK: hot water up to 65 " + DEG,
           "#B3261E", size=16)
    t(X + 14, Y + 366, "running for", 12, False, INK2)
    mins = ('var t=el("Text",0);t.setAttribute("Content",(A/60).toFixed(0)+" min");')
    g.multi(X + 150, Y + 362, 120, 22, {"A": b.add("D_RunT", D + "Dis_Run_T")},
            [f'<Text FontFamily="Arial" FontSize="18" FontWeight="Bold" Left="0" Stroke="{VAL}" Top="0">-</Text>'], mins)
    t(X + 14, Y + 396, "all above 60 " + DEG + " for", 12, False, INK2)
    g.multi(X + 150, Y + 392, 120, 22, {"A": b.add("D_HoldT", D + "Dis_Hold_T")},
            [f'<Text FontFamily="Arial" FontSize="18" FontWeight="Bold" Left="0" Stroke="{VAL}" Top="0">-</Text>'], mins)
    t(X + 230, Y + 396, "of 10 min", 12, False, INK2)
    t(X + 14, Y + 426, "set value now", 12, False, INK2); g.value(X + 150, Y + 422, "D_SP", 1, DEG, 18)
    t(X + 14, Y + 466, "Start a run now: write 1 to Dis_Start", 11, False, GREY)
    t(X + 14, Y + 482, "(Substation / Sub / DHW), then 0 again.", 11, False, GREY)
    t(X + 14, Y + 498, "A run stops by itself: pass or 2 h.", 11, False, GREY)
    return g, b


# =====================================================================================================================
def samples_from_model(apts, binds_pages, binds_popup, special):
    """Values for the previews from the offline model: all apartments, two simulated days, then one thermal
    disinfection run to its end (a log row), a few faults injected, and a second disinfection started 15 min before
    the values are taken (scald warning on). The building burst limit is lowered to 0.4 l/s and the main valve
    enabled for the preview only, so that the morning peak plus the burst in one apartment shows the building burst
    and the shut main valve. binds_pages = {page: {bind: target}}."""
    from benchlib import Offline
    import test as T_
    b = Offline(apts, fans=True, log=lambda s: None)
    t = type("X", (), {})(); t.b = b; t.set = b.set; t.run = b.run; t.log = lambda s: None
    T_.base(t, [a["id"] for a in apts], hour=6.0, settle=2 * 86400)
    D = "Substation/Sub/DHW/"
    b.set({D + "Dis_Start": 1}); b.run(120); b.set({D + "Dis_Start": 0}); b.run(50 * 60)
    b.set({f"{AF}/{special['window']}/Sim/Test/T_Force": round(b.get(f"{AF}/{special['window']}/Sim/Model/T") - 2.5, 2),
           f"{AF}/{special['stale']}/Sim/Test/Drop": 1, f"{AF}/{special['leak']}/Sim/Test/Leak": 3,
           f"{AF}/{special['batt']}/Sim/Test/Batt_Force": 12, f"{AF}/{special['fault']}/Sim/Test/T_Force": -40,
           "Substation/Sub/Water/Burst_Limit": 0.4, "Substation/Sub/Water/Main_Valve_En": 1})
    b.run(40 * 60)
    b.set({D + "Dis_Start": 1}); b.run(120); b.set({D + "Dis_Start": 0}); b.run(13 * 60)
    vals = {}
    for page, binds in binds_pages.items():
        vals[page] = {name: _get(b, tgt) for name, tgt in binds.items() if not tgt.endswith("/")}
    pops = {}
    for a in (special["pop1"], special["pop2"]):
        pops[a] = {n: _get(b, f"{AF}/{a}/" + t_[2:]) for n, t_ in binds_popup.items() if not t_.endswith("/")}
    return vals, pops


def _get(b, path):
    try:
        v = b.get(path)
    except KeyError:
        return 0
    return v


def check(path):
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
    apts = apartments(ONLY, STAGE)
    ov, ob = overview(apts)
    pp, pb = popup()
    pages = {"Overview": (ov, ob), "Heating": heating(), "Water": water(apts), "DHW": dhw()}
    for name, (g, bm) in list(pages.items()) + [("Popup", (pp, pb))]:
        used = set(g.binds)
        assert used == set(bm.map), ("bind names without target", used - set(bm.map), "unused", set(bm.map) - used)
        out = os.path.join(HERE, f"{name}.tgml")
        g.save(out)
        print(f"{name}.tgml: {g.w} x {g.h}, {check(out)} XML elements, {len(bm.map)} binding points")
    json.dump({"pages": {n: dict(sorted(bm.map.items())) for n, (g, bm) in pages.items()},
               "popup": dict(sorted(pb.map.items()))},
              open(os.path.join(HERE, "hmi_binds.json"), "w"), indent=1, ensure_ascii=False)
    if "--no-preview" in sys.argv:
        return
    from tgml_live_preview import preview
    special = {"window": "A21", "stale": "B32", "leak": "C41", "batt": "A52", "fault": "B11", "pop1": "A21",
               "pop2": "C41"}
    allapts = CFG["apartments"]
    vals, pops = samples_from_model(allapts, {n: bm.map for n, (g, bm) in pages.items()}, pb.map, special)
    outs = []
    for name in pages:
        png = f"{name}_preview{'_style2' if name == 'Overview' and STYLE == 2 else ''}.png"
        preview(os.path.join(HERE, f"{name}.tgml"), vals[name], os.path.join(HERE, png))
        outs.append(png)
    for a, v in pops.items():
        preview(os.path.join(HERE, "Popup.tgml"), v, os.path.join(HERE, f"Popup_preview_{a}.png"))
        outs.append(f"Popup_preview_{a}.png")
    json.dump({"pages": vals, "popups": pops}, open(os.path.join(HERE, "hmi_samples.json"), "w"), indent=0)
    print("previews:", ", ".join(outs))


if __name__ == "__main__":
    main()
