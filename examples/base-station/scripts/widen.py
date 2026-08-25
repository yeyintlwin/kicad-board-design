"""Give the supply tracks all the copper the board still has room for.

    <KiCad>/bin/python.exe scripts/widen.py --dry-run
    <KiCad>/bin/python.exe scripts/widen.py
    <KiCad>/bin/python.exe scripts/widen.py --max 0.8

WHY A SUPPLY TRACK WANTS TO BE WIDER THAN IT HAS TO BE
0.50 mm of 35 um copper carries about 1.6 A at a 10 degree rise, and the worst
case on this board is near 0.75 A, so nothing here is thermally short. What extra
width buys is the other three things:

  resistance   0.50 mm from the jack to the regulator is about 60 mOhm. At 0.5 A
               that is 30 mV thrown away and turned into heat under the board.
               0.80 mm is 37 mOhm. Free millivolts.
  inductance   a wider track has less of it, and every one of the fast edges the
               buck makes has to travel this copper.
  margin       a track that is only just wide enough is a track that fails when
               somebody adds a second radio, or when the fabricator's copper
               comes out at the thin end of tolerance.

WHAT IS DELIBERATELY LEFT ALONE
SW_NODE. It is the one net where wider is WORSE: it swings the full input
voltage at the switching frequency, so its copper is an antenna whose strength
goes with its area. A buck's switch node is kept as small as it can be while
still carrying the current, and it already is.

FB, for the same family of reason - it is the regulator's high-impedance sense
node, and it wants to be thin, short and far away from SW_NODE.

HOW WIDE, AND WHO DECIDES
Not a chosen number. For each net this walks a ladder of widths from the top
down and keeps the widest one where EVERY segment still clears everything else,
measured on the router's own occupancy grid - the same grid that decided whether
the track fitted in the first place. So the answer is per net, and the number
that comes out is the board's answer rather than an opinion.

The check is not "does the copper collide". Other nets' halos were laid down
assuming whatever came past would be at most WIDTH_MAX (0.50 mm) wide, so a
track wider than that has to stand a further (width - WIDTH_MAX) / 2 back, and
that is exactly the ring cell_free() is asked for.

NECKS ARE LEFT AT THEIR OLD WIDTH. A segment with an end inside a pad keeps what
it had: a 0.9 mm 0603 pad cannot take a 1.0 mm track without the copper spilling
past the pad, and the taper is what a hand-routed supply looks like anyway.

NOTHING MOVES. This changes one number on tracks that already exist. No
centreline is touched, so nothing can come unconnected.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import pcbnew                                   # noqa: E402
import route_board as rb                        # noqa: E402
import straighten                               # noqa: E402

# Widest first; the first one that fits wins.
#
# TWO RUNGS, not five. With a fine ladder every segment finds its own private
# best fit and a ten-segment net comes out in four different widths - 1.00, 0.90,
# 0.70, 0.50 - which is nobody's idea of a supply rail. Two rungs give three
# widths at most on any net and each one means something you can say out loud:
# 1.00 where the board is open, 0.70 through a tight passage, 0.50 at a pad. The
# copper given up by rounding 0.90 down to 0.70 is a few milliohms on two
# segments.
LADDER = [1.00, 0.70]

# The supply path, and what each carries. Order is the order current flows.
WIDEN = [
    ("V_IN", "jack to fuse"),
    ("V_FUSED", "fuse to the reverse-polarity FET"),
    ("V_PROT", "FET to the regulator and the TVS"),
    ("+5V", "the regulator's output bus - the busiest net on the board"),
    ("GW_5V", "5 V to the gateway module"),
    ("RADIO_5V", "5 V to the table-radio module"),
    ("+3V3", "the LDO output"),
    ("GW_3V3", "3.3 V to the gateway"),
]

HOLD = {
    "SW_NODE": "the switching node - wider copper is a bigger antenna, "
               "not a better conductor",
    "FB": "the regulator's sense node - thin, short and away from SW_NODE",
}


def extra_cells(width):
    """How far back a track this wide has to stand from a foreign halo."""
    beyond = width / 2.0 - rb.WIDTH_MAX / 2.0
    if beyond <= 0:
        return 0
    return int(round(beyond / rb.GRID + 0.499))


def main():
    dry = "--dry-run" in sys.argv
    ceiling = max(LADDER)
    for i, arg in enumerate(sys.argv[1:]):
        if arg == "--max":
            ceiling = float(sys.argv[i + 2])

    board = pcbnew.LoadBoard(rb.BOARD_PATH)
    pads = rb.collect_pads(board)
    tracks, vias, _exact = straighten.read_geometry(board)

    by_net = {}
    for item in board.GetTracks():
        if item.GetClass() == "PCB_VIA":
            continue
        by_net.setdefault(item.GetNetname(), []).append(item)

    print("%-10s %5s %5s  %-6s %s" % ("NET", "from", "to", "segs", "why"))
    print("-" * 74)

    changes = []
    for net, why in WIDEN:
        items = by_net.get(net)
        if not items:
            print("%-10s %s" % (net, "no tracks on this net"))
            continue

        # This net's own copper comes off the grid, so it cannot block itself.
        occ = straighten.build_occupancy(pads, tracks, vias, skip_net=net)

        runs, necks = [], 0
        for item in items:
            s, e = item.GetStart(), item.GetEnd()
            sx, sy = pcbnew.ToMM(s.x), pcbnew.ToMM(s.y)
            ex, ey = pcbnew.ToMM(e.x), pcbnew.ToMM(e.y)
            if rb.inside_a_pad(sx, sy) or rb.inside_a_pad(ex, ey):
                necks += 1
                continue
            runs.append((item, item.GetLayer(),
                         (rb.to_col(sx), rb.to_row(sy)),
                         (rb.to_col(ex), rb.to_row(ey))))

        was = round(pcbnew.ToMM(items[0].GetWidth()), 3)
        if not runs:
            print("%-10s %5.2f %5s  %-6s %s"
                  % (net, was, "-", "%d necks" % necks,
                     "every segment ends on a pad"))
            continue

        # SEGMENT BY SEGMENT, not one width for the whole net. One tight passage
        # is enough to stop a net growing at all if the width has to be uniform,
        # and on this board that was three of the eight - including +5V, the one
        # that matters most. A supply that is fat where the board is open and
        # narrows through the one gap is also what a person routing by hand
        # draws, so the result reads as deliberate rather than as a compromise.
        widened = []
        for item, layer, start, end in runs:
            here = round(pcbnew.ToMM(item.GetWidth()), 3)
            best = here
            for width in LADDER:
                if width > ceiling or width <= here:
                    continue
                ring = extra_cells(width)
                if all(rb.cell_free(occ, net, layer, col, row, ring)
                       for col, row in straighten.cells_on(start, end)):
                    best = width
                    break
            widened.append((item, best))

        counts = {}
        for _item, width in widened:
            counts[width] = counts.get(width, 0) + 1
        grew = [w for w in widened if w[1] > was]
        shape = " ".join("%.2f:%d" % (w, counts[w]) for w in sorted(counts, reverse=True))
        print("%-10s %5.2f %5.2f  %-6s %s"
              % (net, was, max(counts) if counts else was,
                 "%d/%d" % (len(grew), len(items)), why))
        print("%-10s %s" % ("", shape))
        if grew:
            changes.append((net, None, [(item, width) for item, width in grew]))

    print("-" * 74)
    for net, why in sorted(HOLD.items()):
        print("%-10s %5s %5s  %-6s %s"
              % (net, "hold", "", "", why))

    # Anything routed thinner than its own net class, which is a hand-drawn
    # track that took the GUI's last-used width rather than the class's.
    print()
    for net, items in sorted(by_net.items()):
        if net == rb.GND_NET or net in HOLD:
            continue
        want = rb.net_width(net)
        thin = [i for i in items
                if pcbnew.ToMM(i.GetWidth()) < want - 0.001]
        if thin:
            print("%-10s %d of %d segments under the %.2f mm class width"
                  % (net, len(thin), len(items), want))
            changes.append((net, None, [(i, want) for i in thin]))

    if dry:
        print("\ndry run; board not saved")
        return 0

    touched = 0
    for _net, _unused, entries in changes:
        for item, width in entries:
            item.SetWidth(rb.mm(width))
            touched += 1

    pcbnew.SaveBoard(rb.BOARD_PATH, board)
    print("\n%d segments rewidened" % touched)
    print("saved", rb.BOARD_PATH)
    print("the pours need refilling now - kicad-cli pcb drc --refill-zones "
          "--save-board")
    return 0


if __name__ == "__main__":
    sys.exit(main())
