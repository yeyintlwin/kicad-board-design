"""Delete copper whose end connects to nothing. A separate process on purpose.

    "<KiCad>/bin/python.exe" hardware/base-station/scripts/prune.py
    "<KiCad>/bin/python.exe" hardware/base-station/scripts/prune.py --dry-run

route_board.py already runs this at the end of a full routing run. This exposes
the same pass on its own, for the case a full run is exactly what must not
happen: a few parts changed on a board whose copper is otherwise finished and
hand-tuned, targeted routing filled the gaps, and what is left over is the stub
of whatever the old part used to connect to.

The policy is route_board.prune_dangling's, unchanged - KiCad's own connectivity
engine decides what is dangling, GND and any poured net are skipped, and the
unconnected count is compared before and after so a pass that ate real copper
says so instead of passing quietly.

board.Remove() poisons the pcbnew bindings for anything reading the board
afterwards in the same interpreter, which is why this is its own command and not
a flag on something else.
"""

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import pcbnew                                   # noqa: E402
import route_board as rb                        # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true",
                        help="report what is dangling and write nothing")
    args = parser.parse_args()

    board = pcbnew.LoadBoard(rb.BOARD_PATH)

    # The two paths never share a board object, and that is the whole trick.
    # Walking board.GetTracks() to build a report leaves live PCB_TRACK
    # references behind; prune_dangling then removes tracks under them and the
    # next GetTracks() raises "SwigPyObject is not iterable", losing the run.
    # So --dry-run reports and stops, and a real run prunes without looking
    # first. Want both? Run the command twice.
    if args.dry_run:
        connectivity = board.GetConnectivity()
        connectivity.RecalculateRatsnest()
        poured = {rb.GND_NET}
        poured |= {board.GetArea(i).GetNetname() for i in range(board.GetAreaCount())}
        poured.discard("")

        rows = []
        for item in board.GetTracks():
            if item.GetNetname() in poured:
                continue
            if not connectivity.TestTrackEndpointDangling(item, False):
                continue
            start, end = item.GetStart(), item.GetEnd()
            rows.append("  %-9s %-5s (%7.2f,%7.2f) -> (%7.2f,%7.2f)  %.2f mm"
                        % (item.GetNetname(), board.GetLayerName(item.GetLayer()),
                           pcbnew.ToMM(start.x), pcbnew.ToMM(start.y),
                           pcbnew.ToMM(end.x), pcbnew.ToMM(end.y),
                           pcbnew.ToMM(int(item.GetLength()))))
        if not rows:
            print("nothing dangling outside %s" % ", ".join(sorted(poured)))
        else:
            print("dangling, and a real run would delete:")
            print("\n".join(rows))
        print("\ndry run: board not written")
        return 0

    removed = rb.prune_dangling(board)
    board.Save(rb.BOARD_PATH)
    print("removed %s; wrote %s" % (removed, rb.BOARD_PATH))
    return 0


if __name__ == "__main__":
    sys.exit(main())
