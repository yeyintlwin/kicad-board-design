"""Blocks: declare a board as functional groups, then place and check them.

    import sys, os
    sys.path.insert(0, os.path.join(<repo root>, "lib"))
    import layout

    problems = layout.check_layout(BLOCKS, (LEFT, TOP, RIGHT, BOTTOM))
    placed, missing, unplaced, groups = layout.place_footprints(board, BLOCKS)
    clashes = layout.check_courtyards(board, BLOCKS)

WHAT A BLOCK IS
    (name, x, y, width, height, [(ref, dx, dy, rotation[, side])])

A part is declared inside a functional block and positioned from that block's
top-left corner, so the grouping is structural rather than a comment: moving a
block moves everything in it, and the board and the schematic show the same
picture twice. `side` is "F.Cu" when absent.

WHY IT IS HERE AND NOT IN A BOARD'S SCRIPT
The base station worked this out first - blocks, the overlap check that runs
before pcbnew is opened, the courtyard check that runs before the save. Every
line of it is about blocks in general and none of it is about that board, so the
second board would have been a copy, and a copy is a place for the two to drift.
Both boards import this instead.

WHAT IT REFUSES TO DO
It does not decide clearances. Whether two pieces of copper are legally apart is
the board's DRC to answer; these checks are about the arrangement - a block on
top of its neighbour, a part hanging out of the frame that claims it, two
courtyards in the same place. Those are the mistakes that are cheap to make and
expensive to find later, because they arrive as a dozen unrelated-looking DRC
lines an hour downstream.
"""

import pcbnew


def side_of(parts):
    """Which face of the board a block's parts are fitted on."""
    sides = {entry[4] if len(entry) > 4 else "F.Cu" for entry in parts}
    return sides.pop() if len(sides) == 1 else "both"


def block_of(blocks):
    """Reference -> block name, from the declaration rather than the board."""
    out = {}
    for _name, _x, _y, _w, _h, parts in blocks:
        for entry in parts:
            out[entry[0]] = _name
    return out


def check_layout(blocks, frame, margin=0.0, keepouts=()):
    """Blocks may not overlap each other, a keep-out, or the side margin.

    A DRC round trip takes a minute and reports the symptom; this takes
    milliseconds and reports the cause. The first base-station layout had four
    block overlaps and every one of them surfaced as a handful of confusing
    courtyard violations between parts that had nothing to do with each other.

    frame is (left, top, right, bottom). margin is a strip inside the left and
    right edges that no block may enter - mounting hardware lives there.
    keepouts are extra (name, x1, y1, x2, y2) rectangles that go through the
    board and so clash with blocks on either face.

    Two blocks on opposite faces do not overlap however much their rectangles
    do: there is a board's thickness between them.
    """
    left, top, right, bottom = frame
    problems = []

    rects = [(name, x, y, x + w, y + h, side_of(parts))
             for name, x, y, w, h, parts in blocks]
    rects += [(name, x1, y1, x2, y2, "both")
              for name, x1, y1, x2, y2 in keepouts]

    if margin:
        for name, x, y, w, _h, _parts in blocks:
            if x < left + margin or x + w > right - margin:
                problems.append(
                    "%s spans x %.1f to %.1f, outside the %.1f mm side margin "
                    "(%.1f to %.1f)"
                    % (name, x, x + w, margin, left + margin, right - margin))

    for i, (na, ax1, ay1, ax2, ay2, sa) in enumerate(rects):
        if ax1 < left or ay1 < top or ax2 > right or ay2 > bottom:
            problems.append("%s runs off the board" % na)
        for nb, bx1, by1, bx2, by2, sb in rects[i + 1:]:
            if sa != sb and "both" not in (sa, sb):
                continue
            if ax1 < bx2 and bx1 < ax2 and ay1 < by2 and by1 < ay2:
                problems.append("%s overlaps %s" % (na, nb))
    return problems


def check_courtyards(board, blocks):
    """Every pair of parts whose courtyards overlap, named with its block.

    check_layout() only knows the block rectangles, so it catches a block
    landing on its neighbour but never two parts colliding inside one block.
    This runs on the real courtyard polygons after placement and before the
    save, so a bad offset is named here - "L1 <-> U1 in 5V BUCK, overlap
    1.4 x 2.0 mm" - instead of arriving later as an anonymous DRC line.

    Two parts on opposite faces do not collide, for the same reason as above,
    and the courtyard read is the one belonging to the side the part is on.
    """
    of_block = block_of(blocks)

    boxes = []
    for footprint in board.GetFootprints():
        side = footprint.GetLayer()
        box = footprint.GetCourtyard(side).BBox()
        # A mechanical reference that spans the whole board has its courtyard
        # emptied on purpose. It is a drawing, not a part.
        if box.GetWidth() <= 0:
            continue
        boxes.append((footprint.GetReference(), box, side))

    clashes = []
    for i in range(len(boxes)):
        ref_a, box_a, side_a = boxes[i]
        for ref_b, box_b, side_b in boxes[i + 1:]:
            if side_a != side_b:
                continue
            if not box_a.Intersects(box_b):
                continue
            over_x = (min(box_a.GetRight(), box_b.GetRight())
                      - max(box_a.GetLeft(), box_b.GetLeft()))
            over_y = (min(box_a.GetBottom(), box_b.GetBottom())
                      - max(box_a.GetTop(), box_b.GetTop()))
            where = of_block.get(ref_a, "-")
            if of_block.get(ref_b) != where:
                where = "%s / %s" % (where, of_block.get(ref_b, "-"))
            clashes.append("%s <-> %s in %s, overlap %.2f x %.2f mm"
                           % (ref_a, ref_b, where,
                              pcbnew.ToMM(over_x), pcbnew.ToMM(over_y)))
    return clashes


