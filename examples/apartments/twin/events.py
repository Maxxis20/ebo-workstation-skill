"""events.py - the time table of the twin run, shared by make_twin.py (driver program) and judge.py. Plant time in s, readings in degC / Pa.

EVENTS: (start, duration, signal, value or None for a real change of the shift, text). A signal has its value instead of the measured one for that time.
The signal "Fan" is no reading: run.ps1 writes 4 (off) into Set/Mode_Ovr of both fan programs for that time and the value (1 = 70 Pa, 3 = 160 Pa) after it (FAN);
the plain law's fan stops and starts with N's.
"""
W = 7200                                                         # warm-up
EVENTS = [
    (W, 1, "TS", 70, "supply reading 70 for 1 s"), (W + 600, 2, "TS", 0, "supply reading 0 for 2 s"), (W + 1200, 10, "TS", 20, "supply reading 20 for 10 s"),
    (W + 300, 1, "TDHW", 90, "hot water reading 90 for 1 s"), (W + 900, 2, "TDHW", 0, "hot water reading 0 for 2 s"),
    (W + 1500, 10, "TDHW", 90, "hot water reading 90 for 10 s"),
    (W + 100, 1, "P", 0, "fan pressure reading 0 for 1 s"), (W + 700, 2, "P", 400, "fan pressure reading 400 for 2 s"),
    (W + 1300, 10, "P", 0, "fan pressure reading 0 for 10 s"),
    (W + 2400, 1800, "Shift", 5, "set value +5 K for 30 min"),
    (W + 6000, 600, "TS", -50, "supply sensor lost for 10 min"), (W + 6000, 600, "P", -100, "fan pressure sensor lost for 10 min"),
    (W + 8400, 600, "TDHW", -50, "hot water sensor lost for 10 min"),
    # the high limit last: a trip stays until someone resets it
    (W + 10200, 2, "TS", 90, "supply reading 90 for 2 s"), (W + 10500, 3, "TS", 90, "supply reading 90 for 3 s"),
    (W + 10800, 4, "TS", 90, "supply reading 90 for 4 s"),
    # from here on N is latched, the older one only after the last: the valves are no longer comparable with P, only the latches count
    (W + 11100, 3, "TS", 90, "90 for 3 s, 1 s good, 90 for 3 s"), (W + 11104, 3, "TS", 90, ""), (W + 11500, 6, "TS", 90, "supply reading 90 for 6 s"),
    # one cycle or a few without the fan while the pressure stands: for the loop the same as a restart of the program; then a real stop at the low set value
    (W + 2600, 5, "Fan", 3, "fan off for 5 s, 160 Pa"), (W + 3600, 5, "Fan", 1, "fan off for 5 s, 70 Pa"), (W + 4400, 300, "Fan", 1, "fan off for 5 min, 70 Pa"),
]
FAN = [(W + 2000, 3), (W + 2600, 4), (W + 2605, 3), (W + 3000, 1), (W + 3600, 4), (W + 3605, 1), (W + 4400, 4), (W + 4700, 1), (W + 5400, 0)]   # time, Mode_Ovr
END = W + 12000
