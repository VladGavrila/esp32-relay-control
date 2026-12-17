# Rework for the first 2-relay boards (ordered 2026-12-06, commit 1329655)

The first batch of boards has two mistakes in how the relay pins are used.
According to the Omron G5V-1 datasheet (Terminal Arrangement, bottom view),
pins **5/6 = COM**, **1 = NC**, **10 = NO** and **2–9 = coil**. The first
design assumed pin 1 was COM.

| Problem | Effect | Fix on an existing board |
|---------|--------|--------------------------|
| **J3 "PWR_BTN"** connects to K1 pins 1 and 10 (NC and NO). | The two J3 screws are never connected to each other. The power-button relay does nothing, and neither does the manual button SW2 (it is wired in parallel). | Cut one trace and add one bridge (below). |
| **J4 silkscreen** is printed `COM NC NO`. | The copper is correct, but the first two labels are swapped. | None. Read J4 as **NC · COM · NO**, left to right, viewed from the top with the terminals at the bottom edge. |

The revised design files and Gerbers fix both problems. On the revised board,
J3 is K1 COM/NO and J4 is printed `NC COM NO`.

## J3 fix: connect K1 COM instead of NC

![Bottom view around K1](K1_COM_fix_bottom.png)

The image is the **bottom side**, seen as you look at the flipped board. K1's
pins are at the top-left of the image. `bottom_view_full.png` shows the whole
board. On the bottom layer, K1 pin 1 connects to the J3 net through a single
0.6 mm trace. That trace runs straight past pin 5, which is unconnected on
these boards. There is no GND pour between pin 5 and the trace, which makes
this an easy fix.

1. **Cut.** Cut the J3 trace between pin 1 (square pad) and pin 5, marked
   `1 CUT`. A good spot is level with the gap between pin 2 and pin 5, about
   3.5 mm below pin 2.
   - Make two scalpel cuts about 0.5 mm apart and lift out the copper sliver.
   - The GND pour beside the trace doesn't matter: you are removing copper,
     not adding it.
   - Check with a meter that K1 pin 1 and J3 screw 1 are now open.
2. **Bridge.** Scrape the solder mask off the trace right beside pin 5, at the
   spot marked `2 BRIDGE`.
   - Tin it, then join it to the **pin 5** pad with a short piece of bare wire
     or a resistor-lead offcut. The gap is about 0.5 mm.
   - Keep the joint away from the blue GND pour on the left side of the trace.
3. **Check with a meter, relay unpowered:**
   - J3 screw 1 to K1 pin 5 (and pin 6): **short**.
   - J3 screw 1 to K1 pin 1: **open**.
   - J3 screw 1 to J3 screw 2: **open**.
   - Pressing SW2: J3 screw 1 to screw 2 **short**.
4. **Check powered.**
   - `POST /switch/relay1/toggle` should close J3 for 500 ms.
   - `force` should close it for 5 s.

The fix works whether or not the relay is already fitted. Every point is on the
bottom side, and pin 5 is otherwise unused.

**If you would rather not scrape the trace,** cut it as in step 1. Then run a
short insulated wire on the bottom side from **K1 pin 5** to **J3 pin 1**, or
to either top pad of **SW2**. All of those pads are through-hole, and they are
the same net as the trace you cut.

After the rework, J3 behaves like the revised board's J3: COM–NO, closing when
the relay is energised. J4 needs no rework. Wire it by its real pinout:

- screw 1 = NC
- screw 2 = COM
- screw 3 = NO

So `bottom` (de-energised) connects screws **1–2**, and `top` (energised)
connects screws **2–3**.
