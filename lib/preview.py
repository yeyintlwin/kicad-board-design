"""Draw a planned placement as a web page, before pcbnew is asked to save it.

    import preview
    parts, clashes = preview.collect(BOARD_PATH, BLOCKS, prepare=...)
    preview.write(OUT_HTML, title=..., frame=..., blocks=BLOCKS, parts=parts, ...)

WHY THIS EXISTS
A KiCad render is the last thing in the pipeline, which makes it the most
expensive place to discover that a block is in the wrong corner. This page is
the first thing: the board to scale, every functional block as a labelled frame,
and every part drawn at its true courtyard size, so the layout can be argued
about while changing it still costs one line in BLOCKS.

It is not a mock-up. The geometry comes from the placement script's own BLOCKS
and the part outlines come from the real footprints' courtyards after the
planned rotation is applied, so what the page shows is what the board will be.
Parts that overlap are drawn in red and the page says so in words.

WHY IT IS HERE AND NOT IN A BOARD'S SCRIPTS
The base station wrote it first and none of it is about that board. A board
supplies its own colours, its own notes and its own list of what leaves the
edge; everything else - loading, placing into memory, measuring, drawing,
colouring the clashes - is the same work twice.
"""

import os

import pcbnew


def collect(board_path, blocks, prepare=None, place=None):
    """Place into memory only, then read back what the board would look like.

    Nothing is written. `prepare` runs on the loaded board before placement -
    that is where a board adds its mounting holes and fiducials. `place` is the
    placement function, defaulting to layout.place_footprints.
    """
    if place is None:
        import layout
        place = layout.place_footprints

    board = pcbnew.LoadBoard(board_path)
    if prepare is not None:
        prepare(board)
    _placed, missing, unplaced, _groups = place(board, blocks)

    by_ref = {fp.GetReference(): fp for fp in board.GetFootprints()}
    parts = []
    for name, bx, by, _bw, _bh, members in blocks:
        for entry in members:
            ref, dx, dy, rotation = entry[:4]
            footprint = by_ref.get(ref)
            if footprint is None:
                continue
            box = footprint.GetCourtyard(footprint.GetLayer()).BBox()
            parts.append({
                "ref": ref,
                "block": name,
                "value": footprint.GetValue(),
                "x": pcbnew.ToMM(box.GetLeft()),
                "y": pcbnew.ToMM(box.GetTop()),
                "w": pcbnew.ToMM(box.GetWidth()),
                "h": pcbnew.ToMM(box.GetHeight()),
                "cx": bx + dx,
                "cy": by + dy,
                "rot": rotation,
            })
    return board, parts, missing, unplaced


def overlapping(parts):
    """Refs involved in a courtyard overlap, so the page can colour them."""
    bad = set()
    for i, a in enumerate(parts):
        for b in parts[i + 1:]:
            if (a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"]
                    and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]):
                bad.add(a["ref"])
                bad.add(b["ref"])
    return bad


def edge_of(frame, cx, cy):
    """Which board edge a connector leaves from, for the cable notes."""
    left, top, right, bottom = frame
    near = [(cy - top, "top"), (bottom - cy, "bottom"),
            (cx - left, "left"), (right - cx, "right")]
    return min(near)[1]


def render(title, subtitle, frame, blocks, parts, clashes, missing, unplaced,
           colours, notes, holes=(), edges=(), scale=6.0, label_at=None):
    left, top, right, bottom = frame
    label_at = label_at or {}

    def px(value):
        return "%.1f" % (value * scale)

    out = []
    add = out.append

    add('<meta charset="utf-8">')
    add('<title>%s</title>' % title)
    add('<style>%s</style>' % CSS)
    add('<h1>%s</h1>' % title)
    add('<p class="sub">%s</p>' % subtitle)

    if clashes:
        add('<div class="alert bad"><b>%d parts overlap.</b><ul>%s</ul></div>'
            % (len(clashes), "".join("<li>%s</li>" % c for c in clashes)))
    else:
        add('<div class="alert ok">No part overlaps anything else.</div>')
    if missing:
        add('<div class="alert bad">Not on the board: %s</div>'
            % ", ".join(missing))
    if unplaced:
        add('<div class="alert bad">On the board but in no block: %s</div>'
            % ", ".join(unplaced))

    bad = overlapping(parts)

    add('<div class="wrap">')
    add('<div class="board" style="width:%spx;height:%spx">'
        % (px(right - left), px(bottom - top)))

    # Blocks first, so parts draw on top of their frame.
    for name, bx, by, bw, bh, _members in blocks:
        colour = colours.get(name, "#334155")
        add('<div class="block" style="left:%spx;top:%spx;width:%spx;'
            'height:%spx;--c:%s"></div>'
            % (px(bx - left), px(by - top), px(bw), px(bh), colour))
        lx, ly = label_at.get(name, (bx + bw / 2.0, by + bh - 1.4))
        add('<div class="blockname" style="left:%spx;top:%spx;--c:%s">%s</div>'
            % (px(lx - left), px(ly - top), colour, name))

    for hx, hy in holes:
        add('<div class="hole" style="left:%spx;top:%spx"></div>'
            % (px(hx - left - 1.6), px(hy - top - 1.6)))

    for part in parts:
        colour = colours.get(part["block"], "#334155")
        cls = "part bad" if part["ref"] in bad else "part"
        add('<div class="%s" style="left:%spx;top:%spx;width:%spx;height:%spx;'
            '--c:%s" title="%s %s at %.1f, %.1f mm, %d deg">%s</div>'
            % (cls, px(part["x"] - left), px(part["y"] - top),
               px(part["w"]), px(part["h"]), colour,
               part["ref"], part["value"], part["cx"], part["cy"], part["rot"],
               part["ref"]))

    add('</div>')

    add('<div class="side">')
    if edges:
        add('<h2>What leaves the board, and where</h2><table>')
        for ref, label in edges:
            found = next((p for p in parts if p["ref"] == ref), None)
            if found:
                add('<tr><td>%s</td><td>%s</td><td class="edge">%s edge</td></tr>'
                    % (ref, label, edge_of(frame, found["cx"], found["cy"])))
        add('</table>')

    add('<h2>Blocks</h2>')
    for name, _bx, _by, bw, bh, members in blocks:
        colour = colours.get(name, "#334155")
        add('<div class="note"><h3 style="--c:%s">%s</h3>'
            '<p class="meta">%g x %g mm, %d part%s</p><p>%s</p></div>'
            % (colour, name, bw, bh, len(members),
               "" if len(members) == 1 else "s", notes.get(name, "")))
    add('</div></div>')

    return "\n".join(out)