def check_blocks_hold_their_parts(board, blocks):
    """A part may not stick out of the block that declares it.

    The frame is a promise about where a function lives, so a capacitor whose
    courtyard hangs over the line makes the drawing a lie. More usefully, it
    means the block was sized by guess rather than by measurement.
    """
    problems = []
    for name, bx, by, bw, bh, parts in blocks:
        for entry in parts:
            footprint = board.FindFootprintByReference(entry[0])
            if footprint is None:
                continue
            box = footprint.GetCourtyard(footprint.GetLayer()).BBox()
            if box.GetWidth() <= 0:
                continue
            left = pcbnew.ToMM(box.GetLeft())
            right = pcbnew.ToMM(box.GetRight())
            top = pcbnew.ToMM(box.GetTop())
            bottom = pcbnew.ToMM(box.GetBottom())
            out = max(bx - left, right - (bx + bw), by - top, bottom - (by + bh))
            if out > 0.001:
                problems.append(
                    "%s sticks %.2f mm out of %s "
                    "(part x %.2f..%.2f y %.2f..%.2f, "
                    "block x %.2f..%.2f y %.2f..%.2f)"
                    % (entry[0], out, name, left, right, top, bottom,
                       bx, bx + bw, by, by + bh))
    return problems


def place_footprints(board, blocks, ignore=("H", "FID", "MECH")):
    """Position every declared part, and report what was left over.

    Returns (placed, missing, unplaced, groups). `missing` is declared but not
    on the board - usually a netlist that has not been re-imported. `unplaced`
    is on the board but in no block, which is the failure that hides: the part
    stays wherever it happened to be and nothing says so.
    """
    by_ref = {fp.GetReference(): fp for fp in board.GetFootprints()}
    placed, missing, groups = 0, [], []

    for name, bx, by, _bw, _bh, parts in blocks:
        members = []
        for entry in parts:
            ref, dx, dy, rotation = entry[:4]
            side = entry[4] if len(entry) > 4 else "F.Cu"
            footprint = by_ref.get(ref)
            if footprint is None:
                missing.append(ref)
                continue
            # Flip BEFORE positioning: Flip() mirrors about the point it is
            # given, so a footprint flipped after being placed lands somewhere
            # else entirely.
            on_back = footprint.GetLayer() == pcbnew.B_Cu
            if (side == "B.Cu") != on_back:
                footprint.Flip(footprint.GetPosition(), False)
            footprint.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(bx + dx),
                                                  pcbnew.FromMM(by + dy)))
            footprint.SetOrientationDegrees(rotation)
            members.append(footprint)
            placed += 1
        if members:
            groups.append((name, members))

    known = set(block_of(blocks))
    unplaced = [ref for ref in sorted(set(by_ref) - known)
                if not ref.startswith(tuple(ignore))]
    return placed, missing, unplaced, groups


def make_groups(board, groups):
    """Real KiCad groups, so a block selects and moves as one object."""
    for name, members in groups:
        group = pcbnew.PCB_GROUP(board)
        group.SetName(name)
        for footprint in members:
            group.AddItem(footprint)
        board.Add(group)
    return len(groups)


def strip_groups(path):
    """Remove the groups a previous run made, as text, before the board loads.

    A placement script has to be re-runnable, and re-running it must not leave
    two groups called BOOST. Deleting them through pcbnew is not an option on
    KiCad 10.0.3 - BOARD.Remove() leaves the swig layer holding freed memory and
    the next board operation segfaults - so they go out of the file instead,
    with a paren-depth scan.
    """
    with open(path, "r", encoding="utf-8", newline="") as handle:
        text = handle.read()
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.replace("\r\n", "\n").split("\n")

    kept, removed, depth, dropping = [], 0, 0, False
    for line in lines:
        if not dropping and line.startswith("\t(group "):
            dropping, depth, removed = True, 0, removed + 1
        if dropping:
            depth += line.count("(") - line.count(")")
            if depth <= 0:
                dropping = False
            continue
        kept.append(line)

    if removed:
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(newline.join(kept))
    return removed
