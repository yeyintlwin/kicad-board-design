"""Rewrite the board's printed markings, without touching anything else.

    <KiCad>/bin/python.exe hardware/table-display/scripts/silkscreen.py --dry-run
    <KiCad>/bin/python.exe hardware/table-display/scripts/silkscreen.py

The markings themselves live in place_board.py, next to the placement they
describe. This applies them to a board that is already routed, which
place_board.py must not be asked to do: that script moves footprints, and on a
routed board it snaps back anything that was nudged by hand and leaves every
track drawn to those pads hanging.

WHY IT IS TEXT AND NOT pcbnew
Deleting a drawing through BOARD.Remove() on KiCad 10.0.3 leaves the swig layer
holding freed memory, and what is saved afterwards is not reliably what was
read. On a bare board that is survivable. On a board carrying 373 tracks, 71
vias and two filled pours it is not worth finding out. Reading and writing the
s-expression touches exactly the lines it means to.

It rewrites every board-level text on F.SilkS and B.SilkS. Reference designators
and part values belong to their footprints and are not board-level texts, so
they are not affected.
"""

import hashlib
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import place_board as pb                        # noqa: E402


def fmt(value):
    return ("%.4f" % value).rstrip("0").rstrip(".") or "0"


def stable_uuid(*parts):
    """A UUID that depends only on what is written, so a re-run is a no-op."""
    digest = hashlib.sha1(("table-display/silk/" + "/".join(map(str, parts)))
                          .encode("utf-8")).hexdigest()
    return "-".join([digest[0:8], digest[8:12], "4" + digest[13:16],
                     "8" + digest[17:20], digest[20:32]])


def block(x, y, text, size, layer):
    # Text on a back layer is MIRRORED, or it prints backwards to the only
    # person who will ever read it - somebody holding the board upside down.
    mirror = "\n\t\t\t(justify mirror)" if layer.startswith("B.") else ""
    return (
        '\t(gr_text "%s"\n\t\t(at %s %s 0)\n\t\t(layer "%s")\n'
        '\t\t(uuid "%s")\n\t\t(effects\n\t\t\t(font\n'
        "\t\t\t\t(size %s %s)\n\t\t\t\t(thickness %s)\n\t\t\t)%s\n\t\t)\n\t)"
        % (text, fmt(x), fmt(y), layer, stable_uuid(layer, text, x, y),
           fmt(size), fmt(size), fmt(size * 0.15), mirror)
    )


def strip_silk_text(lines):
    """Drop every board-level gr_text that sits on a silkscreen layer."""
    kept, removed, depth, buffer = [], 0, 0, None
    for line in lines:
        if buffer is None and line.startswith("\t(gr_text "):
            buffer, depth = [line], line.count("(") - line.count(")")
            continue
        if buffer is not None:
            buffer.append(line)
            depth += line.count("(") - line.count(")")
            if depth > 0:
                continue
            body = "\n".join(buffer)
            if '(layer "F.SilkS")' in body or '(layer "B.SilkS")' in body:
                removed += 1
            else:
                kept.extend(buffer)
            buffer = None
            continue
        kept.append(line)
    return kept, removed


def main():
    dry = "--dry-run" in sys.argv

    with open(pb.BOARD_PATH, encoding="utf-8", newline="") as handle:
        text = handle.read()
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.replace("\r\n", "\n").split("\n")

    lines, removed = strip_silk_text(lines)

    body = []
    for layer, entries in (("F.SilkS", pb.FRONT_MARKINGS),
                           ("B.SilkS", pb.BACK_MARKINGS)):
        for x, y, string, size in entries:
            body.extend(block(x, y, string, size, layer).split("\n"))
            print("  %-7s %5.1f %5.1f  %.1f mm  %s" % (layer, x, y, size, string))

    # (embedded_fonts ...) has to stay the last element before the closing
    # paren - KiCad rejects the whole file if anything follows it.
    fonts = [i for i, line in enumerate(lines)
             if line.strip().startswith("(embedded_fonts")]
    end = fonts[-1] if fonts else max(i for i, line in enumerate(lines)
                                      if line.strip() == ")")

    print("removed %d silkscreen strings, wrote %d"
          % (removed, len(pb.FRONT_MARKINGS) + len(pb.BACK_MARKINGS)))
    if dry:
        print("dry run; board not saved")
        return 0

    with open(pb.BOARD_PATH, "w", encoding="utf-8", newline="") as handle:
        handle.write(newline.join(lines[:end] + body + lines[end:]))
    print("saved", pb.BOARD_PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
