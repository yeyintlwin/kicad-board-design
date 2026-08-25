"""Route what is left once every block is finished inside itself.

    <KiCad>/bin/python.exe scripts/route_between.py
    <KiCad>/bin/python.exe scripts/route_between.py --dry-run
    <KiCad>/bin/python.exe scripts/route_between.py --skip "TEST POINTS"
    <KiCad>/bin/python.exe scripts/route_between.py --top-only --only "+5V"

WHAT IS DIFFERENT FROM route_group
Nothing about the geometry. The rules, the costs and the search are the same
ones; only the work list changes. Inside a block the list is pad pairs in that
block. Here it is **whatever is still in two pieces**, wherever it lives, and the
pieces are read off the copper already on the board rather than assumed.

So this does not need to know which connections the block passes made. It reads
each net's existing copper, works out how many separate islands that net is in,
and joins the islands - closest pair first, exactly as inside a block. Run it
twice and the second run has nothing to do.

WHAT IT LEAVES ALONE
GND, always: it is poured on both layers and stitched, and a ground track is a
mistake rather than a shortcut.

And whatever --skip names. TEST POINTS is the one worth skipping while the board
is being built: a test point is by definition a tap onto somebody else's net, so
routing them early lays copper across the board for connections that carry no
signal of their own and gets in the way of the ones that do. They cost nothing
to add at the end, once the real nets have chosen their paths.
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import pcbnew                                   # noqa: E402
import route_board as rb                        # noqa: E402
import route_group as rg                        # noqa: E402
import straighten                               # noqa: E402

BOARD_PATH = rb.BOARD_PATH
GND = rb.GND_NET


def islands(board):
    """Each net's existing copper, grouped into connected pieces.

    A piece is a set of (layer, col, row). Two pieces that share a cell are the
    same piece; a via belongs to both layers at its position, which is what makes
    a crossing one piece rather than three.
    """
    tracks, vias, _exact = straighten.read_geometry(board)
    pieces = {}
    for net, layer, start, end in tracks:
        if net == GND or not net:
            continue
        cells = {(layer, col, row) for col, row in straighten.cells_on(start, end)}
        pieces.setdefault(net, []).append(cells)
    for net, col, row in vias:
        if net == GND or not net:
            continue
        pieces.setdefault(net, []).append({(layer, col, row) for layer in rb.LAYERS})

    merged = {}
    for net, groups in pieces.items():
        out = []
        for cells in groups:
            touching = [piece for piece in out if piece & cells]
            for piece in touching:
                out.remove(piece)
                cells = cells | piece
            out.append(cells)
        # One pass can leave two pieces that only became adjacent through a
        # third, so it repeats until nothing merges.
        changed = True
        while changed:
            changed = False
            for i in range(len(out)):
                for j in range(i + 1, len(out)):
                    if out[i] & out[j]:
                        out[i] = out[i] | out[j]
                        del out[j]
                        changed = True
                        break
                if changed:
                    break
        merged[net] = out
    return merged


def main():
    dry = "--dry-run" in sys.argv
    top_only = "--top-only" in sys.argv
    bottom = "--bottom" in sys.argv
    skip_blocks = set()
    only = None
    argv = sys.argv[1:]
    for i, arg in enumerate(argv):
        if arg == "--skip":
            skip_blocks.add(argv[i + 1])
        elif arg.startswith("--skip="):
            skip_blocks.add(arg[len("--skip="):])
        elif arg == "--only":
            only = set(argv[i + 1].split(","))
        elif arg.startswith("--only="):
            only = set(arg[len("--only="):].split(","))
    changed = rg.overrides(argv)
    for name, (was, now) in sorted(changed.items()):
        print("  %s %s -> %s" % (name, was, now))

    board = pcbnew.LoadBoard(BOARD_PATH)
    pads = rb.collect_pads(board)
    blocks = rg.block_of()

    live = []
    for pad in pads:
        net = pad["net"]
        if not net or net == GND or net.startswith("unconnected-"):
            continue
        if only and net not in only:
            continue
        if blocks.get(pad["ref"].split(".")[0]) in skip_blocks:
            continue
        live.append(pad)
    rg.label_duplicates(live)

    # Seed the components from copper that is already down, so anything the
    # block passes joined is joined here too, without being told.
    pieces = islands(board)
    joined = rg.Joined()
    for pad in live:
        cells = rb.pad_cells(pad)
        joined.hold(rg.pad_key(pad), cells)
        for piece in pieces.get(pad["net"], []):
            if piece & cells:
                # A pad and the copper it sits on are one component, and so are
                # two pads on the same piece.
                anchor = ("piece", pad["net"], min(sorted(piece)))
                joined.hold(anchor, piece)
                joined.union(anchor, rg.pad_key(pad))
                break

    rows = []
    by_net = {}
    for pad in live:
        by_net.setdefault(pad["net"], []).append(pad)
    for net, group in by_net.items():
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                a, b = group[i], group[j]
                rows.append((math.hypot(a["x"] - b["x"], a["y"] - b["y"]),
                             net, a, b))
    rows.sort(key=lambda row: row[0])

    todo = [r for r in rows if not joined.joined(rg.pad_key(r[2]), rg.pad_key(r[3]))]
    print("%d nets live, %d pad pairs, %d still to join%s"
          % (len(by_net), len(rows), len(todo),
             " (trial, nothing written)" if dry else ""))
    if skip_blocks:
        print("skipping %s, and GND always" % ", ".join(sorted(skip_blocks)))
    if top_only:
        print("F.Cu only - a connection that will not go on the top face fails")
    if bottom:
        # THE PRICES ARE INVERTED, NOT THE LAYER FORCED. A pad is on the top
        # face, so every one of these still starts and ends up here; making the
        # bottom cheap simply means the track dives as soon as it is clear of
        # its pad and stays down until it has to surface. Forcing B.Cu outright
        # would ask for copper on a layer the pads are not on.
        #
        # A bundle on purpose. Six signals that run together cut ONE slot in the
        # ground plane; the same six routed one at a time, each finding its own
        # way down, cut six. The slot still has to be stitched along both edges
        # afterwards so the return current has somewhere to go.
        rb.STEP_COST[pcbnew.F_Cu] = 100
        rb.STEP_COST[pcbnew.B_Cu] = 10
        print("B.Cu - the layer prices are inverted, so these dive and stay "
              "down. One slot in the plane, not six.")
    print()
    print("%-12s %-9s %-9s %7s %7s %7s %7s %5s  %s"
          % ("NET", "FROM", "TO", "direct", "track", "square", "45 cut",
             "vias", "how"))

    tracks, vias, _exact = straighten.read_geometry(board)
    occ = straighten.build_occupancy(pads, tracks, vias, skip_net=None)

    refused_pairs = set()
    made = failed = 0
    total = 0.0
    all_cuts, all_square = [], []
    via_count = 0

    for direct, net, first, second in rows:
        ka, kb = rg.pad_key(first), rg.pad_key(second)
        if joined.joined(ka, kb):
            continue
        pair = frozenset((joined.find(ka), joined.find(kb)))
        if pair in refused_pairs:
            print("%-12s %-9s %-9s %7.2f %7s %7s %7s %5s  refused above, and "
                  "nothing since could have opened a path"
                  % (net, first["label"], second["label"], direct,
                     "-", "-", "-", "-"))
            continue

        starts, goals = joined.copper(ka), joined.copper(kb)
        short_cut_ok = joined.pad_cells(kb)

        path = None
        if top_only:
            # ONE LAYER, AND NO FALLBACK. Asked for explicitly, and different
            # from the layer policy: the policy prices the bottom layer so a
            # crossing has to earn its slot in the plane, and this forbids it
            # outright. A connection that will not go on the top face fails and
            # says so, rather than quietly cutting the plane to get through.
            path = rb.astar(occ, net, starts, goals, top_only=True,
                            short_cut_ok=short_cut_ok)
        elif bottom:
            # A via has to be cheap here or the dive never pays for itself over
            # a short run, and the bus arrives in pieces - some down, some not.
            path = rb.astar(occ, net, starts, goals, via_cost=10,
                            short_cut_ok=short_cut_ok)
        else:
            if rb.TOP_FIRST:
                path = rb.astar(occ, net, starts, goals, top_only=True,
                                short_cut_ok=short_cut_ok)
            if path is None:
                path = rb.astar(occ, net, starts, goals,
                                short_cut_ok=short_cut_ok)
            if path is None:
                path = rb.astar(occ, net, starts, goals, via_cost=0,
                                short_cut_ok=short_cut_ok)
        if path is None:
            print("%-12s %-9s %-9s %7.2f %7s %7s %7s %5s  NO PATH: %s"
                  % (net, first["label"], second["label"], direct,
                     "-", "-", "-", "-", rb.LAST_FAILURE or "unknown"))
            refused_pairs.add(pair)
            failed += 1
            continue

        segments, new_vias = rb.path_to_segments(path)
        square, cuts = rg.shape_of(segments)
        length = sum(square) + sum(cuts)
        bottom = sum(math.hypot(rb.to_x(b[1]) - rb.to_x(a[1]),
                                rb.to_y(b[2]) - rb.to_y(a[2]))
                     for a, b in segments if a[0] == pcbnew.B_Cu)
        laid = rb.emit(board, first["pad"].GetNetCode(), net,
                       segments, new_vias, occ)
        joined.union(ka, kb, laid)
        refused_pairs.clear()
        made += 1
        total += length
        all_cuts.extend(cuts)
        all_square.extend(square)
        via_count += len(new_vias)
        print("%-12s %-9s %-9s %7.2f %7.2f %7.2f %7s %5d  %s"
              % (net, first["label"], second["label"], direct, length,
                 sum(square),
                 ("%.2f-%.2f" % (min(cuts), max(cuts))) if cuts else "none",
                 len(new_vias),
                 "top" if not bottom else "crosses, %.2f mm under" % bottom))

    print()
    whole, broken = [], []
    for net, group in sorted(by_net.items()):
        roots = {joined.find(rg.pad_key(p)) for p in group}
        (whole if len(roots) == 1 else broken).append((net, len(group), len(roots)))
    for net, count, _ in whole:
        print("%-12s whole - %d pads on one piece of copper" % (net, count))
    for net, count, pieces_left in broken:
        print("%-12s BROKEN - %d pads in %d pieces" % (net, count, pieces_left))

    if not dry:
        pcbnew.SaveBoard(BOARD_PATH, board)
    print()
    print("%d links made, %d refused, %.2f mm of copper, %d vias"
          % (made, failed, total, via_count))
    if all_cuts:
        average = sum(all_cuts) / len(all_cuts)
        print("45 degree cuts: %d of them, %.2f to %.2f mm, %.2f mm on average"
              % (len(all_cuts), min(all_cuts), max(all_cuts), average))
        if all_square:
            print("run to cut:     %.1f  (lib/spiral.py measures 2.6)"
                  % ((sum(all_square) / len(all_square)) / average))
    print("nothing written" if dry else "saved " + BOARD_PATH)
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
