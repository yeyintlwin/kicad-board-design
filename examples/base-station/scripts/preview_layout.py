"""Draw the base station's planned placement as a web page.

    <KiCad>/bin/python.exe hardware/base-station/scripts/preview_layout.py
    python -m http.server 8347 --directory build            # then open the page

WHY THIS EXISTS
A KiCad render is the last thing in the pipeline, which makes it the most
expensive place to discover that a block is in the wrong corner. This page is the
first thing: it shows the board to scale, every functional block as a labelled
frame, and every part drawn at its true courtyard size, so the layout can be
argued about while changing it still costs one line in BLOCKS.

The drawing itself is in hardware/lib/preview.py, shared with the table display.
What is here is only what is true of this board: a colour and a sentence per
block, and the list of what leaves the edges.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(HERE))), "lib")
if LIB not in sys.path:
    sys.path.insert(0, LIB)

import preview                       # noqa: E402
import place_board as pb             # noqa: E402  - needs HERE on the path first

OUT_HTML = os.path.join(pb.PROJECT, "build", "layout-preview.html")

# Screen pixels per board millimetre. 6 puts a 100 mm board at 600 px, which is
# readable on a laptop without scrolling and still lets an 0805 part show up as a
# recognisable rectangle rather than a dot.
SCALE = 6.0

BLOCK_COLOURS = {
    "DC IN + PROTECT": "#c2410c",
    "ETHERNET": "#0369a1",
    "3V3 LDO": "#7c3aed",
    "5V BUCK": "#b45309",
    "UART": "#0f766e",
    "TEST POINTS": "#4b5563",
    "GATEWAY": "#15803d",
    "TABLE RADIO": "#15803d",
    "INDICATORS + SETUP": "#be123c",
}

# Said in words on the page, because the drawing cannot say why.
BLOCK_NOTES = {
    "DC IN + PROTECT": "Barrel jack on the top edge. Fuse first, then the "
                       "reverse-polarity FET, then the TVS.",
    "ETHERNET": "W5500 module on a socket. Its RJ45 overhangs the top edge, "
                "beside the power jack, so one face of the case carries both.",
    "3V3 LDO": "Feeds the Ethernet module and nothing else. Sits next to it.",
    "5V BUCK": "9-12 V down to 5 V. The switching loop lives here and stays here.",
    "UART": "The two series resistors between the gateway and the radio.",
    "TEST POINTS": "One row, probeable with the board face up.",
    "GATEWAY": "XIAO ESP32-S3 on sockets, lifts straight out. Antenna to the "
               "bottom edge.",
    "TABLE RADIO": "XIAO ESP32-C3 on sockets, lifts straight out. Antenna to "
                   "the bottom edge, 28 mm from the gateway's.",
    "INDICATORS + SETUP": "Three LEDs and the SETUP button, at the free corner "
                          "where a finger can reach.",
}

EDGES = [
    ("J1", "DC power in, 9-12 V"),
    ("U5", "Ethernet, RJ45"),
    ("U3", "Gateway antenna, U.FL"),
    ("U4", "Radio antenna, U.FL"),
    ("SW1", "SETUP button"),
]


def main():
    board, parts, missing, unplaced = preview.collect(
        pb.BOARD_PATH, pb.BLOCKS, prepare=pb.add_mechanical,
        place=lambda b, _blocks: pb.place_footprints(b))
    clashes = pb.check_courtyards(board) + pb.check_edges(board)

    frame = (pb.LEFT, pb.TOP, pb.RIGHT, pb.BOTTOM)
    preview.write(
        OUT_HTML,
        title="Base Station Rev B",
        subtitle="Planned placement, %g x %g mm, drawn to scale from "
                 "place_board.py. Nothing has been written to the board "
                 "file yet."
                 % (pb.RIGHT - pb.LEFT, pb.BOTTOM - pb.TOP),
        frame=frame, blocks=pb.BLOCKS, parts=parts, clashes=clashes,
        missing=missing, unplaced=unplaced,
        colours=BLOCK_COLOURS, notes=BLOCK_NOTES, edges=EDGES,
        scale=SCALE,
        # The name is drawn where the board actually silkscreens it, not at a
        # convenient corner - a preview that puts the label somewhere else is a
        # preview that lies about the board.
        label_at=pb.LABEL_AT)

    print("parts      %d drawn from their real courtyards" % len(parts))
    print("overlaps   %d" % len(clashes))
    for line in clashes:
        print("   " + line)
    print("wrote", OUT_HTML)
    return 0


if __name__ == "__main__":
    sys.exit(main())
