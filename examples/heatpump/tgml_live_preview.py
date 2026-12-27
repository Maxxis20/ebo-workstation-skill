#!/usr/bin/env python3
"""tgml_live_preview.py - render a TGML graphic with SAMPLE VALUES to check a layout offline (SVG, PNG by headless
Chrome). Copied from ../firematrix (itself from ../confroom; dashed strokes). Adapted from ../ahu01/tgml_preview.py, which draws placeholders; this one feeds every bind a value:

    python3 tgml_live_preview.py Page.tgml samples.json out.png [--scale 1.5]
    preview(tgml_path, {bind name: value}, png_path)              # from Python

The graphic's own OnSignalChange scripts run in node with a small DOM (getAttribute / setAttribute /
getParentNode / getElementsByTagName / getChild), and Bind + ConvertValue sets attributes (Fill, Stroke,
Visibility ...), so what is drawn is what the scripts compute. Animations are not run (shown at their start), a
bind without a sample keeps the drawing's own default. Not a faithful EBO renderer: fonts and metrics are
approximate.
"""
import json, os, subprocess, sys, tempfile, xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

JS = r"""
const fs = require('fs');
const [tree, samples] = JSON.parse(fs.readFileSync(0, 'utf8'));
function wrap(n, parent) {
  n.parent = parent;
  n.getAttribute = k => (k in n.attrs ? n.attrs[k] : null);
  n.setAttribute = (k, v) => { n.attrs[k] = String(v); };
  n.getParentNode = () => n.parent;
  n.getElementsByTagName = t => { const out = []; (function walk(e) { for (const c of e.children) { if (c.tag === t) out.push(c); walk(c); } })(n);
                                  return { item: i => out[i] || null, length: out.length }; };
  n.getChild = nm => { let f = null; (function walk(e) { for (const c of e.children) { if (!f && c.attrs.Name === nm) f = c; if (!f) walk(c); } })(n); return f; };
  n.children.forEach(c => wrap(c, n));
}
wrap(tree, null);
global.setValue = () => {}; global.invoke = () => {};
const errors = [];
function run(script, bind, current, v) {
  const fn = script.attrs.OnSignalChange; if (!fn) return;
  try {
    const f = new Function(script.text + '; return ' + fn + ';')();
    f({ getValue: () => v, getTarget: () => bind, getCurrentTarget: () => current, getStatus: () => 0, getUnit: () => '',
        preventDefault: () => {} });
  } catch (e) { errors.push(bind.attrs.Name + ': ' + e.message); }
}
(function walk(e) {
  for (const c of e.children) {
    if (c.tag === 'Bind' && c.attrs.Name in samples) {
      const v = samples[c.attrs.Name], a = c.attrs.Attribute;
      if (a && a !== 'Animation') {
        for (const cv of c.children.filter(x => x.tag === 'ConvertValue')) {
          const k = cv.attrs, n = Number(v);
          if (('SignalEqualTo' in k && n == Number(k.SignalEqualTo)) ||
              ('SignalLessOrEqualTo' in k && n <= Number(k.SignalLessOrEqualTo)) ||
              ('SignalMoreOrEqualTo' in k && n >= Number(k.SignalMoreOrEqualTo))) { e.attrs[a] = k.AttributeValue; break; }
        }
      }
      const s = c.children.find(x => x.tag === 'Script');
      if (s) run(s, c, c, v);
      else if (!a) { const ps = e.children.find(x => x.tag === 'Script' && x.attrs.OnSignalChange); if (ps) run(ps, c, e, v); }
    }
    walk(c);
  }
})(tree);
function strip(n) { return { tag: n.tag, attrs: n.attrs, text: n.text, children: n.children.map(strip) }; }
process.stdout.write(JSON.stringify([strip(tree), errors]));
"""


def to_json(e):
    return {"tag": e.tag, "attrs": dict(e.attrib), "text": (e.text or "") + "".join(c.tail or "" for c in e),
            "children": [to_json(c) for c in e]}


def colour(v):
    return "none" if v in (None, "None", "Transparent") else v


