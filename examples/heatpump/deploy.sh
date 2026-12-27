#!/usr/bin/env bash
# deploy.sh [--from N] [--to N] - put the hybrid heating plant on the EBO server, bound and running against its plant
# model, with its pages and the MQTT test harness.
#
#    1  generate everything (also the harness HPP-iot.xml for TRACE), offline tests green (test.py all: 16 of 16),
#       files to the server machine
#    2  Fb-Check every .aut in the editor started alone (the compiler's own message); stop on the first failure
#    3  folder HPP with <first copy>/Units and <first copy>/Tanks (HPP and the harness HPP_IoT .. HPP_IoT4 deleted
#       first)
#    4  programs Site, Price (shared), <first copy>/Ctl, Model, Energy
#    5  template heat pump: <first copy>/Units/<first heat pump>/HP, Sim, Popup (an EMPTY graphic, like the pages:
#       no graphic needs the Graphics Editor, ebox.fill_graphics copies the skill's graphic type skeleton)
#    6  template tank: <first copy>/Tanks/<first tank>/Tank
#    7  pages Overview, Prices as EMPTY graphics (Ws-New); their drawings go into the file in step 8
#    8  Special export of HPP; clone.py writes every drawing (ebox.fill_graphics: pages and the template pop-up,
#       binding points declared from the drawing), copies the unit and tank templates per heatpumps.json, then the
#       whole copy folder for the baseline (Base), with the values of instances.json; ebox.py bind writes
#       binds.json + hmi_binds.json into it (the file goes to the server machine)
#    9  HPP deleted, the bound file imported (nothing to lose yet: values and bindings are all in the file)
#   10  MQTT harness: HPP-iot.xml below the server (command client on hpp/cmd, trace groups for TRACE=..., default
#       s1); later traces per test with ./set_trace.sh <test>
#   11  read back: Special export of HPP, clone.py --check (programs, bindings, alarm objects, pages with their
#       drawings, operator values)
#
# Resumable: every step first removes what it makes, so after a failure (or a command-channel timeout in the middle of a
# save) the script stops with "resume: ./deploy.sh --from N" and that step can simply be run again; stray editor
# processes (tam32) are stopped first. The script runs from a copy of itself, so an edit of this file while it runs
# does not change the run (bash reads a script as it goes).
# Env: EBO_SERVER_PATH (default from heatpumps.json); EBO_DRIVER (default: the skill's ebo.sh; a stub for a dry
# run); TRACE (make_iot.py, default s1). Needs a WorkStation that can log on (`ebo.sh logon` before every
# WorkStation step). Not here yet: event logs (README "Deploy checklist").
set -euo pipefail
if [ -z "${HPP_DEPLOY_COPY:-}" ]; then
  C=$(mktemp "${TMPDIR:-/tmp}/hpp-deploy.XXXXXX"); cp "$0" "$C"
  HPP_DEPLOY_COPY=$C HPP_HERE=$(cd "$(dirname "$0")" && pwd) exec bash "$C" "$@"
fi
trap 'rm -f "$HPP_DEPLOY_COPY"' EXIT
H=$HPP_HERE; S=$H/../../scripts; E=${EBO_DRIVER:-$S/ebo.sh}
W='C:\agentwork\ebo\hpp'; T=$H/.deploy; mkdir -p "$T"
FROM=1; TO=11
while [ $# -gt 0 ]; do case "$1" in
  --from) FROM=$2; shift 2;; --to) TO=$2; shift 2;;
  *) echo "unknown $1"; exit 2;; esac; done
cd "$H"
cfg(){ python3 -c "import json;c=json.load(open('heatpumps.json'));print($1)"; }
SRV=${EBO_SERVER_PATH:-$(cfg 'c["site"]["server"]')}; F=$(cfg 'c["site"]["folder"]')
CP=$(cfg 'c["site"]["copies"][0]'); HF=$(cfg 'c["heatpumps"][0]["id"]'); TF=$(cfg 'c["tanks"][0]["id"]')
PROGS="Site Price HP HPSim Tank Ctl Model Energy"; PAGES="Overview Prices"
STEP=0
fail(){ echo "deploy: stopped in step $STEP. resume: ./deploy.sh --from $STEP"; exit 1; }
run(){ local o; o=$("$E" run "$1" "${2:-400}") || { printf '%s\n' "$o" | tail -12; fail; }
  case "$o" in *EXC:*|*TIMEOUT*|*"not compile"*) printf '%s\n' "$o" | grep -v '^at ' | tail -12; fail;; esac
  printf '%s\n' "$o" | tail -2; }
