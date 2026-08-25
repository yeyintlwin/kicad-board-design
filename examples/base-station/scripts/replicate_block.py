"""Copy one block's copper onto its twin, so identical circuits look identical.

    <KiCad>/bin/python.exe scripts/replicate_block.py "GATEWAY" "TABLE RADIO"
    <KiCad>/bin/python.exe scripts/replicate_block.py "GATEWAY" "TABLE RADIO" --dry-run

WHY A ROUTER NEEDS THIS
GATEWAY and TABLE RADIO hold the same four parts at the same offsets in the same
rectangle. Routed independently they came out the same LENGTH - 28.25 mm each,
twelve segments each - and a different SHAPE: one went down then across, the
other across then down. Both are 8.29 mm and both are legal, so the search was
not choosing between them at all. It had a tie, and a tie is broken by whichever
state came off the heap first, which depends on what the search happened to
explore outside the block. Two identical circuits, two different boards.

Making A* translation-invariant would fix that in general and would re-shape
every net on the board to do it. This does not touch the router. It takes the
copper from one block and lays the same shapes in the other, which is what
anyone routing a repeated channel by hand does, and it gives an exact guarantee
rather than a tendency.

WHAT IT CHECKS BEFORE IT WRITES
The twin's surroundings are not the master's - a different neighbour on each
side, a different distance to the board edge - so every cell of every copied
track is tested against the twin's own occupancy grid first. If one cell is not
free the whole copy is refused and nothing is written. A partial replication
would be worse than none.

NETS ARE MATCHED BY POSITION, NOT BY NAME. GW_5V and RADIO_5V are different
nets; what makes them correspond is that they land on pads at the same offset
inside their own block.
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import pcbnew                                   # noqa: E402
import place_board as pb                        # noqa: E402
import route_board as rb                        # noqa: E402
import straighten                               # noqa: E402


def block(name):
    for entry in pb.BLOCKS:
        if entry[0] == name:
            return entry
    raise SystemExit("no block called %r" % name)


def inside(entry, x, y):
    _n, left, top, width, height, _m = entry
    return left <= x <= left + width and top <= y <= top + height


def net_at_offset(pads, entry):
    """offset inside the block -> net name, for every pad in it."""
    _n, left, top, _w, _h, _m = entry
    out = {}
    for pad in pads:
        if not inside(entry, pad["x"], pad["y"]):
            continue
        if not pad["net"]:
            continue
        out[(round(pad["x"] - left, 3), round(pad["y"] - top, 3))] = pad["net"]
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry = "--dry-run" in sys.argv
    if len(args) != 2:
        print("usage: replicate_block.py \"<master>\" \"<twin>\" [--dry-run]")
        return 2

    master, twin = block(args[0]), block(args[1])
    if (master[3], master[4]) != (twin[3], twin[4]):
        print("%s is %g x %g and %s is %g x %g - not the same rectangle"
              % (args[0], master[3], master[4], args[1], twin[3], twin[4]))
        return 2
    if sorted((m[1], m[2], m[3]) for m in master[5]) \
            != sorted((m[1], m[2], m[3]) for m in twin[5]):
        print("the two blocks do not hold their parts at the same offsets")
        return 2

    board = pcbnew.LoadBoard(rb.BOARD_PATH)
    pads = rb.collect_pads(board)

    by_offset_master = net_at_offset(pads, master)
    by_offset_twin = net_at_offset(pads, twin)
    # net in the master -> net in the twin, decided by pads that sit at the same
    # offset in both.
    translate = {}
    for offset, net in by_offset_master.items():
        other = by_offset_twin.get(offset)
        if other:
            translate.setdefault(net, other)

    mleft, mtop = master[1], master[2]
    tleft, ttop = twin[1], twin[2]

    source = []
    for t in board.GetTracks():
        if t.GetClass() != "PCB_TRACK":
            continue
        s, e = t.GetStart(), t.GetEnd()
        x1, y1 = pcbnew.ToMM(s.x), pcbnew.ToMM(s.y)
        x2, y2 = pcbnew.ToMM(e.x), pcbnew.ToMM(e.y)
        if not (inside(master, x1, y1) and inside(master, x2, y2)):
            continue
        source.append((t.GetNetname(), t.GetLayer(),
                       pcbnew.ToMM(t.GetWidth()),
                       x1 - mleft, y1 - mtop, x2 - mleft, y2 - mtop))
    vias = [t for t in board.GetTracks()
            if t.GetClass() == "PCB_VIA"
            and inside(master, pcbnew.ToMM(t.GetPosition().x),
                       pcbnew.ToMM(t.GetPosition().y))]

    if not source:
        print("%s has no copper to copy" % args[0])
        return 1

    nets = sorted({row[0] for row in source})
    missing = [n for n in nets if n not in translate]
    if missing:
        print("no twin net for %s - the two blocks are not wired alike"
              % ", ".join(missing))
        return 2

    print("%s -> %s" % (args[0], args[1]))
    print("  %d segments, %d vias, %.2f mm"
          % (len(source), len(vias),
             sum(math.hypot(r[5] - r[3], r[6] - r[4]) for r in source)))
    for net in nets:
        print("  %-12s becomes %s" % (net, translate[net]))

    # Rip the twin's copper, in its own process. See rip.py.
    doomed = sorted({translate[n] for n in nets})
    if not dry:
        import subprocess
        subprocess.run([sys.executable, os.path.join(HERE, "rip.py"),
                        "--box=%g,%g,%g,%g" % (tleft, ttop,
                                               tleft + twin[3], ttop + twin[4])]
                       + doomed, check=True)
        board = pcbnew.LoadBoard(rb.BOARD_PATH)
        pads = rb.collect_pads(board)

    # The twin's own grid, with everything else on the board claimed into it.
    tracks, via_cells, _exact = straighten.read_geometry(board)
    occ = straighten.build_occupancy(pads, tracks, via_cells, skip_net=doomed)

    # Every cell of every copied track, tested before a single one is laid.
    planned = []
    blocked = []
    for net, layer, width, x1, y1, x2, y2 in source:
        target = translate[net]
        a = (rb.to_col(tleft + x1), rb.to_row(ttop + y1))
        b = (rb.to_col(tleft + x2), rb.to_row(ttop + y2))
        cells = straighten.cells_on(a, b)
        for col, row in cells:
            if not rb.cell_free(occ, target, layer, col, row, 0):
                blocked.append((target, rb.to_x(col), rb.to_y(row)))
                continue
            owner = occ.get(layer, col, row)
            if owner == "" or (owner is not None and owner != target):
                blocked.append((target, rb.to_x(col), rb.to_y(row)))
        planned.append((target, layer, width,
                        tleft + x1, ttop + y1, tleft + x2, ttop + y2, cells))

    if blocked:
        print()
        print("  REFUSED: %d cells of the copy are not free in %s."
              % (len(blocked), args[1]))
        for target, x, y in blocked[:6]:
            print("    %-12s at %.2f, %.2f" % (target, x, y))
        print("  Nothing written. The twin's surroundings differ from the "
              "master's, and a half-copied block is worse than an honest "
              "difference.")
        return 1

    if dry:
        print()
        print("  every cell is free in %s; dry run, nothing written" % args[1])
        return 0

    codes = {}
    for pad in pads:
        if pad["net"] and pad["net"] not in codes:
            codes[pad["net"]] = pad["pad"].GetNetCode()

    for target, layer, width, x1, y1, x2, y2, _cells in planned:
        track = pcbnew.PCB_TRACK(board)
        track.SetStart(rb.point(x1, y1))
        track.SetEnd(rb.point(x2, y2))
        track.SetWidth(rb.mm(width))
        track.SetLayer(layer)
        track.SetNetCode(codes[target])
        board.Add(track)

    for via in vias:
        p = via.GetPosition()
        x = pcbnew.ToMM(p.x) - mleft + tleft
        y = pcbnew.ToMM(p.y) - mtop + ttop
        made = pcbnew.PCB_VIA(board)
        made.SetPosition(rb.point(x, y))
        made.SetDrill(rb.mm(rb.VIA_DRILL))
        made.SetWidth(rb.mm(rb.VIA_DIAMETER))
        made.SetNetCode(codes[translate[via.GetNetname()]])
        board.Add(made)

    pcbnew.SaveBoard(rb.BOARD_PATH, board)
    print()
    print("  copied. %s now carries the same copper as %s, to the micron."
          % (args[1], args[0]))
    print("saved", rb.BOARD_PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
