"""Move silkscreen reference designators off whatever they are sitting on.

    python hardware/lib/place_refs.py <board.kicad_pcb> --dry-run
    python hardware/lib/place_refs.py <board.kicad_pcb>

WHAT IT IS FOR
A designator lands wherever its footprint library put it, which on a crowded
board means on top of a neighbour's outline, on top of another designator, on a
pad, or off the board edge. DRC reports each one and there is nothing to think
about in fixing them - the text just has to go somewhere else nearby.

WHAT IT DOES
For every reference on F.SilkS or B.SilkS it builds the text's box, tests it
against everything else printed on that layer plus every pad's copper and the
board edge, and if it hits something it walks outward from the footprint origin
- above, below, then the sides, then the corners, at growing distance - and
takes the first clear spot. A reference that is already clear is not touched, so
positions chosen by hand survive.

WHAT IT DOES NOT DO
Rotate text, resize it, hide it, or move anything that is not a reference. It
also cannot help a footprint whose own printed outline crosses the board edge:
that is the footprint's drawing, not its designator, and it needs the footprint
changed or the overhang accepted.

Text editing rather than pcbnew, for silkscreen.py's reason: rewriting board
items through the swig bindings on KiCad 10.0.3 leaves the layer holding freed
memory, and these boards carry routed copper and filled pours.

The geometry is deliberately boxes rather than exact glyph and arc outlines. A
box is bigger than the thing inside it, so a clear box is genuinely clear; the
cost is that it occasionally moves a reference that would have just fitted.
"""

import argparse
import io
import math
import os
import re
import sys

SILK = ('"F.SilkS"', '"B.SilkS"')
CLEARANCE = 0.15          # mm of air demanded around the text box
EDGE_MARGIN = 0.30        # mm the text must stay inside the board outline
# A stroke glyph advances about 0.72 of its height, plus the pen width.
CHAR_ADVANCE = 0.78


def block_end(text, start):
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
                return i + 1
        i += 1
    return len(text)


def spans(text, opener, within=None):
    lo, hi = within if within else (0, len(text))
    for m in re.finditer(re.escape(opener), text):
        if lo <= m.start() < hi:
            yield m.start(), block_end(text, m.start())


def rotate(dx, dy, degrees):
    """Footprint-local offset to board offset. KiCad rotates clockwise on screen."""
    r = math.radians(degrees)
    return dx * math.cos(r) + dy * math.sin(r), -dx * math.sin(r) + dy * math.cos(r)


def grow(box, margin):
    return (box[0] - margin, box[1] - margin, box[2] + margin, box[3] + margin)


def hits(a, b):
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def text_box(cx, cy, label, height, thickness, degrees):
    width = max(len(label), 1) * CHAR_ADVANCE * height + thickness
    tall = height + thickness
    if round(degrees) % 180 == 90:
        width, tall = tall, width
    return (cx - width / 2.0, cy - tall / 2.0, cx + width / 2.0, cy + tall / 2.0)


