"""stage_events.py - the time table of the stage controller run, shared by make_stage.py and judge_stage.py. Seconds of the driver's clock.

COPIES: name -> (program N = this one / O = the older one, disturbed, settings). Every copy has its own plant model, -5 degC outside.
RAW as in events.py: (start, cycles, signal, wrong value, copies it goes to, counts as the event's first wrong value).
"""
LOW = {"SP_Y1": 17.5, "SP_Y2": 12}                            # set value curve of the swing seen on the server
COPIES = {"N": ("N", 1, {}), "O": ("O", 1, {}), "U": ("N", 0, {}), "V": ("O", 0, {}),
          "X": ("N", 0, LOW), "Y": ("O", 0, LOW), "W": ("O", 0, {**LOW, "HC_Gain": 1.0, "HC_Ti": 200})}
W, STEP = 5400, 3600
ON = 67                                                       # cycles from the stop to the 2nd or 3rd reading after the heating coil took over (60 stopped, 6 until the pre-heat decision)
EVENTS = [(W, "TE2 = 60 for 1, settled"), (W + STEP, "TE2 = 5 for 1, settled"), (W + 2 * STEP, "a start, TE2 = 60 for 1 after the coil took over")]
RAW = [(W, 1, "TE2", 60, "NO", True), (W + STEP, 1, "TE2", 5, "NO", True),
       (W + 2 * STEP, 60, "Time_Schedule", 0, "NOUV", False), (W + 2 * STEP + ON, 1, "TE2", 60, "NO", True)]
END = W + 3 * STEP
RESETS = [120, 600]
SWING = (END - 7200, END)                                     # the last two hours