logon(){ "$E" logon | tail -1; }
put(){ "$E" put "$1" "$W\\$(basename "$1")" >/dev/null || fail; }
clean(){ run "Get-Process tam32 -ea 0 | Stop-Process -Force; Log 'editors closed'" 60 >/dev/null; }
del(){ printf "try { Log (Ws-Delete '%s') } catch { Log 'no %s' }; " "$1" "$1"; }
step(){ [ "$1" -ge "$FROM" ] && [ "$1" -le "$TO" ]; }
done_(){ echo "$STEP" > "$T/last_step"; echo "== step $STEP done"; }

STEP=1; if step 1; then
  for g in make_site make_hp make_tank make_plant make_energy make_binds; do python3 $g.py; done
  python3 make_hmi.py --no-preview
  TRACE=${TRACE:-s1} python3 make_iot.py
  python3 test.py all > "$T/offline.log" 2>&1 || { tail -25 "$T/offline.log"; echo "offline tests not green"; fail; }
  n=$(grep -cE '^T[0-9]+: PASSED$' "$T/offline.log" || true)     # test.py exits 0 on a FAIL too: count the summary
  [ "$n" = 16 ] || { grep -E '^T[0-9]+: ' "$T/offline.log"; echo "offline tests not green ($n of 16)"; fail; }
  echo "offline: 16 of 16 PASSED"
  "$E" run "New-Item -ItemType Directory -Force '$W' | Out-Null; Log 'dir'" 30 >/dev/null || fail
  # A copy to the server machine can fail without an error and leave an older file of the same name (findings,
  # "Fire matrix on the bench"): compare SHA-256 of every file on both sides, copy what differs once more, stop if
  # anything still differs.
  sha(){ if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1; }
  verify(){ local bad="" f h srv
    srv=$("$E" sys "Get-ChildItem '$W' -File | % { \$_.Name + ' ' + (Get-FileHash \$_.FullName -Algorithm SHA256).Hash.ToLower() }")
    for f in "$@"; do h=$(sha "$f")
      printf '%s\n' "$srv" | tr -d '\r' | grep -qx "$f $h" || bad="$bad $f"; done; echo "$bad"; }
  FILES="$(for p in $PROGS; do printf '%s.aut ' "$p"; done)Popup.tgml $F-iot.xml"   # page drawings go in the import file (step 8)
  for f in $FILES; do put "$f"; done
  bad=$(verify $FILES)
  if [ -n "$bad" ]; then for f in $bad; do put "$f"; done; bad=$(verify $FILES); fi
  [ -z "$bad" ] || { echo "copies differ on the server machine:$bad"; fail; }
  echo "SHA-256 equal on both sides: $FILES"
  done_; fi

STEP=2; if step 2; then
  for p in $PROGS; do
    o=$("$E" run "Log ('$p: ' + (Fb-Check '$W\\$p.aut'))" 400 || true)
    case "$o" in *"$p: "*) ;; *) o=$("$E" run "Log ('$p: ' + (Fb-Check '$W\\$p.aut'))" 400 || true);; esac   # once more: an empty answer happens
    printf '%s\n' "$o" | grep -v '^at ' | tail -3
    case "$o" in *"$p: compiles"*) ;; *) echo "Fb-Check $p: see the compiler's message above"; fail;; esac
  done
  done_; fi

