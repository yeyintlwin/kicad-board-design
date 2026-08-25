"""Print a layer as a picture, so a route can be chosen by looking at it.

    <KiCad>/bin/python.exe scripts/map_layer.py B.Cu
    <KiCad>/bin/python.exe scripts/map_layer.py F.Cu --step 2

WHY A PICTURE AND NOT A SEARCH
A\* is the right tool for a crowded block: there are few ways through, the
detours are real, and finding the cheapest one is worth the arithmetic. It is
the wrong tool for an empty layer. With nothing to route around, thousands of
part-paths cost exactly the same, A\* has no reason to prefer any of them, and it
stops being a search and becomes a flood - six SPI signals asked to cross an
empty B.Cu spent twenty million cells and five gigabytes and drew nothing.

Anyone looking at the layer can see in a second that it is empty and where the
two ends are. This prints what they would see: one character per `step`
millimetres, board coordinates down the side and along the top, so a corridor
can be picked off the picture and written down as waypoints.

    .   free
    o   a pad on this layer
    #   copper on this layer
    :   copper on the other layer - it does not block this one, but a via
        cannot land there and it is worth seeing
    +   a mounting hole or fiducial

That is the whole method: look, choose the lane, write the waypoints, and let
draw_bus.py lay them. It is what anyone routing a bundle by hand does, and it
takes a second rather than a quarter of an hour.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import pcbnew                                   # noqa: E402
import place_board as pb                        # noqa: E402
import route_board as rb                        # noqa: E402

LAYERS = {"F.Cu": pcbnew.F_Cu, "B.Cu": pcbnew.B_Cu}


def cells_between(x1, y1, x2, y2, step):
    """Every character cell a segment passes through."""
    out = set()
    length = max(abs(x2 - x1), abs(y2 - y1))
    count = max(1, int(length / (step / 4.0)))
    for i in range(count + 1):
        t = i / float(count)
        out.add((int((x1 + (x2 - x1) * t) / step),
                 int((y1 + (y2 - y1) * t) / step)))
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    name = args[0] if args else "B.Cu"
    step = 1.0
    for i, arg in enumerate(sys.argv[1:]):
        if arg == "--step":
            step = float(sys.argv[i + 2])
        elif arg.startswith("--step="):
            step = float(arg[len("--step="):])
    if name not in LAYERS:
        print("layer must be F.Cu or B.Cu")
        return 2
    layer = LAYERS[name]
    other = pcbnew.B_Cu if layer == pcbnew.F_Cu else pcbnew.F_Cu

    board = pcbnew.LoadBoard(rb.BOARD_PATH)
    grid = {}

    def mark(x, y, ch, over=""):
        key = (int(x / step), int(y / step))
        # THE ORDER OF THESE TWO TESTS IS THE WHOLE THING, do not "tidy" it.
        # `over` is a string of the characters this mark may overwrite, and
        # grid.get returns None for a cell nothing has claimed yet - so on an
        # empty cell the right-hand test reads `None in ".:"`, which is a
        # TypeError, not False. Asking `key not in grid` first short-circuits
        # before None can reach the `in`. Written the other way round this
        # crashed on the first via that landed on open board.
        if key not in grid or grid.get(key) in over:
            grid[key] = ch

    for t in board.GetTracks():
        if t.GetClass() == "PCB_VIA":
            p = t.GetPosition()
            mark(pcbnew.ToMM(p.x), pcbnew.ToMM(p.y), "#", ".:")
            continue
        s, e = t.GetStart(), t.GetEnd()
        cells = cells_between(pcbnew.ToMM(s.x), pcbnew.ToMM(s.y),
                              pcbnew.ToMM(e.x), pcbnew.ToMM(e.y), step)
        ch = "#" if t.GetLayer() == layer else ":"
        for key in cells:
            if ch == "#" or grid.get(key) not in ("#", "o"):
                grid[key] = ch

    for pad in rb.collect_pads(board):
        on_this = pad["front"] if layer == pcbnew.F_Cu else pad["back"]
        if not on_this:
            continue
        x = pad["left"]
        while x <= pad["right"]:
            y = pad["top"]
            while y <= pad["bottom"]:
                grid[(int(x / step), int(y / step))] = "o"
                y += step / 2.0
            x += step / 2.0

    left, top = int(pb.LEFT / step), int(pb.TOP / step)
    right, bottom = int(pb.RIGHT / step), int(pb.BOTTOM / step)

    print("%s at %g mm per character. o pad, # copper here, : copper on %s"
          % (name, step, "B.Cu" if layer == pcbnew.F_Cu else "F.Cu"))
    print()
    header = "     "
    for col in range(left, right + 1):
        header += str(int(col * step) % 10) if (col * step) % 10 < step else " "
    print(header)
    for row in range(top, bottom + 1):
        y = row * step
        label = "%4d " % y if y % 10 < step else "     "
        line = label
        for col in range(left, right + 1):
            line += grid.get((col, row), ".")
        print(line)
    print()
    print("board x %g..%g, y %g..%g" % (pb.LEFT, pb.RIGHT, pb.TOP, pb.BOTTOM))
    return 0


if __name__ == "__main__":
    sys.exit(main())
