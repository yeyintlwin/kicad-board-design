"""Move a named handful of footprints, and nothing else.

    "<KiCad>/bin/python.exe" hardware/base-station/scripts/place_parts.py --dry-run
    "<KiCad>/bin/python.exe" hardware/base-station/scripts/place_parts.py

WHY THIS EXISTS AND place_board.py DOES NOT DO IT
place_board.py positions every footprint on the board from one table. That is
right for a bare board and wrong for this one: the copper is drawn, and parts
have been nudged by hand while it was drawn. Re-running the whole placement
snaps those nudges back and leaves every track that was drawn to them hanging.

So when a change adds a few parts to a routed board, they get placed here
instead. This script touches only the references listed in PLACE. Everything
else on the board - position, orientation, tracks, vias, zones - is not read and
not written.

It does not route. Copper is drawn by hand afterwards.

Positions are absolute board millimetres, the same coordinate system place_board.py
uses, so a part placed here and the same part placed there mean the same thing.
"""

import argparse
import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
BOARD_PATH = os.path.join(PROJECT, "base-station.kicad_pcb")


# ref -> (x, y, rotation degrees, why)
#
# All of these belong to the 5 V buck block, whose frame runs from (109, 111) to
# (161, 137). The two electrolytics that used to hold this ground are gone: JLCPCB
# stock no aluminium electrolytic as a basic part, so neither could be fitted.
PLACE = {
    # Input bulk. Four 0805 ceramics in a 2 x 2 square, sitting inside the
    # footprint the 6.3 mm can used to occupy, so nothing else has to move.
    "C5":  (135.5, 113.5, 0, "input bulk, was the 100 uF can"),
    "C19": (140.5, 113.5, 0, "input bulk"),
    "C20": (135.5, 117.0, 0, "input bulk"),
    "C21": (140.5, 117.0, 0, "input bulk"),

    # Output bulk. The +5 V ceramics already ran down x = 154 on a 3.5 mm pitch;
    # these two carry that column up into the space the 220 uF can has left, so
    # the rail reads as one column of four rather than a can and two strays.
    "C6":  (154.0, 123.0, 0, "output bulk, was the 220 uF can"),
    "C22": (154.0, 126.5, 0, "output bulk"),

    # Loop compensation, in the divider's own column at x = 113 and hard against
    # the board's left edge - as far from the switch node as this block goes.
    # FB is the one net here whose length the regulator can feel, so these sit
    # touching the divider rather than anywhere more convenient.
    #
    # C24 and C25 are turned round, which is the whole reason this column works.
    # R2 and R3 already present FB on their right-hand side; at 0 degrees these
    # two present it on their left, and FB then has to cross the column twice to
    # visit all five parts. Turned, every FB pad lines up at x = 113.8 and the
    # net is one straight run down the right, with +5V, GND and FB_COMP coming
    # off the left. Routing C25 to R10 the wrong way round cost 9.5 mm of track
    # for a 3.0 mm gap; this way it is 2.5 mm.
    "C23": (113.0, 114.5, 0, "2.2 nF across R2, the second zero"),
    "C24": (113.0, 125.0, 180, "150 pF FB to ground, the second pole"),
    "C25": (113.0, 127.5, 180, "220 nF, with R10 the first pole and zero"),
    "R10": (113.0, 130.0, 0, "220 ohm in series with C25"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="report and write nothing")
    args = parser.parse_args()

    board = pcbnew.LoadBoard(BOARD_PATH)
    found = dict((f.GetReference(), f) for f in board.GetFootprints())

    missing = sorted(set(PLACE) - set(found))
    if missing:
        raise SystemExit("not on the board: %s - run import_netlist.py first"
                         % ", ".join(missing))

    moved = 0
    for ref in sorted(PLACE, key=lambda r: (r[0], int(r[1:]))):
        x, y, rotation, why = PLACE[ref]
        footprint = found[ref]
        before = footprint.GetPosition()
        target = pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))
        was = (pcbnew.ToMM(before.x), pcbnew.ToMM(before.y),
               footprint.GetOrientationDegrees())
        footprint.SetPosition(target)
        footprint.SetOrientationDegrees(rotation)
        shifted = abs(was[0] - x) > 0.001 or abs(was[1] - y) > 0.001 or abs(was[2] - rotation) > 0.001
        moved += 1 if shifted else 0
        print("  %-4s %8.2f %8.2f %4.0f   %s%s"
              % (ref, x, y, rotation, why, "" if shifted else "   (already there)"))

    print("\n%d of %d footprints moved; %d others on the board untouched"
          % (moved, len(PLACE), len(found) - len(PLACE)))

    if args.dry_run:
        print("dry run: board not written")
        return 0

    board.Save(BOARD_PATH)
    print("wrote %s" % BOARD_PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
