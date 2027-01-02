#!/usr/bin/env python3
"""st2_raw.py > results/live/ST2-raw.txt: the pressure of stair A after its door shuts in the live run of ST2, cycle by cycle.

Reads results/live/ST2-raw-trace.txt, the MQTT trace as the server machine wrote it (point, tab, value; `snap/` = the snapshot round). It is sent
on change and carries no time, so the cycles are counted by the arithmetic of the two programs, 1 s per cycle:
  model    p += (80 * (speed / 100)^2 - p) / 3          door shut, fan running
  program  e = 45 - p;  I += 0.5 * e / 5;  speed = 0.5 * e + I
Started once, from the last values before the door shuts, and then run on alone; each message of the trace is set beside the cycle it fits
(0.005 Pa, 0.005 %). A cycle without a message was calculated here and not seen. At the end the same with the speed reaching the model one cycle later."""
import os
HERE = os.path.dirname(os.path.abspath(__file__))
S = "Server 1/Fire/Stairs/A/"; DOOR, DP, SP, PI = "Sim/Test/Door_Open", "Stair/Inputs/DP", "Stair/Ctrl/Speed", "Stair/Ctrl/PI"
TOL = 0.005; N = 80; SHOW = 20


def run(p, i, n, late):
    """n cycles after the door shuts: [(pressure, speed the program answers with)]; late = cycles the speed needs to the model beyond the next one."""
    line = [100.0] * (1 + late); out = []
    for _ in range(n):
        p += (80 * (line.pop(0) / 100) ** 2 - p) / 3
        e = 45 - p; i += 0.5 * e / 5; u = min(100.0, max(0.0, 0.5 * e + i))
        line.append(u); out.append((p, u))
    return out


rows = []
for ln in open(HERE + "/results/live/ST2-raw-trace.txt", encoding="utf-8-sig", errors="replace"):
    k, _, v = ln.rstrip("\r\n").partition("\t")
    if k.startswith(S):
        rows.append((k[len(S):], float(v)))
doors = [n for n, (k, v) in enumerate(rows) if k == DOOR]
shut = next(b for a, b in zip(doors, doors[1:]) if rows[a][1] == 1 and rows[b][1] == 0)
p0 = [v for k, v in rows[:shut] if k == DP][-1]; i0 = [v for k, v in rows[:shut] if k == PI][-1]
print(f"before the door shuts: {p0:.2f} Pa, speed 100 %, PI held at {i0:.2f} %")
got = {k: [] for k in (DP, SP)}
for k, v in rows[shut + 1:]:
    if k in got and (not got[k] or got[k][-1] != v):
        got[k].append(v)
calc = run(p0, i0, N, 0)
def hit(v, seen): return any(abs(v - w) <= TOL for w in seen)
print("cycle  pressure Pa  message  speed %  message")
for n, (p, u) in enumerate(calc[:SHOW], 1):
    print(f"{n:5}  {p:11.2f}  {'yes' if hit(p, got[DP]) else 'NO':7}  {u:7.2f}  {'yes' if hit(u, got[SP]) else 'NO'}")
far = [v for v in got[DP] if not hit(v, [p for p, _ in calc])]
print(f"... calculated on to cycle {N}")
print(f"pressures in the trace that fit no cycle: {len(far)} {[round(v, 2) for v in far]}")
print(f"highest in the trace {max(got[DP]):.2f} Pa, highest calculated {max(p for p, _ in calc):.2f} Pa; within 45 +- 3 Pa from cycle "
      f"{next(n for n, (p, _) in enumerate(calc, 1) if abs(p - 45) <= 3)} on")
l = run(p0, i0, N, 1)
print("the speed one cycle later at the model: " + ", ".join(f"{p:.1f}" for p, _ in l[:5]) + f" Pa ..., highest {max(p for p, _ in l):.1f} Pa; within 45 +- 3 Pa for good from cycle "
      f"{max(n for n, (p, _) in enumerate(l, 1) if abs(p - 45) > 3) + 1} on")
