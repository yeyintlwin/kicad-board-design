"""Report what table-display.kicad_pcb actually contains.

Read-only. Run it in a fresh process after import_netlist.py (or after any placement
work) to confirm the board still carries every component and that each net resolved to
the net class the project file assigns it.

  "C:/Program Files/KiCad/10.0/bin/python.exe" hardware/table-display/scripts/check_board.py

Exits non-zero if the expected footprint count is given and does not match.

  --expect 49   fail unless the board holds exactly this many footprints
"""

import argparse
import os
import sys

import pcbnew

BOARD_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "table-display.kicad_pcb")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expect", type=int, help="required footprint count")
    args = parser.parse_args()

    board = pcbnew.LoadBoard(BOARD_PATH)

    rows = []
    for footprint in board.GetFootprints():
        rows.append((footprint.GetReference(),
                     footprint.GetFPIDAsString(),
                     pcbnew.ToMM(footprint.GetPosition().x),
                     pcbnew.ToMM(footprint.GetPosition().y),
                     footprint.IsDNP()))
    rows.sort()

    print("%d footprints" % len(rows))
    for ref, fpid, x, y, dnp in rows:
        print("  %-5s %-56s %8.3f %8.3f%s"
              % (ref, fpid, x, y, "  DNP" if dnp else ""))
    print("references: %s" % " ".join(r[0] for r in rows))

    names = sorted(str(n) for n in board.GetNetsByName().keys() if str(n))
    by_class = {}
    print()
    print("%d nets" % len(names))
    for name in names:
        klass = board.FindNet(name).GetNetClassName()
        by_class.setdefault(klass, []).append(name)
        print("  %-34s %s" % (name, klass))
    print()
    for klass in sorted(by_class):
        print("%-8s %2d  %s" % (klass, len(by_class[klass]), " ".join(by_class[klass])))

    if args.expect is not None and len(rows) != args.expect:
        print("FAIL: expected %d footprints, found %d" % (args.expect, len(rows)))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
