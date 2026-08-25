"""Tie the table display's two ground pours together.

    <KiCad>/bin/python.exe hardware/table-display/scripts/stitch.py --dry-run
    <KiCad>/bin/python.exe hardware/table-display/scripts/stitch.py
    <KiCad>/bin/python.exe hardware/table-display/scripts/stitch.py --pitch 10

Two passes, in the order they earn their place:

  1. A return via beside every signal via already on the board. A signal that
     changes layer moves its return current to the other plane and needs
     somewhere to cross with it. These matter most, so they go down first.
  2. A lattice of clusters of four over whatever open copper is left.

It reads the copper that is already there rather than assuming the router put it
there, so it works over a board somebody routed by hand. Everything it needs to
know about clearances, via sizes and the grid it asks route_board.py; the
passes themselves are in hardware/lib/stitching.py, shared with the base
station.

Run after the signals are routed and before scripts/zones.py, then refill:
    kicad-cli pcb drc --refill-zones --save-board <board>
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
PROJECT = os.path.dirname(HERE)
LIB = os.path.join(os.path.dirname(os.path.dirname(PROJECT)), "lib")
if LIB not in sys.path:
    sys.path.insert(0, LIB)

import pcbnew                                   # noqa: E402
import stitching                                # noqa: E402
import place_board as pb                        # noqa: E402
import route_board as rb                        # noqa: E402

# Centre to centre between tie points.
#
# 8, not the base station's 18. That board is 100 x 92 mm and 18 mm still gives
# it a lattice; this one is 59 x 29 and the same pitch would fit two rows of
# four points, most of which land on parts. A wavelength in FR4 at 2.4 GHz is
# 60 mm, so 8 mm is comfortably under a tenth of one and the count stays small
# because the board is small. Sweep it with --dry-run before changing it.
PITCH = 8.0
# Centre to centre inside one cluster. 1.0 mm leaves 0.4 mm of laminate between
# two 0.6 mm annular rings, which a fabricator will hold.
SPACING = 1.0
# Keep the lattice off the board edge.
EDGE = 1.5

FRAME = (pb.BOARD_L, pb.BOARD_T, pb.BOARD_R, pb.BOARD_B)
# Fiducials are not pads, so they are not on the occupancy grid. Their mask
# opening is 2 mm across and a fabricator wants clear copper around it.
KEEPOUTS = [(x, y, 2.2) for _ref, x, y in pb.FIDUCIALS]


def main():
    dry = "--dry-run" in sys.argv
    # Islands only exist once the pours are filled, so that pass is a second
    # run: stitch -> zones -> refill -> stitch --islands -> refill.
    islands_only = "--islands" in sys.argv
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

    gnd_code = stitching.ground_net_code(pads, rb.GND_NET)
    if gnd_code is None:
        print("no GND net on this board")
        return 2

    if islands_only:
        islands = stitching.orphan_islands(rb.BOARD_PATH)
        spots, missed = stitching.island_vias(rb, occ, islands, spacing=spacing)
        print("stranded pieces of pour       %d" % len(islands))
        for layer, area, polygon in islands:
            xs = [p[0] for p in polygon]
            ys = [p[1] for p in polygon]
            print("   %-5s %5.2f mm2  x %.2f..%.2f  y %.2f..%.2f"
                  % (layer, area, min(xs), max(xs), min(ys), max(ys)))
        print("  vias placed inside them     %d" % len(spots))
        for where in missed:
            print("  NO ROOM at (%.2f, %.2f) - this piece stays stranded" % where)
        if dry:
            print("dry run; board not saved")
            return 0
        made = stitching.place_vias(rb, board, spots, gnd_code)
        pcbnew.SaveBoard(rb.BOARD_PATH, board)
        print("added %d ground vias" % made)
        print("saved", rb.BOARD_PATH)
        print("refill the pours again: kicad-cli pcb drc --refill-zones "
              "--save-board")
        return 1 if missed else 0

    signal_vias = [(rb.to_x(col), rb.to_y(row)) for net, col, row in vias
                   if net != rb.GND_NET]
    returns = stitching.return_vias(rb, occ, signal_vias, spacing=spacing)
    clusters, skipped = stitching.lattice(
        rb, occ, FRAME, KEEPOUTS, pitch=pitch, spacing=spacing, edge=EDGE)

    print("signal vias on the board      %d" % len(signal_vias))
    print("  return vias placed          %d  (%d had no room)"
          % (len(returns), len(signal_vias) - len(returns)))
    print("lattice %g mm, clusters of four at %g mm" % (pitch, spacing))
    print("  clusters placed             %d" % len(clusters))
    print("  lattice points skipped      %d" % skipped)
    print("  vias in total               %d"
          % (len(returns) + 4 * len(clusters)))

    if dry:
        print("dry run; board not saved")
        return 0

    made = stitching.place_vias(rb, board, returns + clusters, gnd_code)
    pcbnew.SaveBoard(rb.BOARD_PATH, board)
    print("added %d ground vias" % made)
    print("saved", rb.BOARD_PATH)
    print("next: scripts/zones.py writes the pours, then refill them with")
    print("      kicad-cli pcb drc --refill-zones --save-board")
    return 0


if __name__ == "__main__":
    sys.exit(main())