class Board(object):
    def __init__(self, path):
        with io.open(path, encoding="utf-8") as handle:
            self.text = handle.read()
        self.path = path
        self.edge = self._edge()
        self.footprints = list(self._footprints())

    def _edge(self):
        xs, ys = [], []
        for opener in ("(gr_line", "(gr_rect", "(gr_arc", "(gr_poly"):
            for s, e in spans(self.text, opener):
                body = self.text[s:e]
                if '"Edge.Cuts"' not in body:
                    continue
                for m in re.finditer(r'\((?:start|end|mid|center|xy) ([-\d.]+) ([-\d.]+)\)', body):
                    xs.append(float(m.group(1)))
                    ys.append(float(m.group(2)))
        return (min(xs), min(ys), max(xs), max(ys)) if xs else None

    def _footprints(self):
        starts = [s for s, _ in spans(self.text, "\n\t(footprint ")]
        starts += [len(self.text)]
        for i in range(len(starts) - 1):
            lo, hi = starts[i], starts[i + 1]
            body = self.text[lo:hi]
            at = re.search(r'\n\t\t\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)', body)
            ref = re.search(r'\(property "Reference" "([^"]*)"', body)
            if not at or not ref:
                continue
            yield {
                "lo": lo, "hi": hi,
                "ref": ref.group(1),
                "x": float(at.group(1)), "y": float(at.group(2)),
                "rot": float(at.group(3) or 0),
            }

    def _local_shapes(self, fp):
        """Silk boxes and pad boxes for one footprint, in board coordinates."""
        body = self.text[fp["lo"]:fp["hi"]]
        silk, pads = [], []
        for opener in ("(fp_line", "(fp_rect", "(fp_poly", "(fp_circle", "(fp_arc"):
            for s, e in spans(body, opener):
                shape = body[s:e]
                layer = re.search(r'\(layer ("[^"]+")\)', shape)
                if not layer or layer.group(1) not in SILK:
                    continue
                width = re.search(r'\(width ([\d.]+)\)', shape)
                pen = float(width.group(1)) / 2.0 if width else 0.06
                xs, ys = [], []
                for m in re.finditer(r'\((?:start|end|mid|center|xy) ([-\d.]+) ([-\d.]+)\)', shape):
                    dx, dy = rotate(float(m.group(1)), float(m.group(2)), fp["rot"])
                    xs.append(fp["x"] + dx)
                    ys.append(fp["y"] + dy)
                if xs:
                    silk.append((layer.group(1),
                                 grow((min(xs), min(ys), max(xs), max(ys)), pen)))
        for s, e in spans(body, "(pad "):
            pad = body[s:e]
            at = re.search(r'\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)', pad)
            size = re.search(r'\(size ([\d.]+) ([\d.]+)\)', pad)
            if not at or not size:
                continue
            dx, dy = rotate(float(at.group(1)), float(at.group(2)), fp["rot"])
            w, h = float(size.group(1)), float(size.group(2))
            total = (fp["rot"] + float(at.group(3) or 0)) % 180
            if round(total) == 90:
                w, h = h, w
            cx, cy = fp["x"] + dx, fp["y"] + dy
            pads.append((cx - w / 2.0, cy - h / 2.0, cx + w / 2.0, cy + h / 2.0))
        return silk, pads

    def reference(self, fp):
        """The reference property's span, position, size, layer and label."""
        body = self.text[fp["lo"]:fp["hi"]]
        found = list(spans(body, '(property "Reference" '))
        if not found:
            return None
        s, e = found[0]
        block = body[s:e]
        layer = re.search(r'\(layer ("[^"]+")\)', block)
        if not layer or layer.group(1) not in SILK:
            return None
        if "(hide yes)" in block:
            return None
        at = re.search(r'\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)', block)
        size = re.search(r'\(size ([\d.]+) ([\d.]+)\)', block)
        thick = re.search(r'\(thickness ([\d.]+)\)', block)
        if not at or not size:
            return None
        dx, dy = float(at.group(1)), float(at.group(2))
        bx, by = rotate(dx, dy, fp["rot"])
        return {
            "start": fp["lo"] + s, "end": fp["lo"] + e,
            "at_span": (fp["lo"] + s + at.start(), fp["lo"] + s + at.end()),
            "local": (dx, dy), "trot": at.group(3) or "0",
            "x": fp["x"] + bx, "y": fp["y"] + by,
            "height": float(size.group(2)),
            "thickness": float(thick.group(1)) if thick else 0.15,
            "layer": layer.group(1), "label": fp["ref"],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--only", default="",
                        help="comma-separated references to consider; everything "
                             "else is left exactly where it is. Give it the list "
                             "DRC actually complained about - this test uses boxes "
                             "and is stricter than KiCad's, so left to itself it "
                             "will also 'fix' designators that were placed by hand "
                             "and were fine.")
    args = parser.parse_args()
    only = {r.strip() for r in args.only.split(",") if r.strip()}

    board = Board(args.board)

    silk_shapes, pad_boxes, refs = [], [], []
    for fp in board.footprints:
        silk, pads = board._local_shapes(fp)
        silk_shapes.extend(silk)
        pad_boxes.extend(pads)
        ref = board.reference(fp)
        if ref:
            refs.append(ref)

    # Board-level silkscreen text, as a box around its anchor.
    for opener in ("(gr_text ",):
        for s, e in spans(board.text, opener):
            blk = board.text[s:e]
            layer = re.search(r'\(layer ("[^"]+")\)', blk)
            at = re.search(r'\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)', blk)
            size = re.search(r'\(size ([\d.]+) ([\d.]+)\)', blk)
            label = re.match(r'\(gr_text "([^"]*)"', blk)
            if not (layer and at and size and label) or layer.group(1) not in SILK:
                continue
            silk_shapes.append((layer.group(1),
                                text_box(float(at.group(1)), float(at.group(2)),
                                         label.group(1), float(size.group(2)),
                                         0.15, float(at.group(3) or 0))))

    def occupied(ref, box, skip):
        grown = grow(box, CLEARANCE)
        for layer, shape in silk_shapes:
            if layer == ref["layer"] and hits(grown, shape):
                return True
        for pad in pad_boxes:
            if hits(grown, pad):
                return True
        for other in refs:
            if other is skip or other["layer"] != ref["layer"]:
                continue
            if hits(grown, text_box(other["x"], other["y"], other["label"],
                                    other["height"], other["thickness"],
                                    float(other["trot"]))):
                return True
        if board.edge:
            x0, y0, x1, y1 = board.edge
            if not (box[0] >= x0 + EDGE_MARGIN and box[1] >= y0 + EDGE_MARGIN
                    and box[2] <= x1 - EDGE_MARGIN and box[3] <= y1 - EDGE_MARGIN):
                return True
        return False

    # Above and below first - a designator reads best over or under its part -
    # then the sides, then the corners, each at growing distance.
    # Unit vectors, so a radius means the same distance in every direction. With
    # the diagonals left as (1, 1) a "3 mm" step is 4.24 mm, which is how a
    # designator ends up beside the wrong part.
    d = math.sqrt(0.5)
    directions = [(0, -1), (0, 1), (-1, 0), (1, 0),
                  (-d, -d), (d, -d), (-d, d), (d, d)]
    # Stops at 3 mm. Past that the designator stops belonging to its part, and a
    # label pointing at the wrong component is worse than one that touches an
    # outline. Anything that needs more is reported stuck and left alone.
    radii = [1.0, 1.3, 1.6, 2.0, 2.4, 2.8, 3.0]

    moves, stuck = [], []
    for fp, ref in zip([f for f in board.footprints if board.reference(f)], refs):
        if only and ref["label"] not in only:
            continue
        box = text_box(ref["x"], ref["y"], ref["label"], ref["height"],
                       ref["thickness"], float(ref["trot"]))
        if not occupied(ref, box, ref):
            continue
        # Upright first, everywhere, before trying it on its side. A turned
        # designator is harder to read, so it is a last resort rather than a
        # tie-break - but in a channel between two parts it is the only thing
        # that fits, and a turned label beside the right part still beats an
        # upright one lying across a neighbour's outline.
        placed = None
        for angle in (float(ref["trot"]), 90.0):
            for r in radii:
                for dx, dy in directions:
                    nx = fp["x"] + dx * r
                    ny = fp["y"] + dy * r
                    trial = text_box(nx, ny, ref["label"], ref["height"],
                                     ref["thickness"], angle)
                    if not occupied(ref, trial, ref):
                        placed = (nx, ny, angle)
                        break
                if placed:
                    break
            if placed:
                break
        if placed:
            ref["trot"] = "%g" % placed[2]
            placed = (placed[0], placed[1])
        if not placed:
            stuck.append(ref["label"])
            continue
        moves.append((ref, fp, placed))
        ref["x"], ref["y"] = placed        # later refs must avoid the new spot

    if not moves and not stuck:
        print("every reference on silkscreen is already clear")
        return 0

    print("%s" % os.path.basename(board.path))
    for ref, fp, (nx, ny) in moves:
        print("  %-5s -> (%.2f, %.2f)   was (%.2f, %.2f)"
              % (ref["label"], nx, ny,
                 fp["x"] + rotate(*ref["local"], degrees=fp["rot"])[0],
                 fp["y"] + rotate(*ref["local"], degrees=fp["rot"])[1]))
    if stuck:
        print("  no clear spot found for: %s" % ", ".join(stuck))
    print("  %d moved, %d stuck" % (len(moves), len(stuck)))

    if args.dry_run:
        print("dry run: board not written")
        return 0

    text = board.text
    for ref, fp, (nx, ny) in sorted(moves, key=lambda m: -m[0]["at_span"][0]):
        # Store back in footprint-local coordinates, undoing the rotation.
        ldx, ldy = rotate(nx - fp["x"], ny - fp["y"], -fp["rot"])
        lo, hi = ref["at_span"]
        text = text[:lo] + "(at %g %g %s)" % (round(ldx, 4), round(ldy, 4), ref["trot"]) + text[hi:]

    with io.open(board.path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    print("  wrote %s" % board.path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
