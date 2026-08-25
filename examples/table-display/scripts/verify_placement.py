"""Report the placed board: positions, outline containment, and key clearances.

Read-only. Run with the KiCad python:
    <KiCad>/bin/python.exe hardware/table-display/scripts/verify_placement.py
"""

import math
import os

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
BOARD_PATH = os.path.join(PROJECT, "table-display.kicad_pcb")

BOARD_L, BOARD_T, BOARD_R, BOARD_B = 85.5, 85.5, 144.5, 114.5

# The switching loop that generates VGH/VGL. Its enclosed area drives radiated
# noise into the ESP32 radio, so it is measured rather than eyeballed.
BOOST_LOOP = ["L1", "Q5", "D3", "D1", "D2", "C13", "R15"]

board = pcbnew.LoadBoard(BOARD_PATH)
mm = pcbnew.ToMM

fps = {fp.GetReference(): fp for fp in board.GetFootprints()}
print(f"footprints: {len(fps)}  (49 electrical + MECH1 panel reference)")


def bbox(fp):
    layer = pcbnew.B_CrtYd if fp.IsFlipped() else pcbnew.F_CrtYd
    poly = fp.GetCourtyard(layer)
    if poly.OutlineCount() == 0:
        return None
    bb = poly.BBox()
    return mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom())


outside = []
for ref, fp in sorted(fps.items()):
    box = bbox(fp)
    if box is None:
        continue
    left, top, right, bottom = box
    if left < BOARD_L - 0.01 or right > BOARD_R + 0.01 or top < BOARD_T - 0.01 or bottom > BOARD_B + 0.01:
        outside.append(f"{ref}: ({left:.2f},{top:.2f})-({right:.2f},{bottom:.2f})")

print(f"courtyards crossing the board outline: {len(outside)}")
for line in outside:
    print("   ", line)

print("\n--- anchors ---")
for ref in ("U1", "J1", "MECH1", "BAT1"):
    fp = fps.get(ref)
    if fp is None:
        continue
    pos = fp.GetPosition()
    box = bbox(fp)
    extent = "no courtyard" if box is None else f"({box[0]:.2f},{box[1]:.2f})-({box[2]:.2f},{box[3]:.2f})"
    print(f"{ref:<6} at ({mm(pos.x):7.2f},{mm(pos.y):7.2f}) rot {fp.GetOrientationDegrees():6.1f}  courtyard {extent}")

zif = fps["J1"]
pads = {p.GetNumber(): p.GetPosition() for p in zif.Pads()}
print("\n--- J1 FPC pad row ---")
for num in ("1", "12", "24"):
    p = pads[num]
    print(f"  pad {num:>2} ({mm(p.x):.2f}, {mm(p.y):.2f})")
print(f"  right board edge is x = {BOARD_R:.2f}; pad row sits {BOARD_R - mm(pads['1'].x):.2f} mm inside it")

print("\n--- boost loop extent ---")
xs, ys = [], []
for ref in BOOST_LOOP:
    fp = fps.get(ref)
    if fp is None:
        continue
    pos = fp.GetPosition()
    xs.append(mm(pos.x))
    ys.append(mm(pos.y))
    print(f"  {ref:<4} ({mm(pos.x):7.2f},{mm(pos.y):7.2f})")
if xs:
    width, height = max(xs) - min(xs), max(ys) - min(ys)
    print(f"  bounding box {width:.2f} x {height:.2f} mm, diagonal {math.hypot(width, height):.2f} mm")

print("\n--- distance from the antenna volume (x < 90.0) ---")
nearest = []
for ref, fp in fps.items():
    if ref in ("U1", "MECH1"):
        continue
    box = bbox(fp)
    if box is None:
        continue
    nearest.append((box[0] - 90.0, ref, box[0]))
nearest.sort()
for gap, ref, left in nearest[:5]:
    print(f"  {ref:<5} left edge x={left:.2f}  gap {gap:+.2f} mm")

print("\n--- high-voltage parts vs the antenna end ---")
for ref in ("C15", "C14", "TP6", "TP7", "D1", "D3"):
    fp = fps.get(ref)
    if fp is None:
        continue
    print(f"  {ref:<4} x = {mm(fp.GetPosition().x):.2f}")
