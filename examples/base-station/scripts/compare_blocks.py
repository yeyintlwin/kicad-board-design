"""Two blocks built from the same parts should carry the same copper.

    <KiCad>/bin/python.exe scripts/compare_blocks.py "GATEWAY" "TABLE RADIO"

WHY THIS IS A TEST AND NOT A TIDY-UP
GATEWAY and TABLE RADIO hold the same four parts at the same offsets inside the
same 26 x 31 rectangle; one is the other shifted 56 mm across the board. So the
copper in them is not merely *similar*, it should be identical to the last
micron once the offset is taken out. Anything that differs is the router
reacting to something outside the block - a neighbour's track, a board edge, the
order the two were reached - and that is worth knowing about, because it means
one of the two got a worse answer than the other for no reason in the schematic.

It also reads the other way round. When two blocks that should match DO match,
the router is behaving deterministically over a translation, which is the
cheapest correctness check available on a board: no reference to compare
against, no eyeballing, just two halves that have to agree.

Segments are compared relative to each block's own corner, so the offset never
appears. Endpoint order is normalised - a track drawn end-to-start is the same
copper - and the net names are expected to differ, so they are matched by
position rather than by name.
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

TOLERANCE = 0.001                               # mm; the grid is 0.1


def block(name):
    for entry in pb.BLOCKS:
        if entry[0] == name:
            return entry
    raise SystemExit("no block called %r" % name)


def copper_of(board, entry):
    """Every segment inside the block, as offsets from the block's corner."""
    _name, left, top, width, height, _members = entry
    right, bottom = left + width, top + height
    out = []
    for t in board.GetTracks():
        if t.GetClass() != "PCB_TRACK":
            continue
        s, e = t.GetStart(), t.GetEnd()
        x1, y1 = pcbnew.ToMM(s.x), pcbnew.ToMM(s.y)
        x2, y2 = pcbnew.ToMM(e.x), pcbnew.ToMM(e.y)
        if not (left <= x1 <= right and top <= y1 <= bottom):
            continue
        if not (left <= x2 <= right and top <= y2 <= bottom):
            continue
        a = (round(x1 - left, 4), round(y1 - top, 4))
        b = (round(x2 - left, 4), round(y2 - top, 4))
        # A track drawn end to start is the same copper as one drawn start to
        # end, so the pair is ordered before it is compared.
        if b < a:
            a, b = b, a
        out.append((a, b, t.GetLayer(), round(pcbnew.ToMM(t.GetWidth()), 4),
                    t.GetNetname()))
    return sorted(out)


def vias_of(board, entry):
    _name, left, top, width, height, _members = entry
    right, bottom = left + width, top + height
    out = []
    for t in board.GetTracks():
        if t.GetClass() != "PCB_VIA":
            continue
        p = t.GetPosition()
        x, y = pcbnew.ToMM(p.x), pcbnew.ToMM(p.y)
        if left <= x <= right and top <= y <= bottom:
            out.append((round(x - left, 4), round(y - top, 4)))
    return sorted(out)


def length(rows):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b, _l, _w, _n in rows)


def main():
    names = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(names) != 2:
        print("usage: compare_blocks.py \"<block A>\" \"<block B>\"")
        return 2

    board = pcbnew.LoadBoard(rb.BOARD_PATH)
    first, second = block(names[0]), block(names[1])

    if (first[3], first[4]) != (second[3], second[4]):
        print("%s is %g x %g and %s is %g x %g - not comparable"
              % (names[0], first[3], first[4], names[1], second[3], second[4]))
        return 2

    layout_a = sorted((m[1], m[2], m[3]) for m in first[5])
    layout_b = sorted((m[1], m[2], m[3]) for m in second[5])
    if layout_a != layout_b:
        print("the two blocks do not hold their parts at the same offsets:")
        print("  %s %s" % (names[0], layout_a))
        print("  %s %s" % (names[1], layout_b))
        return 2

    a, b = copper_of(board, first), copper_of(board, second)
    va, vb = vias_of(board, first), vias_of(board, second)

    print("%-20s %8s %8s" % ("", names[0], names[1]))
    print("%-20s %8d %8d" % ("segments", len(a), len(b)))
    print("%-20s %8.2f %8.2f" % ("copper, mm", length(a), length(b)))
    print("%-20s %8d %8d" % ("vias", len(va), len(vb)))
    print()

    # Compared on shape alone: same offsets, same layer, same width. The net
    # names differ by design - GW_5V against RADIO_5V - so they are reported
    # beside each match rather than matched on.
    shape_a = [(r[0], r[1], r[2], r[3]) for r in a]
    shape_b = [(r[0], r[1], r[2], r[3]) for r in b]

    only_a = [r for r in shape_a if r not in shape_b]
    only_b = [r for r in shape_b if r not in shape_a]

    if not only_a and not only_b and va == vb:
        print("IDENTICAL. Every segment in one block has a twin in the other at "
              "the same offset, on the same layer, at the same width.")
        return 0

    print("THEY DIFFER.")
    for label, rows in ((names[0], only_a), (names[1], only_b)):
        if not rows:
            continue
        print("  only in %s:" % label)
        for (x1, y1), (x2, y2), layer, width in rows:
            side = "top" if layer == pcbnew.F_Cu else "bottom"
            print("    %7.2f,%7.2f -> %7.2f,%7.2f  %5.2f mm  %-6s w %.2f"
                  % (x1, y1, x2, y2, math.hypot(x2 - x1, y2 - y1), side, width))
    if va != vb:
        print("  vias differ: %s against %s" % (va, vb))
    return 1


if __name__ == "__main__":
    sys.exit(main())
