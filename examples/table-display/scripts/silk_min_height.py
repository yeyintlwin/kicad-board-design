"""Raise every silkscreen text that is shorter than the fab can print.

    python hardware/table-display/scripts/silk_min_height.py --dry-run
    python hardware/table-display/scripts/silk_min_height.py

WHY 0.8 mm
That is JLCPCB's published silkscreen minimum - 0.8 mm character height with a
0.15 mm stroke - and it is also what this board's own Board Setup asks for.
Anything under it is not a style choice, it is text the fab may thin, blur or
drop outright, and DRC says so once per offender.

WHAT IT TOUCHES
Footprint reference designators, and footprint text on F.SilkS or B.SilkS.
Nothing on F.Fab, B.Fab or Dwgs.User: those layers are documentation, they are
never printed on the board, and their text is deliberately small so it fits
inside a courtyard. Values are left alone for the same reason - they live on
F.Fab here.

It is text editing, not pcbnew, for the reason silkscreen.py gives: removing or
rewriting board items through the swig bindings on KiCad 10.0.3 leaves the layer
holding freed memory, and this board carries routed copper and two filled pours
that are not worth risking for a font size.

Idempotent. A second run reports nothing left to raise.
"""

import argparse
import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
BOARD_PATH = os.path.join(PROJECT, "table-display.kicad_pcb")

MINIMUM = 0.8
SILK_LAYERS = ('"F.SilkS"', '"B.SilkS"')

SIZE = re.compile(r'\(size ([\d.]+) ([\d.]+)\)')


def blocks(text, opener):
    """Yield (start, end) for each top-level block beginning with `opener`."""
    for match in re.finditer(re.escape(opener), text):
        start = match.start()
        depth, i = 0, start
        while i < len(text):
            if text[i] == '"':
                i += 1
                while i < len(text) and text[i] != '"':
                    i += 2 if text[i] == "\\" else 1
            elif text[i] == "(":
                depth += 1
            elif text[i] == ")":
                depth -= 1
                if depth == 0:
                    yield start, i + 1
                    break
            i += 1


def on_silk(block):
    layer = re.search(r'\(layer ("[^"]+")\)', block)
    return layer is not None and layer.group(1) in SILK_LAYERS


def raise_block(block, label, report):
    """Return the block with any sub-minimum size lifted to MINIMUM."""
    match = SIZE.search(block)
    if not match:
        return block, 0
    height = float(match.group(2))
    if height >= MINIMUM:
        return block, 0
    report.append("  %-34s %.2f -> %.2f mm" % (label, height, MINIMUM))
    return (block[:match.start()]
            + "(size %g %g)" % (MINIMUM, MINIMUM)
            + block[match.end():]), 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="report and write nothing")
    args = parser.parse_args()

    with io.open(BOARD_PATH, encoding="utf-8") as handle:
        text = handle.read()

    report, raised = [], 0
    # Work back to front so earlier offsets stay valid as the text changes.
    spans = []
    for opener in ('(property "Reference" ', "(fp_text "):
        spans.extend((s, e, opener) for s, e in blocks(text, opener))
    spans.sort(reverse=True)

    for start, end, opener in spans:
        block = text[start:end]
        if not on_silk(block):
            continue
        name = re.search(r'"([^"]*)"', block[len(opener) - 1:])
        label = "%s %s" % ("ref" if "Reference" in opener else "text",
                           name.group(1)[:28] if name else "?")
        new, n = raise_block(block, label, report)
        if n:
            text = text[:start] + new + text[end:]
            raised += n

    if not raised:
        print("nothing on silkscreen is under %.2f mm" % MINIMUM)
        return 0

    print("raised to the %.2f mm silkscreen minimum:" % MINIMUM)
    print("\n".join(reversed(report)))
    print("\n%d texts" % raised)

    if args.dry_run:
        print("dry run: board not written")
        return 0

    with io.open(BOARD_PATH, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    print("wrote %s" % BOARD_PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
