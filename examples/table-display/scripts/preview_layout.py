"""Draw the table display's planned placement as a web page.

    <KiCad>/bin/python.exe hardware/table-display/scripts/preview_layout.py
    python -m http.server 8348 --directory build      # then open the page

The drawing, the measuring and the overlap colouring are all in
hardware/lib/preview.py, shared with the base station. What is here is only what
is true of this board: which colour each block gets, what each block is for, and
what leaves the edges.
"""

import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
PROJECT = os.path.dirname(HERE)
LIB = os.path.join(os.path.dirname(os.path.dirname(PROJECT)), "lib")
if LIB not in sys.path:
    sys.path.insert(0, LIB)

import layout                        # noqa: E402
import preview                       # noqa: E402
import place_board as pb             # noqa: E402

OUT_HTML = os.path.join(PROJECT, "build", "layout-preview.html")

# 12 px per millimetre, twice the base station's 6. That board is 100 mm wide
# and this one is 59, so at the same scale it would draw half the size while
# holding nearly as many parts - and an 0603 would come out four pixels tall.
SCALE = 12.0

BLOCK_COLOURS = {
    "MCU": "#0369a1",
    "PANEL FPC": "#7c3aed",
    "EPD POWER": "#c2410c",
    "CHARGE PUMP": "#0f766e",
    "BOOST": "#b45309",
    "SPI + CONTROL": "#15803d",
    "PANEL RAILS": "#4b5563",
    "BATTERY": "#be123c",
    "BATTERY ADC": "#9d174d",
}

BLOCK_NOTES = {
    "MCU": "XIAO ESP32-C3, soldered by hand. Its USB-C mouth and its U.FL "
           "antenna share the left end, so the notch and the antenna keep-out "
           "are both on that edge. 23 x 22 mm of the 59 x 29 mm board.",
    "PANEL FPC": "24-pin 0.5 mm ZIF facing east, so the panel's tail makes one "
                 "gentle return bend around the edge instead of a crease. Its "
                 "pin order sets the running order of the whole east column.",
    "EPD POWER": "The panel's 3.3 V is switched, not permanent: Q1 is the "
                 "high-side FET and Q2 the level shifter that lets a 3.3 V "
                 "GPIO pull its gate down. Off, the panel draws nothing.",
    "CHARGE PUMP": "Makes VGL, about -20 V, by inverting the boost's switching "
                   "node through C13. That node swings 22 V and touches three "
                   "parts, all within 5 mm.",
    "BOOST": "Makes VGH, about +22 V. The SSD1680 has no converter of its own "
             "- it drives a gate and senses a current - so L1, Q5, D3 and C15 "
             "are the converter. This loop is the one thing that has to stay "
             "small.",
    "SPI + CONTROL": "Six 100 ohm damping resistors and the 5.1 k strap that "
                     "selects 4-wire SPI. Ordered to match the connector so "
                     "the escape lanes do not cross.",
    "PANEL RAILS": "One capacitor per supply pin, each sitting at its own pin. "
                   "Ten of the connector's last twelve pins are rails.",
    "BATTERY": "The cell's two solder pads, and the FET pair that connects the "
               "sense divider only while it is being read - otherwise it would "
               "drain the cell for ever.",
    "BATTERY ADC": "The 1 M / 330 k divider and its filter, hard against U1's "
                   "ADC pad. The only high-impedance node on the board, and "
                   "the only strip of copper left south of the module.",
}

# Where each block's name is drawn: inside it, along the top edge, which is
# where the board itself prints it. Outside, a name from the north row lands
# off the board entirely.
LABEL_AT = {name: (bx + bw / 2.0, by + 0.9)
            for name, bx, by, bw, _bh, _p in pb.BLOCKS}

EDGES = [
    ("U1", "USB-C, and the U.FL antenna lead"),
    ("J1", "the panel's own flat cable"),
    ("BAT1", "two wires to the cell behind the board"),
]


def main():
    def prepare(board):
        pb.place_fiducials(board)

    board, parts, missing, unplaced = preview.collect(
        pb.BOARD_PATH, pb.BLOCKS, prepare=prepare)
    clashes = (layout.check_courtyards(board, pb.BLOCKS)
               + layout.check_blocks_hold_their_parts(board, pb.BLOCKS))

    frame = (pb.BOARD_L, pb.BOARD_T, pb.BOARD_R, pb.BOARD_B)
    preview.write(
        OUT_HTML,
        title="Table Display Rev A",
        subtitle="Planned placement, %g x %g mm, drawn to scale from "
                 "place_board.py. Every part is its real courtyard after "
                 "the planned rotation."
                 % (pb.BOARD_R - pb.BOARD_L, pb.BOARD_B - pb.BOARD_T),
        frame=frame, blocks=pb.BLOCKS, parts=parts, clashes=clashes,
        missing=missing, unplaced=unplaced,
        colours=BLOCK_COLOURS, notes=BLOCK_NOTES, edges=EDGES,
        scale=SCALE, label_at=LABEL_AT)

    print("parts      %d drawn from their real courtyards" % len(parts))
    print("overlaps   %d" % len(clashes))
    for line in clashes:
        print("   " + line)
    print("wrote", OUT_HTML)
    return 0


if __name__ == "__main__":
    sys.exit(main())