def write(path, **kwargs):
    directory = os.path.dirname(path)
    if directory and not os.path.isdir(directory):
        os.makedirs(directory)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(render(**kwargs))
    return path


CSS = """
:root { --ink:#0f172a; --dim:#64748b; --line:#cbd5e1; --bg:#f8fafc;
        --card:#ffffff; --copper:#b87333; }
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) { --ink:#e2e8f0; --dim:#94a3b8;
    --line:#334155; --bg:#0b1120; --card:#111827; }
}
:root[data-theme="dark"] { --ink:#e2e8f0; --dim:#94a3b8; --line:#334155;
    --bg:#0b1120; --card:#111827; }
* { box-sizing: border-box; }
body { margin:0; padding:24px; background:var(--bg); color:var(--ink);
       font:14px/1.5 "Segoe UI", system-ui, sans-serif; }
h1 { margin:0 0 4px; font-size:22px; }
.sub { margin:0 0 16px; color:var(--dim); }
.alert { padding:10px 14px; border-radius:6px; margin-bottom:14px;
         border:1px solid var(--line); background:var(--card); }
.alert.ok { border-left:4px solid #15803d; }
.alert.bad { border-left:4px solid #be123c; }
.alert ul { margin:6px 0 0; padding-left:20px; }
.wrap { display:flex; gap:28px; align-items:flex-start; flex-wrap:wrap; }
.board { position:relative; background:#1c6b3f; border:2px solid #14532d;
         border-radius:8px; flex:none; box-shadow:0 8px 24px rgba(0,0,0,.25); }
.block { position:absolute; border:1.5px dashed var(--c); border-radius:4px;
         background:color-mix(in srgb, var(--c) 14%, transparent); }
.blockname { position:absolute; z-index:4; transform:translate(-50%,-50%);
             font-size:9px; font-weight:700; letter-spacing:.4px; color:#fff;
             background:var(--c); padding:1px 5px; border-radius:3px;
             white-space:nowrap; }
.part { position:absolute; z-index:2;
        background:color-mix(in srgb, var(--c) 78%, #fff);
        border:1px solid rgba(0,0,0,.45); border-radius:2px; color:#fff;
        font-size:7px; line-height:1; display:flex; align-items:center;
        justify-content:center; overflow:hidden; font-weight:600; }
.part.bad { background:#dc2626; border-color:#7f1d1d;
            box-shadow:0 0 0 2px #fca5a5; }
.hole { position:absolute; width:19.2px; height:19.2px; border-radius:50%;
        background:var(--bg); border:2px solid #94a3b8; }
.side { flex:1; min-width:320px; max-width:520px; }
h2 { font-size:15px; margin:0 0 8px; }
table { border-collapse:collapse; width:100%; margin-bottom:22px;
        background:var(--card); border:1px solid var(--line); border-radius:6px;
        overflow:hidden; }
td { padding:6px 10px; border-bottom:1px solid var(--line); }
tr:last-child td { border-bottom:none; }
td:first-child { font-weight:700; width:44px; }
.edge { color:var(--copper); font-weight:600; white-space:nowrap; }
.note { background:var(--card); border:1px solid var(--line);
        border-left:4px solid var(--c); border-radius:6px; padding:8px 12px;
        margin-bottom:8px; }
.note h3 { margin:0; font-size:13px; color:var(--c); }
.note .meta { margin:2px 0 4px; color:var(--dim); font-size:12px; }
.note p:last-child { margin:0; }
"""