def render(n, out, clips):
    tag, a = n["tag"], n["attrs"]
    if a.get("Visibility") == "Hidden":
        return
    sw = a.get("StrokeWidth", 1)
    if a.get("StrokeDashArray"):
        sw = f'{sw}" stroke-dasharray="{a["StrokeDashArray"]}'
    if tag == "Rectangle":
        out.append(f'<rect x="{a["Left"]}" y="{a["Top"]}" width="{a["Width"]}" height="{a["Height"]}" rx="{a.get("RadiusX", 0)}" '
                   f'fill="{colour(a.get("Fill"))}" stroke="{colour(a.get("Stroke"))}" stroke-width="{sw}"/>')
    elif tag == "Line":
        out.append(f'<line x1="{a["X1"]}" y1="{a["Y1"]}" x2="{a["X2"]}" y2="{a["Y2"]}" stroke="{colour(a.get("Stroke"))}" '
                   f'stroke-width="{sw}"/>')
    elif tag == "Ellipse":
        w, h = float(a["Width"]), float(a["Height"])
        out.append(f'<ellipse cx="{float(a["Left"]) + w / 2}" cy="{float(a["Top"]) + h / 2}" rx="{w / 2}" ry="{h / 2}" '
                   f'fill="{colour(a.get("Fill"))}" stroke="{colour(a.get("Stroke"))}" stroke-width="{sw}"/>')
    elif tag == "Polygon":
        out.append(f'<polygon points="{a["Points"]}" fill="{colour(a.get("Fill"))}" stroke="{colour(a.get("Stroke"))}" '
                   f'stroke-width="{sw}"/>')
    elif tag == "Path":
        out.append(f'<path d="{a["PathData"]}" fill="{colour(a.get("Fill"))}" stroke="{colour(a.get("Stroke"))}" '
                   f'stroke-width="{sw}"/>')
    elif tag == "Text":
        size = float(a.get("FontSize", 12))
        anchor = {"Center": "middle", "Right": "end"}.get(a.get("HorizontalAlign"), "start")
        s = a.get("Content", n["text"].strip())
        out.append(f'<text x="{a["Left"]}" y="{float(a["Top"]) + size * 0.9:.1f}" font-family="Arial" font-size="{size}" '
                   f'font-weight="{"bold" if a.get("FontWeight") == "Bold" else "normal"}" text-anchor="{anchor}" '
                   f'fill="{colour(a.get("Stroke"))}">{escape(s)}</text>')
    elif tag == "Component":
        x, y = float(a.get("Left", 0)), float(a.get("Top", 0))
        cw, ch = float(a.get("ContentWidth", 1)), float(a.get("ContentHeight", 1))
        sx, sy = float(a.get("Width", cw)) / cw, float(a.get("Height", ch)) / ch
        clip = ""
        if a.get("Clip") == "True":
            clips[0] += 1
            out.append(f'<clipPath id="c{clips[0]}"><rect x="0" y="0" width="{cw}" height="{ch}"/></clipPath>')
            clip = f' clip-path="url(#c{clips[0]})"'
        out.append(f'<g transform="translate({x},{y}) scale({sx},{sy})"><g{clip}>')
        for c in n["children"]:
            render(c, out, clips)
        out.append('</g></g>')
    elif tag in ("Group", "Layer", "Tgml"):
        out.append('<g>')
        for c in n["children"]:
            render(c, out, clips)
        out.append('</g>')


def preview(src, samples, png, scale=1.0):
    root = ET.parse(src).getroot()
    r = subprocess.run(["node", "-e", JS], input=json.dumps([to_json(root), samples]), capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stderr)
    tree, errors = json.loads(r.stdout)
    if errors:
        raise SystemExit("script errors:\n  " + "\n  ".join(errors[:20]))
    w, h = int(float(root.get("Width"))), int(float(root.get("Height")))
    out = []
    render(tree, out, [0])
    svg = os.path.splitext(png)[0] + ".svg"
    with open(svg, "w", encoding="utf-8") as f:
        f.write(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
                f'<rect width="100%" height="100%" fill="{root.get("Background", "#fff")}"/>' + "\n".join(out) + '</svg>\n')
    if os.path.exists(CHROME):
        subprocess.run([CHROME, "--headless", "--disable-gpu", "--hide-scrollbars", f"--force-device-scale-factor={scale}",
                        f"--screenshot={os.path.abspath(png)}", f"--window-size={w},{h}", "file://" + os.path.abspath(svg)],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.remove(svg)
    return png


if __name__ == "__main__":
    a = sys.argv[1:]
    sc = float(a[a.index("--scale") + 1]) if "--scale" in a else 1.0
    preview(a[0], json.load(open(a[1])), a[2], sc)
