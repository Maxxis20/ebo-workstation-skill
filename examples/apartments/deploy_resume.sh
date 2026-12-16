#!/usr/bin/env bash
# deploy_resume.sh [STEP] - the rest of a FIRST deploy (deploy.sh, new site), from a numbered step, after deploy.sh
# stopped on a WorkStation hiccup (logged off, stale tree, "Invoke ... Unrecognized error"). Each step logs on
# first and is tried twice. Steps: 1 pop-up, 2 apartment logs + template export, 3 clones, 4 pages, 5 site logs,
# 6 export + bind + import, 7 harness. Stage S1 (one apartment) unless STAGE is set.
set -euo pipefail
H=$(cd "$(dirname "$0")" && pwd); S=$H/../../scripts; E=$S/ebo.sh
W='C:\agentwork\ebo\apt'; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
STEP=${1:-1}; STAGE=${STAGE:-S1}; cd "$H"
SRV="/Server 1"; SITE=Block; AF=Apts
FIRST=$(python3 -c "
import sys; sys.argv=['x','--stage','$STAGE']
from make_binds import apartments; print(apartments(None, '$STAGE')[0]['id'])")
try2(){ local o; for n in 1 2; do "$E" logon >/dev/null
  o=$("$E" run "$1" "${2:-600}" | grep -v '^snap/\|^Server 1/' || true)
  case "$o" in *EXC:*|*TIMEOUT*|*"not compile"*) printf '%s\n' "$o" | tail -3; echo "resume: try $n failed";;
    *) printf '%s\n' "$o" | tail -1; return 0;; esac; done; echo "resume: stopped"; exit 1; }
[ "$STEP" -le 1 ] && try2 "Gfx-Load '$SRV/$SITE/$AF/$FIRST' 'Popup' '$W\\Popup.tgml'" 400
if [ "$STEP" -le 2 ]; then
  try2 "Log (Ws-Import '$SRV/$SITE/$AF/$FIRST' '$W\\AptLogs.xml')" 300
  try2 "Log (Ws-Export '$SRV/$SITE/$AF/$FIRST' '$W\\template.xml' 'Special')" 300
fi
if [ "$STEP" -le 3 ]; then
  "$E" get "$W\\template.xml" "$T/template.xml" >/dev/null; cp "$T/template.xml" "$H/.template.xml"
  python3 clone.py "$T/template.xml" "$T/apts.xml" --stage "$STAGE"
  "$E" put "$T/apts.xml" "$W\\apts.xml" >/dev/null
  try2 "try { Log (Ws-Delete '$SRV/$SITE/$AF/$FIRST') } catch { Log 'no $FIRST' }; Log (Ws-Import '$SRV/$SITE/$AF' '$W\\apts.xml')" 1200
fi
if [ "$STEP" -le 4 ]; then for g in Overview Heating Water DHW; do
  try2 "try { Ws-Delete '$SRV/$SITE/Pages/$g' | Out-Null } catch { }; Gfx-Load '$SRV/$SITE/Pages' '$g' '$W\\$g.tgml'" 500
done; fi
[ "$STEP" -le 5 ] && try2 "Log (Ws-Import '$SRV/$SITE' '$W\\SiteLogs.xml')" 300
if [ "$STEP" -le 6 ]; then
  try2 "Log (Ws-Export '$SRV/$SITE' '$W\\site-all.xml' 'Special')" 1200
  "$E" get "$W\\site-all.xml" "$T/all.xml" >/dev/null
  python3 make_binds.py --stage "$STAGE" > "$T/binds.json"
  python3 "$S/ebox.py" bind "$T/all.xml" "$T/bound.xml" "$T/binds.json" "$SRV"
  "$E" put "$T/bound.xml" "$W\\site-bound.xml" >/dev/null
  try2 "Log (Ws-Delete '$SRV/$SITE'); Log (Ws-Import '$SRV' '$W\\site-bound.xml')" 1800
fi
if [ "$STEP" -le 7 ]; then
  NI=$(python3 -c "
import sys; sys.argv=['x','--stage','$STAGE']
import make_iot as m; from make_binds import apartments
m.build(apartments(None, '$STAGE'), '$STAGE' == 'S4'); print(len(m.build.interfaces) + 1)")
  for i in "" $(seq 2 "$NI"); do "$E" run "try { Log (Ws-Delete '$SRV/${SITE}_IoT$i') } catch { Log 'no' }" 300 >/dev/null; done
  "$E" put Block-iot.xml "$W\\Block-iot.xml" >/dev/null
  try2 "Log (Ws-Import '$SRV' '$W\\Block-iot.xml')" 900
fi
echo "resume: done ($STAGE, $FIRST)"
