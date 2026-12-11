#!/usr/bin/env python3
"""keep_values.py old.xml new.xml out.xml - carry operator values over a program reload.

Both files are Special exports of the same program (before and after Fb-Load). Every PI with a Value in a module
of the old export (the program's set values as the operators left them) is written into the same module of the
new one, where the new one has that point. Bindings (PI with a Reference) are left as the new file has them."""
import re, sys
import xml.etree.ElementTree as ET


def modules(root):
    out = {}
    def walk(e, path):
        for c in e.findall("OI"):
            p = path + "/" + c.get("NAME"); out[p] = c; walk(c, p)
    walk(root.find("ExportedObjects"), "")
    return out


old, new = ET.parse(sys.argv[1]).getroot(), ET.parse(sys.argv[2])
om, nm = modules(old), modules(new.getroot())
n = 0
for path, oi in nm.items():
    o = om.get(path)
    if o is None:
        continue
    vals = {p.get("Name"): p.get("Value") for p in o.findall("PI") if p.get("Value") is not None and p.find("Reference") is None}
    for p in oi.findall("PI"):
        if p.find("Reference") is None and p.get("Name") in vals and p.get("Value") is not None and p.get("Value") != vals[p.get("Name")]:
            p.set("Value", vals[p.get("Name")]); n += 1
import io
buf = io.BytesIO(); new.write(buf, encoding="UTF-8", xml_declaration=True)
text = re.sub(r"(<FileContents\b[^>]*>)([^<]+)(</FileContents>)", r"\1<![CDATA[\2]]>\3", buf.getvalue().decode("utf-8"))
open(sys.argv[3], "w", encoding="utf-8", newline="").write(text)
print(f"{n} values carried over")
