"""events.py - the time table of the AHU01 server test, shared by make_twin.py and judge.py. Seconds of the driver's clock.

RAW: (start, cycles, signal, wrong value, copies it goes to, counts as the event's first wrong value). First the short ones for every cause, which must do
nothing, then the long ones, which must trip; then the inputs that act at once, two short ones with a gap, the schedule, and starts.
"""
W, STEP = 1800, 240
ANA, BIN = ["TE00", "TE1", "TE2", "TE7"], ["HN_Pres_In", "HN_Temp_In", "FA01", "SB01", "P1_Fdb", "Time_Schedule"]
CAUSES = [("TE1", 5), ("TE1", 150), ("TE2", 5), ("TE2", 150), ("TE2", 60), ("TE7", 60), ("HN_Pres_In", 1), ("HN_Temp_In", 1)]
EVENTS, RAW, t = [], [], W                                        # EVENTS: (start, text, what the new program must do: "nothing" / "trip" / "at once" / "stop" / "")


def ev(text, want, *raw, room=STEP):
    global t
    EVENTS.append((t, text, want))
    for i, (off, d, s, v, who) in enumerate(raw):
        RAW.append((t + off, d, s, v, who, i == 0))
    t += room


def short(clean):
    for n in (1, 2, 3, 4):
        for s, v in CAUSES:
            if (v == 150 or s[0] == "H") == clean and (n in (1, 4) or (s, v) in (("TE1", 5), ("TE2", 5), ("HN_Pres_In", 1))):
                ev(f"{s} = {v} for {n}", "nothing", (0, n, s, v, "NO"))


# first what must leave no trace at all, so that N still equals the undisturbed copy; a wrong value inside the range moves the controllers
short(True)
for n in (1, 4):
    ev(f"schedule off for {n}", "nothing", (0, n, "Time_Schedule", 0, "NO"))
short(False)
# interrupted causes: this program adds the wrong seconds up and only 5 good ones in a row clear the sum, the older one began again after one good
every = lambda s, v, n, gap, times: [(i * (n + gap), n, s, v, "NO") for i in range(times)]
ev("TE1 = 5 for 1, 7 good, 5 times", "nothing", *every("TE1", 5, 1, 7, 5))
ev("HN_Pres_In = 1 for 1, 7 good, 5 times", "nothing", *every("HN_Pres_In", 1, 1, 7, 5))
ev("TE1 = 5 for 3, 1 good, 3 more", "trip", (0, 3, "TE1", 5, "NO"), (4, 3, "TE1", 5, "NO"))
ev("HN_Pres_In = 1 for 3, 1 good, 3 more", "trip", (0, 3, "HN_Pres_In", 1, "NO"), (4, 3, "HN_Pres_In", 1, "NO"))
ev("TE1 = 5 every second cycle for 20", "trip", *every("TE1", 5, 1, 1, 10))
ev("TE1 = 5 every fifth cycle for 30", "trip", *every("TE1", 5, 1, 4, 6))
for n in (5, 6, 10):
    for s, v in CAUSES:
        if n in (5, 10) or (s, v) in (("TE1", 5), ("TE2", 5), ("HN_Pres_In", 1)):
            ev(f"{s} = {v} for {n}", "" if n == 5 else "trip", (0, n, s, v, "NO"))
ev("fire input for 1", "at once", (0, 1, "FA01", 0, "NO")); ev("stop button for 1", "at once", (0, 1, "SB01", 0, "NO"))
ev("pump feedback gone for 45", "trip", (0, 45, "P1_Fdb", 0, "NO")); ev("schedule off for 20", "stop", (0, 20, "Time_Schedule", 0, "NO"))
# starts: all three stop for 60 s and start again; N and O get 3 wrong outdoor readings around the start
ev("start, 0 degC outside, 3 readings of 20", "as U", (0, 60, "Time_Schedule", 0, "NOU"), (59, 4, "TE00", 20, "NO"), room=900)
ev("start, 20 degC outside, 3 readings of -10", "as U", (0, 60, "Time_Schedule", 0, "NOU"), (1, 800, "TE00", 20, "NOU"), (59, 4, "TE00", -10, "NO"), room=900)
END = t
RESETS = [120, 600] + [a + 100 for a, _x, _w in EVENTS]
