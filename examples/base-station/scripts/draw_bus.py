"""Lay copper along waypoints you chose yourself, and check it before it lands.

    <KiCad>/bin/python.exe scripts/draw_bus.py buses/eth.py
    <KiCad>/bin/python.exe scripts/draw_bus.py buses/eth.py --dry-run

WHY THIS EXISTS
Because a search is for when the answer is hidden. Look at B.Cu with
map_layer.py and it is empty; both ends are visible; the lane picks itself. A*
spent twenty million cells and five gigabytes failing to discover that, and the
answer took a second to see.

So this takes the answer as input. A bus file is a list of nets, each with the
points its track passes through, and this lays the copper - checking every cell
against the router's own occupancy grid first, and refusing the whole bus if one
cell is not free. Getting a waypoint wrong costs two seconds, which is what
makes drawing by hand practical.

WHAT IT ENFORCES, because these are the board's rules and not the router's
  - every segment runs at 0, 45, 90 or 135 degrees
  - a track ends exactly on the pad it claims to reach
  - nothing lands on another net's copper, pad or clearance
  - the whole bus, or none of it

WHAT IT DOES NOT ENFORCE
The cut-length rules. You are drawing this, so the proportions are yours; the
report prints every segment length so you can see what you drew.

A BUS FILE
    NETS = {
        "ETH_SCK": [(144.84, 97.02), (140.0, 97.02), (120.0, 117.0), ...],
    }
    LAYER = "B.Cu"          # optional, F.Cu by default

A point may carry a layer of its own - (x, y, "F.Cu") - and where the layer
changes between two points a VIA is placed there. That is how a bundle
crosses over itself: the two tracks that have to swap hop to the other side
for a few millimetres and come back, and every hole lands in one small area
instead of being scattered down the board.
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import pcbnew                                   # noqa: E402
import route_board as rb                        # noqa: E402
import straighten                               # noqa: E402

LAYERS = {"F.Cu": pcbnew.F_Cu, "B.Cu": pcbnew.B_Cu}


def load(path):
    source = open(path, "r", encoding="utf-8").read()
    space = {}
    exec(compile(source, path, "exec"), space)          # noqa: S102
    return space["NETS"], LAYERS[space.get("LAYER", "F.Cu")]


def angle_of(x1, y1, x2, y2):
    return round(math.degrees(math.atan2(y2 - y1, x2 - x1))) % 180


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry = "--dry-run" in sys.argv
    if not args:
        print("usage: draw_bus.py <bus file> [--dry-run]")
        return 2
    nets, layer = load(args[0])

    board = pcbnew.LoadBoard(rb.BOARD_PATH)
    pads = rb.collect_pads(board)
    tracks, vias, _exact = straighten.read_geometry(board)
    occ = straighten.build_occupancy(pads, tracks, vias,
                                     skip_net=sorted(nets.keys()))

    codes, pad_at = {}, {}
    for pad in pads:
        if pad["net"]:
            codes.setdefault(pad["net"], pad["pad"].GetNetCode())
            pad_at.setdefault(pad["net"], []).append((pad["ref"], pad["x"], pad["y"]))

    print("%-10s %8s %6s %5s  %s"
          % ("NET", "LENGTH", "SEGS", "VIAS", "SEGMENTS"))
    problems, planned, vias_wanted = [], [], []
    for net, points in nets.items():
        if net not in codes:
            problems.append("%s is not a net on this board" % net)
            continue
        shape, total = [], 0.0
        walk = [(q[0], q[1], LAYERS[q[2]] if len(q) > 2 else layer)
                for q in points]
        for (x1, y1, l1), (x2, y2, l2) in zip(walk, walk[1:]):
            if l1 != l2:
                # A layer change is a via, and a via is one point, so the
                # two ends of it have to be the same point.
                if abs(x1 - x2) > 0.001 or abs(y1 - y2) > 0.001:
                    problems.append("%s: changes layer between %.2f,%.2f and %.2f,%.2f - a via is one point"
                                    % (net, x1, y1, x2, y2))
                else:
                    vias_wanted.append((net, x1, y1))
                continue
            a = angle_of(x1, y1, x2, y2)
            length = math.hypot(x2 - x1, y2 - y1)
            total += length
            if a not in (0, 45, 90, 135):
                problems.append("%s: %.2f,%.2f -> %.2f,%.2f is at %d degrees"
                                % (net, x1, y1, x2, y2, a))
            shape.append("%.2f" % length)
            planned.append((net, l1, x1, y1, x2, y2))
        # Both ends have to be a pad of this net, or the bus does not connect.
        for end in (points[0], points[-1]):
            if not any(abs(px - end[0]) < 0.3 and abs(py - end[1]) < 0.3
                       for _r, px, py in pad_at.get(net, [])):
                problems.append("%s: %.2f,%.2f is not one of its pads"
                                % (net, end[0], end[1]))
        print("%-10s %8.2f %6d %5d  %s"
              % (net, total, len(shape),
                 sum(1 for v in vias_wanted if v[0] == net), " ".join(shape)))

    # Every cell, against the grid, before anything is laid - AND against the
    # rest of the bus. The grid is built with all of the bus's nets left off it,
    # so without this second part the tracks cannot see each other: MOSI and SCK
    # were laid crossing, and it was DRC that noticed rather than this.
    #
    # Each net is claimed into the grid as soon as it has been checked, exactly
    # the way emit() does it, so the next one is checked against it.
    for net in nets:
        rows = [r for r in planned if r[0] == net]
        cells = []
        for _n, seg_layer, x1, y1, x2, y2 in rows:
            a = (rb.to_col(x1), rb.to_row(y1))
            b = (rb.to_col(x2), rb.to_row(y2))
            for col, row in straighten.cells_on(a, b):
                if not rb.cell_free(occ, net, seg_layer, col, row, 0):
                    problems.append("%s: %.2f,%.2f is not free on %s"
                                    % (net, rb.to_x(col), rb.to_y(row),
                                       "B.Cu" if seg_layer == pcbnew.B_Cu
                                       else "F.Cu"))
                    break
                owner = occ.get(seg_layer, col, row)
                if owner == "" or (owner is not None and owner != net):
                    problems.append("%s: %.2f,%.2f belongs to %s"
                                    % (net, rb.to_x(col), rb.to_y(row),
                                       owner or "a keep-out"))
                    break
                cells.append((seg_layer, col, row))
        margin = rb.MAX_CLEARANCE + rb.net_width(net) / 2.0 + rb.WIDTH_MAX / 2.0
        for seg_layer, col, row in cells:
            x, y = rb.to_x(col), rb.to_y(row)
            occ.claim_rect(seg_layer, x - margin, y - margin,
                           x + margin, y + margin, net)
        # Per layer. force_cells() forces on the layer it is given, so passing
        # the bus's default layer for every cell marked the F.Cu crossovers as
        # occupied on B.Cu as well - and the two tracks the crossover exists to
        # pass OVER were then refused, at exactly the coordinates it covers.
        for seg_layer in {c[0] for c in cells}:
            occ.force_cells(seg_layer,
                            {c for c in cells if c[0] == seg_layer}, net)
        for _n, x, y in [v for v in vias_wanted if v[0] == net]:
            if not rb.via_fits(occ, net, rb.to_col(x), rb.to_row(y)):
                problems.append("%s: a via does not fit at %.2f,%.2f"
                                % (net, x, y))

    print()
    if problems:
        print("REFUSED, %d problems, nothing written:" % len(problems))
        for line in problems[:14]:
            print("  " + line)
        if len(problems) > 14:
            print("  ... and %d more" % (len(problems) - 14))
        return 1

    if dry:
        print("every segment is legal and every cell is free; dry run")
        return 0

    for net, seg_layer, x1, y1, x2, y2 in planned:
        track = pcbnew.PCB_TRACK(board)
        track.SetStart(rb.point(x1, y1))
        track.SetEnd(rb.point(x2, y2))
        track.SetWidth(rb.mm(rb.net_width(net)))
        track.SetLayer(seg_layer)
        track.SetNetCode(codes[net])
        board.Add(track)
    for net, x, y in vias_wanted:
        via = pcbnew.PCB_VIA(board)
        via.SetPosition(rb.point(x, y))
        via.SetDrill(rb.mm(rb.VIA_DRILL))
        via.SetWidth(rb.mm(rb.VIA_DIAMETER))
        via.SetNetCode(codes[net])
        board.Add(via)
    pcbnew.SaveBoard(rb.BOARD_PATH, board)
    print("laid %d segments and %d vias" % (len(planned), len(vias_wanted)))
    print("saved", rb.BOARD_PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
