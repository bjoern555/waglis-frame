#!/usr/bin/env python3
"""Print button presses on the Inky Impression 13.3" for a while (default 120 s)."""

import sys
import time
from datetime import timedelta

import gpiod
import gpiodevice
from gpiod.line import Bias, Direction, Edge

# BCM GPIOs, top to bottom. On the 13.3" model button C is GPIO 25 (not 16).
BUTTONS = {5: "A", 6: "B", 25: "C", 24: "D"}

duration = float(sys.argv[1]) if len(sys.argv) > 1 else 120
chip = gpiodevice.find_chip_by_platform()
offsets = {chip.line_offset_from_id(gpio): gpio for gpio in BUTTONS}
settings = gpiod.LineSettings(direction=Direction.INPUT, bias=Bias.PULL_UP, edge_detection=Edge.FALLING,
                              debounce_period=timedelta(milliseconds=30))
request = chip.request_lines(consumer="inky-frame-buttons", config=dict.fromkeys(offsets, settings))

print(f"Listening for {duration:.0f} s, press the buttons…", flush=True)
end = time.monotonic() + duration
while time.monotonic() < end:
    if request.wait_edge_events(timedelta(seconds=1)):
        for ev in request.read_edge_events():
            gpio = offsets[ev.line_offset]
            print(f"{time.strftime('%H:%M:%S')}  button {BUTTONS[gpio]}  (GPIO {gpio})", flush=True)
print("Done.", flush=True)
