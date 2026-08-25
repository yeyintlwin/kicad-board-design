"""Take named nets off the board. A separate process on purpose.

    <KiCad>/bin/python.exe scripts/rip.py V_IN V_PROT
    <KiCad>/bin/python.exe scripts/rip.py --box 143,80,175,109 +3V3

board.Remove() poisons the pcbnew bindings for anything that reads the board
afterwards in the same interpreter, so removal lives in its own process and
routing lives in another.

--box CONFINES THE REMOVAL TO ONE BLOCK, and re-routing a block needs it. A
power net does not belong to a block: +3V3 has pads in ETHERNET and pads in
3V3 LDO, so ripping it by name to redraw one of them would silently delete the
other's finished copper. Only track that lies wholly inside the given rectangle
is removed, which is exactly the copper the block owns.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import pcbnew                                   # noqa: E402
import route_board as rb                        # noqa: E402


def inside(box, item):
    """Both ends of the track, and a via's centre, within the rectangle."""
    if box is None:
        return True
    left, top, right, bottom = box
    points = [item.GetPosition()]
    if item.GetClass() == "PCB_TRACK":
        points = [item.GetStart(), item.GetEnd()]
    for point in points:
        x, y = pcbnew.ToMM(point.x), pcbnew.ToMM(point.y)
        if not (left <= x <= right and top <= y <= bottom):
            return False
    return True


def main():
    box = None
    args = []
    skip = False
    for i, arg in enumerate(sys.argv[1:]):
        if skip:
            skip = False
            continue
        if arg == "--box":
            box = tuple(float(v) for v in sys.argv[i + 2].split(","))
            skip = True
        elif arg.startswith("--box="):
            box = tuple(float(v) for v in arg[len("--box="):].split(","))
        else:
            args.append(arg)

    wanted = set(args)
    if not wanted:
        print("usage: rip.py [--box l,t,r,b] <net> [<net> ...]")
        return 2
    board = pcbnew.LoadBoard(rb.BOARD_PATH)
    doomed = [item for item in board.GetTracks()
              if item.GetNetname() in wanted and inside(box, item)]
    length = sum(pcbnew.ToMM(item.GetLength()) for item in doomed
                 if item.GetClass() == "PCB_TRACK")
    for item in doomed:
        board.Remove(item)
    if doomed:
        pcbnew.SaveBoard(rb.BOARD_PATH, board)
    print("ripped %d items, %.2f mm, from %d nets%s"
          % (len(doomed), length, len(wanted),
             "" if box is None else " inside %g,%g to %g,%g" % box))
    return 0


if __name__ == "__main__":
    sys.exit(main())
