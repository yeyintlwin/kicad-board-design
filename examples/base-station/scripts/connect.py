"""Route one connection, between two named pads, and stop.

    <KiCad>/bin/python.exe scripts/connect.py R1.1 D1.2
    <KiCad>/bin/python.exe scripts/connect.py R1.1 D1.2 --dry-run
    <KiCad>/bin/python.exe scripts/connect.py D1.1 Q1.2 --bottom
    <KiCad>/bin/python.exe scripts/connect.py --list "DC IN + PROTECT"
    <KiCad>/bin/python.exe scripts/connect.py --rip V_IN

WHY ONE AT A TIME
Because a board routed all at once can only be judged all at once, and twenty
minutes is too long to wait to find out that a cost constant was wrong. One
connection takes a few seconds. The order they are made in is a decision worth
making deliberately rather than leaving to a priority list: --list ranks every
connection still to be made inside a group by how far apart its pads are, so the
closest pair can go first and the awkward ones can be looked at before they are
attempted rather than afterwards.

It uses route_board's own search and its own occupancy grid, with every piece of
copper already on the board claimed into it. Nothing here decides what is legal.

WHAT IT WILL NOT DO
It will not route GND. Ground is poured on both layers and stitched; a ground
track is a mistake, not a shortcut.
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

BOARD_PATH = rb.BOARD_PATH
GND = rb.GND_NET


def find_pad(pads, name):
    for pad in pads:
        if pad["ref"] == name:
            return pad
    raise SystemExit("no pad %r on the board" % name)


def connections_left(board, pads, block):
    """Every pair of pads in one block that share a net and are not yet joined.

    Ranked by how far apart they are, because that is the order they should be
    made in: the closest pair has the fewest ways to go wrong and takes the least
    room, and every one that is routed early is one less obstacle for the ones
    that are hard.
    """
    of_block = rb.place_board.BLOCKS
    names = {}
    for name, _x, _y, _w, _h, members in of_block:
        for entry in members:
            names[entry[0]] = name

    here = [p for p in pads
            if names.get(p["ref"].split(".")[0]) == block
            and p["net"] and p["net"] != GND
            and not p["net"].startswith("unconnected-")]

    by_net = {}
    for pad in here:
        by_net.setdefault(pad["net"], []).append(pad)

    out = []
    for net, group in by_net.items():
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                a, b = group[i], group[j]
                out.append((math.hypot(a["x"] - b["x"], a["y"] - b["y"]),
                            net, a["ref"], b["ref"]))
    return sorted(out)


def main():
    dry = "--dry-run" in sys.argv
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    board = pcbnew.LoadBoard(BOARD_PATH)
    pads = rb.collect_pads(board)

    if "--rip" in sys.argv:
        # Take one net's copper off again. Routing by hand means changing your
        # mind, and a net that has to be ripped up by hand in the GUI is a net
        # nobody re-tries.
        net = args[0]
        doomed = [item for item in board.GetTracks()
                  if item.GetNetname() == net]
        length = sum(pcbnew.ToMM(item.GetLength()) for item in doomed
                     if item.GetClass() == "PCB_TRACK")
        vias = sum(1 for item in doomed if item.GetClass() == "PCB_VIA")
        for item in doomed:
            board.Remove(item)
        pcbnew.SaveBoard(BOARD_PATH, board)
        print("%s: removed %d items, %.2f mm and %d vias"
              % (net, len(doomed), length, vias))
        return 0

    if "--list" in sys.argv:
        block = args[0] if args else "DC IN + PROTECT"
        rows = connections_left(board, pads, block)
        print("%s: %d pad pairs sharing a net" % (block, len(rows)))
        print("%-9s %-8s %-8s %8s" % ("NET", "FROM", "TO", "mm"))
        for distance, net, a, b in rows:
            print("%-9s %-8s %-8s %8.2f" % (net, a, b, distance))
        return 0

    if len(args) != 2:
        print(__doc__.strip().splitlines()[0])
        print("usage: connect.py <padA> <padB> [--dry-run]")
        return 2

    first, second = find_pad(pads, args[0]), find_pad(pads, args[1])
    net = first["net"]
    if net != second["net"]:
        raise SystemExit("%s is on %s and %s is on %s - different nets"
                         % (args[0], net, args[1], second["net"]))
    if net == GND:
        raise SystemExit("GND is poured, not routed")

    # The grid, with every piece of copper already on the board claimed into it.
    tracks, vias, _exact = straighten.read_geometry(board)
    occ = straighten.build_occupancy(pads, tracks, vias, skip_net=None)

    starts = rb.pad_cells(first)
    goals = rb.pad_cells(second)

    if "--bottom" in sys.argv:
        # Asked for explicitly: down through a via, across the bottom, back up.
        # The prices are simply inverted for the search, so the same code finds
        # the same kind of path - it just wants the other layer this time. Use it
        # when the top face is full and the connection is worth a slot in the
        # plane; it is not the default, and the default is not an accident.
        original = dict(rb.STEP_COST)
        rb.STEP_COST[pcbnew.F_Cu] = 100
        rb.STEP_COST[pcbnew.B_Cu] = 10
        try:
            path = rb.astar(occ, net, starts, goals, via_cost=10)
        finally:
            rb.STEP_COST.update(original)
        how = "through the bottom layer, as asked"
    else:
        # The layer policy: the top layer alone first, so anything that ends up
        # on the bottom is there because there was no way round.
        path = rb.astar(occ, net, starts, goals, top_only=True)
        how = "top layer only"
        if path is None:
            path = rb.astar(occ, net, starts, goals)
            how = "with a crossing"
        if path is None:
            path = rb.astar(occ, net, starts, goals, via_cost=0)
            how = "with free layer changes"
    if path is None:
        # Not "move a part". A placement that has been settled is not re-opened
        # because one track is awkward: the move invalidates every track already
        # drawn near it, and the work goes round another loop of ripping and
        # redrawing without ever converging. The levers are the order the
        # connections are made in and the cost constants, and neither of those
        # invalidates copper that is already down.
        print("%s -> %s  NO 45 DEGREE PATH. Try it earlier in the order, or "
              "look at the constants - the placement is not the lever."
              % (args[0], args[1]))
        return 1

    segments, new_vias = rb.path_to_segments(path)
    # No mitre pass: see the note in route_board's route_net. The search draws
    # real diagonals, and a 0.57 mm mitre is not one.

    length = 0.0
    for (layer, c1, r1), (_l, c2, r2) in segments:
        length += math.hypot(rb.to_x(c2) - rb.to_x(c1), rb.to_y(r2) - rb.to_y(r1))
    direct = math.hypot(first["x"] - second["x"], first["y"] - second["y"])

    print("%s -> %s on %s" % (args[0], args[1], net))
    print("  %s" % how)
    print("  %.2f mm of track against %.2f mm straight line (%.0f%% longer)"
          % (length, direct, 100.0 * (length / direct - 1.0) if direct else 0))
    print("  %d segments, %d vias" % (len(segments), len(new_vias)))

    if dry:
        print("dry run; board not saved")
        return 0

    rb.emit(board, first["pad"].GetNetCode(), net, segments, new_vias, occ)
    pcbnew.SaveBoard(BOARD_PATH, board)
    print("saved", BOARD_PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
