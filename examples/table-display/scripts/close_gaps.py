"""Finish the last connections a hand-routed board is missing.

    <KiCad>/bin/python.exe hardware/table-display/scripts/close_gaps.py --dry-run
    <KiCad>/bin/python.exe hardware/table-display/scripts/close_gaps.py

Routing by hand leaves ends. This connects a named pad to the copper its net
already has, using the board's own A* search over the board's own occupancy grid
- so the new copper obeys the same clearances as everything the router laid, and
it routes around what is already there rather than through it.

WHY IT IS NOT route_board.py
That script routes a net from nothing, and re-running it over a hand-routed
board would lay a second set of tracks beside the first. This starts from the
copper that is there and adds only what is missing.

WHY SOME LINKS ARE LISTED AS EXPLICIT SEGMENTS
Two pads of the same net on a 0.5 mm connector cannot be joined by the grid
search: each pad's clearance halo covers its neighbour's cells, so every cell
between them is marked contested and no path exists. The search is right to
refuse - the halo is what keeps foreign copper out - but two pads of the *same*
net have no clearance to keep from each other. Those go in DIRECT, as the
straight line a person would draw.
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
import route_board as rb                        # noqa: E402

# (net, from, to, layer) - a straight run between two points of one net.
#
# J1 pins 15 (VDDIO) and 16 (VCI) are both EPD_3V3 and sit 0.5 mm apart. The
# hand routing reached pin 16 and stopped. Nothing may pass between two
# neighbouring connector pads except their own net, and this is their own net.
DIRECT = [
    ("EPD_3V3", (142.30, 101.75), (142.30, 101.25), pcbnew.F_Cu),
]

# Pads to reach from wherever their net already is, by search.
#
# R1 is Q1's gate pull-up. Its east pad was never connected to anything; the
# nearest Q1_GATE copper is 5.8 mm west, at Q1's own gate.
SEARCH = ["R1.2"]


def net_copper_cells(rb_, tracks, vias, net):
    """Every grid cell the net already occupies - where a search may start."""
    cells = set()
    for name, layer, start, end in tracks:
        if name != net:
            continue
        for col, row in stitching.cells_on(start, end):
            cells.add((layer, col, row))
    for name, col, row in vias:
        if name != net:
            continue
        for layer in rb_.LAYERS:
            cells.add((layer, col, row))
    return cells


def main():
    dry = "--dry-run" in sys.argv

    board = pcbnew.LoadBoard(rb.BOARD_PATH)
    pads = rb.collect_pads(board)
    by_ref = {pad["ref"]: pad for pad in pads}
    tracks, vias, _exact = stitching.read_geometry(rb, board)
    # Every net's copper is on the grid, including the nets being finished: the
    # search has to start from theirs and steer around everyone else's.
    occ = stitching.build_occupancy(rb, pads, tracks, vias)

    added = 0

    for net, (x1, y1), (x2, y2), layer in DIRECT:
        code = next((p["pad"].GetNetCode() for p in pads if p["net"] == net), None)
        if code is None:
            print("%-10s no such net on the board" % net)
            continue
        print("%-10s direct link (%.2f, %.2f) -> (%.2f, %.2f) on %s"
              % (net, x1, y1, x2, y2, board.GetLayerName(layer)))
        if dry:
            continue
        track = pcbnew.PCB_TRACK(board)
        track.SetStart(rb.point(x1, y1))
        track.SetEnd(rb.point(x2, y2))
        track.SetWidth(rb.mm(rb.net_width(net)))
        track.SetLayer(layer)
        track.SetNetCode(code)
        board.Add(track)
        added += 1

    failures = 0
    for ref in SEARCH:
        pad = by_ref.get(ref)
        if pad is None:
            print("%-10s not on the board" % ref)
            failures += 1
            continue
        net = pad["net"]
        starts = net_copper_cells(rb, tracks, vias, net)
        if not starts:
            print("%-10s %s has no copper to start from" % (ref, net))
            failures += 1
            continue
        goals = rb.pad_cells(pad)
        path = rb.astar(occ, net, starts, goals)
        if path is None:
            path = rb.astar(occ, net, starts, goals, via_cost=0)
        if path is None:
            print("%-10s %-10s NO ROUTE from %d cells of existing copper"
                  % (ref, net, len(starts)))
            failures += 1
            continue
        segments, path_vias = rb.path_to_segments(path)
        segments = rb.mitre_corners(segments, occ, net)
        print("%-10s %-10s routed: %d segments, %d vias"
              % (ref, net, len(segments), len(path_vias)))
        if dry:
            continue
        rb.emit(board, pad["pad"].GetNetCode(), net, segments, path_vias, occ)
        added += len(segments)

    if dry:
        print("dry run; board not saved")
        return 0

    pcbnew.SaveBoard(rb.BOARD_PATH, board)
    print("added %d pieces of copper" % added)
    print("saved", rb.BOARD_PATH)
    print("refill the pours: kicad-cli pcb drc --refill-zones --save-board")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
