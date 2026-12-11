# Room run 7: the four fails, control or trace?

Run 7 (`run-room-7.log`) reran the seven run-6 fails with test fixes. `link` and
`interlock_hold` passed. Four fails remain; for each, the trace rows from the log and the verdict.

## How the program makes a delay

`roomlib.on_delay`: timer `T = cond ? (T_prev <= D ? T_prev + TCYC : T_prev) : 0`, where TCYC is the program's
**measured** cycle time; the alarm is `cond & (T >= D)` in the **same cycle**. So the program cannot raise the
alarm before its own timer reaches the delay, and the timer follows real time. What the trace shows of the timer
is another matter: the traced value can stand still while the program counts.

## 1. CO2 alarm seen with the traced timer at 220 of 240 s: trace

Rows (the test host's clock at the read, traced `CO2_High_T`, `CO2_High`), from the log:

```
...958 16 0 | ...965 24 0 | ...980 38 0 | ...987 46 0 | ...993 49 0
...000 .. ...116  49 0   (19 reads over 123 s: the traced timer stands still at 49)
...122 183 0 | ...163 220 0 | ...170 220 0 | ...185 220 1
```

The fresh timer values (each first new value minus the value) give the timer's start at ...939..944, median
...942. The alarm was first seen at ...185 = **243 s after the start** (delay 240). The traced 220 at that read is
a stale value (it stood still from ...163). Verdict: **traced-timer fault, the alarm was on time.**

## 2. Airflow deviation alarm on with the traced timer at 70 of 120 s: trace (one case not proven)

```
...042 0 0 | ...050 27 0 | ...064 43 0 | ...072 43 0 | ...080 55 0 | ...089 64 0
...097 70 0 | ...105 70 0 | ...119 70 0 | ...128 70 0 | ...137 70 1
```

Start from the fresh values: ...021..027, median ...025. Alarm first seen at ...137 = **112 s after the start
estimate**, 8 s short of 120. The traced timer stood still at 70 for 40 s before it. The read at ...042 still
showed 0 while ...050 showed 27 (27 s of timer in 8 s of reads), so the timer's traced values lag by several
seconds and the start estimate is late by that lag; each read itself adds 4..6 s. By the program's construction
(above) the alarm cannot precede its timer. **Most likely trace**, but the log cannot prove it to better than
about 10 s: this is why the proof now uses arrival times (below).

## 3. Airflow deviation alarm (once settled) on with the traced timer at 96 of 120 s: trace

```
...066 8 | ...076 23 | ...085 33 | ...096 38 | ...106 53 | ...117 64 | ...127 72 | ...137 82
...147 93 | ...157 96 | ...168 96 | ...180 96 -> alarm 1
```

Start from the fresh values: ...052..061, median ...054.5. Alarm first seen at ...180 = **126 s after the start**
(delay 120). Traced timer stale at 96 for 23 s. Verdict: **traced-timer fault, on time.**

## 4. Cooling opens with a 9.5 % first step: neither; the test's criterion

Values read after the guard went off: `12.7, 19.2, 25.5, 33.0, 42.5, 49.1, 51.9, 56.9, ...` up to 75.9, then
falling: a steady ramp that flattens as the room cools, no jump. The reads were ~10 s apart (25 reads over
240 s), the room ~11 K above `C_SP` (outdoor 35 + gain): integral alone = 20 %/K x 11 K / 300 s = 0.73 %/s =
7.3 % per read. The first read came ~15 s after the guard's release was traced, so 12.7 % is the ramp, not a
step. The old criterion (10 % per "3 s" read) assumed 3 s reads. Verdict: **no control fault; test criterion
wrong for the real read interval.** Same in `manual_auto` (40 -> 42.3 -> 44.6 ... reads up to 16 s apart,
error 3.6 K: 0.24 %/s).

## What changed in the test (for run 8)

The rule for these tests: no timing precision; a delay needs only to exist and roughly fit. So:

- **`delay_proof`** (loose): wall time from the condition; no alarm in the first half of the delay; seen absent at
  least once after a quarter of it (a delay of zero fails); present within delay + 120 s. The traced timer is
  logged for the reader, not judged. Cases 1-3 above pass this by their own rows.
- **`ramp_check`** (guard release, manual -> auto): the functional point, "no step": each rise between two reads
  at most what the integral alone gives over the real time between them (20 %/K x error x dt / 300, x 1.5 + 2 %),
  the first rise counted from the switch. `manual_auto` also keeps "no change above 5 % between two reads".
- `snap()` reads again once when a read comes back with fewer than 80 % of the points (run 7 `inhibits`: one read
  with every value missing failed "no airflow alarm in the first 250 s").