STEP=3; if step 3; then
  logon; clean
  run "$(del "$SRV/${F}_IoT")$(del "$SRV/${F}_IoT2")$(del "$SRV/${F}_IoT3")$(del "$SRV/${F}_IoT4")$(del "$SRV/$F")Log (Ws-New '$SRV' 'Folder' '$F'); Log (Ws-New '$SRV/$F' 'Folder' '$CP'); Log (Ws-New '$SRV/$F/$CP' 'Folder' 'Units'); Log (Ws-New '$SRV/$F/$CP' 'Folder' 'Tanks')" 600
  done_; fi

STEP=4; if step 4; then
  logon; clean
  for p in Site Price; do
    run "$(del "$SRV/$F/$p")Fb-Load '$SRV/$F' '$p' '$W\\$p.aut'" 600
  done
  for p in Ctl Model Energy; do
    run "$(del "$SRV/$F/$CP/$p")Fb-Load '$SRV/$F/$CP' '$p' '$W\\$p.aut'" 600
  done
  # Cycle time: every program wants 1 s (instances.json). Not settled: the export shows a program's task as a
  # reference (PI Task -> ~/System/Tasks/Task <n>); see README "What only the server can decide".
  done_; fi

STEP=5; if step 5; then
  logon; clean
  U="$SRV/$F/$CP/Units/$HF"
  run "$(del "$U")Log (Ws-New '$SRV/$F/$CP/Units' 'Folder' '$HF'); Fb-Load '$U' 'HP' '$W\\HP.aut'" 600
  run "Fb-Load '$U' 'Sim' '$W\\HPSim.aut'" 400
  run "$(del "$U/Popup")Log (Ws-New '$U' 'Graphic' 'Popup')" 300     # empty: its drawing goes in the file (step 8)
  done_; fi

STEP=6; if step 6; then
  logon; clean
  K="$SRV/$F/$CP/Tanks/$TF"
  run "$(del "$K")Log (Ws-New '$SRV/$F/$CP/Tanks' 'Folder' '$TF'); Fb-Load '$K' 'Tank' '$W\\Tank.aut'" 600
  done_; fi

STEP=7; if step 7; then
  # Pages as empty graphic objects; their drawings go into the import file in step 8 (clone.py fill_graphics):
  # the Graphics Editor came up blank for every page after the first (../firematrix), here even for the first.
  logon; clean
  for p in $PAGES; do
    run "$(del "$SRV/$F/$p")Log (Ws-New '$SRV/$F' 'Graphic' '$p')" 300
  done
  done_; fi

STEP=8; if step 8; then
  logon; clean
  run "Log (Ws-Export '$SRV/$F' '$W\\hpp-tpl.xml' 'Special')" 600
  "$E" get "$W\\hpp-tpl.xml" "$T/hpp-tpl.xml" >/dev/null || fail
  python3 clone.py "$T/hpp-tpl.xml" "$T/hpp-all.xml" || fail
  python3 -c "import json; print(json.dumps(json.load(open('binds.json')) + json.load(open('hmi_binds.json'))))" > "$T/binds.json"
  python3 "$S/ebox.py" bind "$T/hpp-all.xml" "$T/hpp-bound.xml" "$T/binds.json" "$SRV" || fail
  "$E" put "$T/hpp-bound.xml" "$W\\hpp-bound.xml" >/dev/null || fail
  done_; fi

STEP=9; if step 9; then
  logon; clean
  run "$(del "$SRV/$F")Log (Ws-Import '$SRV' '$W\\hpp-bound.xml')" 1800
  done_; fi

STEP=10; if step 10; then
  logon
  run "$(del "$SRV/${F}_IoT")$(del "$SRV/${F}_IoT2")$(del "$SRV/${F}_IoT3")$(del "$SRV/${F}_IoT4")Log (Ws-Import '$SRV' '$W\\$F-iot.xml')" 600
  done_; fi

STEP=11; if step 11; then
  logon
  run "Log (Ws-Export '$SRV/$F' '$W\\hpp-readback.xml' 'Special')" 900
  "$E" get "$W\\hpp-readback.xml" "$T/hpp-readback.xml" >/dev/null || fail
  python3 clone.py --check "$T/hpp-readback.xml" || { echo "read-back differs (above)"; fail; }
  done_; fi
echo "deploy: steps $FROM..$TO done ($SRV/$F)"
