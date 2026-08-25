"""Give the board's footprints the 3D bodies their libraries carry.

    <KiCad>/bin/python.exe scripts/models3d.py --dry-run
    <KiCad>/bin/python.exe scripts/models3d.py

A footprint on the board is a COPY of the library footprint, taken at the moment
it was imported. Adding a 3D model to the library afterwards does nothing to a
board that already exists - and re-importing the netlist to pick it up would
rewrite every footprint on a board that is finished and routed, which is not a
trade anybody should make for a picture.

So this copies one thing across and nothing else: the (model ...) list. Positions,
rotations, sides, pads, nets and every piece of copper are untouched.

It reports what it cannot help with too. Mounting holes, fiducials and test points
have no model in any KiCad library because there is nothing to draw - they are a
hole and two pads - and that is not a defect to chase.

THE KICAD 10 TRAP THIS AVOIDS
Every library read has to finish BEFORE the board is opened. Once a board is
loaded, pcbnew.FootprintLoad() returns a bare SwigPyObject with no methods on it,
and the failure looks like the library is missing rather than like an ordering
mistake. So the library pass comes first, into a plain dictionary.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import pcbnew                                   # noqa: E402
import route_board as rb                        # noqa: E402

PROJECT = os.path.dirname(HERE)
PRETTY = os.path.join(PROJECT, "base-station.pretty")
NICKNAME = "BaseStation"


def library_models(names):
    """Every project footprint's model list, read before any board is open."""
    out = {}
    for name in sorted(names):
        footprint = pcbnew.FootprintLoad(PRETTY, name)
        if footprint is None:
            print("  %s: not in %s" % (name, PRETTY))
            continue
        out[name] = [(m.m_Filename,
                      (m.m_Offset.x, m.m_Offset.y, m.m_Offset.z),
                      (m.m_Scale.x, m.m_Scale.y, m.m_Scale.z),
                      (m.m_Rotation.x, m.m_Rotation.y, m.m_Rotation.z))
                     for m in footprint.Models()]
    return out


def main():
    dry = "--dry-run" in sys.argv

    # Which project footprints are on the board. Read as text, because the board
    # must not be open while the library is.
    with open(rb.BOARD_PATH, encoding="utf-8") as handle:
        text = handle.read()
    wanted = set()
    for line in text.splitlines():
        marker = '(footprint "%s:' % NICKNAME
        if marker in line:
            wanted.add(line.split(marker, 1)[1].split('"', 1)[0])

    print("project footprints on the board: %s" % ", ".join(sorted(wanted)))
    models = library_models(wanted)
    for name, entries in sorted(models.items()):
        print("  %-18s %d model%s in the library"
              % (name, len(entries), "" if len(entries) == 1 else "s"))

    board = pcbnew.LoadBoard(rb.BOARD_PATH)

    added, already, none_available = 0, 0, []
    for footprint in sorted(board.GetFootprints(), key=lambda f: f.GetReference()):
        fpid = footprint.GetFPIDAsString()
        nickname, _, name = fpid.partition(":")
        entries = models.get(name) if nickname == NICKNAME else None

        if entries is None:
            if not list(footprint.Models()):
                none_available.append((footprint.GetReference(), fpid))
            continue

        if list(footprint.Models()):
            already += 1
            continue

        for filename, offset, scale, rotation in entries:
            m = pcbnew.FP_3DMODEL()
            m.m_Filename = filename
            m.m_Offset = pcbnew.VECTOR3D(*offset)
            m.m_Scale = pcbnew.VECTOR3D(*scale)
            m.m_Rotation = pcbnew.VECTOR3D(*rotation)
            m.m_Show = True
            footprint.Models().push_back(m)
        print("  %-5s %-30s +%d" % (footprint.GetReference(), name, len(entries)))
        added += 1

    print()
    print("%d footprints given a body, %d already had one" % (added, already))
    if none_available:
        print("no model exists for these, and none is wanted - they are holes "
              "and bare pads:")
        for ref, fpid in none_available:
            print("  %-5s %s" % (ref, fpid))

    if dry:
        print("\ndry run; board not saved")
        return 0

    pcbnew.SaveBoard(rb.BOARD_PATH, board)
    print("\nsaved", rb.BOARD_PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
