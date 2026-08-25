"""Tie the two ground pours together, four vias at a time.

    <KiCad>/bin/python.exe scripts/stitch.py
    <KiCad>/bin/python.exe scripts/stitch.py --dry-run
    <KiCad>/bin/python.exe scripts/stitch.py --pitch 7 --spacing 1.0

WHY THE POURS NEED TYING AT ALL
Two pours on two layers are two separate pieces of copper. A signal that has
crossed to the bottom layer has its return current on the top one, and where the
two are not joined that current has to go round the end of the board to get
back. The loop it makes is the antenna. Vias through both pours give it
somewhere to cross.

WHY FOUR AT A TIME, and not one
A tie point is only as good as the inductance of the metal in it, and a single
0.3 mm barrel is about a nanohenry. Four in parallel is a quarter of that, and
at the frequencies a switching regulator and two 2.4 GHz radios put on this
board that is the difference between a plane and a plane with a resistor in it.
Four also survives one via being drilled badly.

WHERE THEY GO
On a lattice, and only where all four fit. The check is the router's own
occupancy grid - the same one that decided whether a track fits - so a cluster
never lands on a pad, a track, or another net's clearance. Points that do not
fit are skipped, which thins the lattice under the parts and fills it in over
open copper, which is where it is wanted.

ALL FOUR OR NONE. A cluster with two of its vias dropped is not a smaller
cluster, it is an off-centre one, and the lattice stops being a lattice.
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(HERE))), "lib")
if LIB not in sys.path:
    sys.path.insert(0, LIB)

import pcbnew                                   # noqa: E402
import place_board as pb                        # noqa: E402
import route_board as rb                        # noqa: E402
import stitching                                # noqa: E402

GND = rb.GND_NET

# Centre to centre between the two pours' tie points.
#
# 18, not 7. At 7 mm the lattice came to 94 clusters and 376 holes, which is
# more drilling than this board's ground needs: both pours are nearly solid,
# only 23 signal vias cross layers at all, and a wavelength in FR4 at 2.4 GHz
# is 60 mm - so 18 mm is still under a third of one. 72 holes instead of 376.
#
# Sweep it and read the count before choosing: --pitch 10 gives 196, 14 gives
# 100, 18 gives 72, 22 gives 56. It takes a second and does not touch the
# board.
PITCH = 18.0
# Centre to centre inside one cluster of four. 1.0 mm leaves 0.4 mm of laminate
# between two 0.6 mm annular rings, which a fabricator will hold.
SPACING = 1.0
# Keep the lattice off the board edge and out of the mounting hardware's way.
EDGE = 2.0


def main():
    dry = "--dry-run" in sys.argv
    pitch, spacing = PITCH, SPACING
    argv = sys.argv[1:]
    for i, arg in enumerate(argv):
        if arg == "--pitch":
            pitch = float(argv[i + 1])
        elif arg == "--spacing":
            spacing = float(argv[i + 1])

    board = pcbnew.LoadBoard(rb.BOARD_PATH)
    pads = rb.collect_pads(board)
    tracks, vias, _exact = stitching.read_geometry(rb, board)
    occ = stitching.build_occupancy(rb, pads, tracks, vias)

    gnd_code = stitching.ground_net_code(pads, GND)
    if gnd_code is None:
        print("no GND net on this board")
        return 2

    # Mounting holes and fiducials are not in the occupancy grid as pads, so
    # they are kept clear by name.
    keepouts = [(x, y, 3.6) for x, y in pb.M3_HOLES]
    keepouts += [(x, y, 2.2) for x, y in pb.FIDUCIALS]

    placed, skipped = stitching.lattice(
        rb, occ, (pb.LEFT, pb.TOP, pb.RIGHT, pb.BOTTOM), keepouts,
        pitch=pitch, spacing=spacing, edge=EDGE)

    print("lattice %g mm, cluster of four at %g mm" % (pitch, spacing))
    print("  %d clusters placed, %d points skipped as occupied"
          % (len(placed), skipped))
    print("  %d vias" % (4 * len(placed)))

    if dry:
        print("dry run; board not saved")
        return 0

    stitching.place_vias(rb, board, placed, gnd_code)

    pcbnew.SaveBoard(rb.BOARD_PATH, board)
    print("saved", rb.BOARD_PATH)
    print("the pours need refilling now - kicad-cli pcb drc --refill-zones "
          "--save-board")
    return 0


if __name__ == "__main__":
    sys.exit(main())
