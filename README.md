# kicad-board-design

```
/plugin marketplace add yeyintlwin/kicad-board-design
```

Or clone it and point KiCad's Python at `examples/base-station/scripts/`. The
method, the shared library and both boards are in this one repository.

A method for designing KiCad PCBs entirely from Python scripts — no interactive
editing, and no commercial autorouter. Symbols, footprints, schematic,
placement, copper and ground pours are all generated. The board on disk is a
pure function of the scripts, so it can be re-run from nothing, and a change
shows up in git as only that change.

This is packaged as a Claude skill. An agent that has never seen the project
should be able to read `skills/kicad-board-design/SKILL.md`, open one or two
references, and design a board the same way.

Written against KiCad 10. The API traps in
`skills/kicad-board-design/references/kicad-api.md` and
`skills/kicad-board-design/references/pcbnew-python-traps.md` were probed
against 10.0.3, and the scripts were last run against 10.0.5. Both boards record
only `(generator_version "10.0")`, so the file itself does not narrow it further.

**Cloning on Windows.** The longest path in the repository is 106 characters,
and Windows' 260-character default applies to the whole absolute path — so a
clone into a directory deeper than about 150 characters stops at checkout with
`Filename too long`. Anywhere ordinary is fine. If you do hit it:

```
git clone -c core.longpaths=true https://github.com/yeyintlwin/kicad-board-design
```

## What is here

| Path | What it holds |
|---|---|
| `skills/kicad-board-design/SKILL.md` | The entry point, and the one file to read first: the pipeline, the twenty rules, the side tools, how to change a board that is already routed, and how to start a board of your own. |
| `skills/kicad-board-design/references/` | Six references the skill sends you to — `pipeline.md`, `design-rules.md`, `checks.md`, `kicad-api.md`, `pcbnew-python-traps.md` and `case-studies.md`. `SKILL.md` says which to open when. |
| `lib/` | Eight modules with no board in them, shared by both examples. |
| `examples/base-station/` | The board the method was finished on: 25 scripts plus `verify.sh`, seven hand-drawn buses, three footprints drawn here, the KiCad project, `design.toml`, `parts.csv` and `ROUTING-LOG.md`. |
| `examples/table-display/` | The same engine one board older: 15 scripts plus `verify.sh`, two footprints drawn here, the KiCad project and `parts.csv`. |
| `.claude-plugin/` | The plugin and marketplace manifests, so the repository installs as a Claude Code plugin. |

The shared library, roughly in the order a board meets it:

| `lib/` | |
|---|---|
| `layout.py` | Blocks — a board declared as functional groups, then placed and checked |
| `preview.py` | A planned placement as a web page, before `pcbnew` is asked to save anything |
| `stitching.py` | Reads the copper already on a board and ties the two ground pours through it |
| `design.py` | Handles for picking a finished board up and turning it over in Python |
| `place_refs.py` | Silkscreen designators moved off whatever they landed on top of |
| `spiral.py` | The reference shape for rule 15, in the only geometry a board allows |
| `fabrication.py` | The JLCPCB order package: gerbers, drill, BOM and placement file |
| `config.py` | Reads `design.toml` and prints what changing a value invalidates — but see the second caveat at the end |

## The shape of it

Eleven numbered stages, run in order, each loading the `.kicad_pcb` the previous
one saved:

```
make_libraries → make_schematic → check_netlist → import_netlist
   → place_board → preview_layout
   → route_group "<block>"  per block        ← three minutes each
     (or zones.py --strip → route_board, the whole board at once, twenty minutes)
   → route_between → merge_bridges → straighten → zones.py → verify.sh → fab.py
```

Routing is about ninety-two per cent of the total time, and that single ratio
explains most of the design:

- An HTML preview argues about placement in a browser before `pcbnew` writes
  anything, because a KiCad render is the last and most expensive place to find
  out a block is in the wrong corner.
- The bridge merge and the straightener are post-passes over finished copper,
  because tuning the router's cost constants means twenty minutes per data
  point. Raising the via price was tried and reverted; the merge pass did the
  same job in under a second.
- A settings table records what each change actually invalidates, so a cheap
  change does not drag a re-route behind it.

Around the stages sit eleven side tools — copper ripped out, one connection
drawn, a bus placed by hand, a dangling stub deleted, a whole layer printed as a
picture. They are not stages and have no budget. `SKILL.md` tabulates which of
them write the board, and which one has no `--dry-run` at all.

Two further sequences are written down there, and neither is the pipeline above.
**Changing a board that is already routed** has its own order, because several
of the build commands quietly destroy hand-tuned copper: `place_board.py` moves
pads out from under track that stays exactly where it was, and
`zones.py --strip` is the start-again button. **Starting a board of your own**
is a third sequence — the first step cannot be automated, the board's name is a
literal string in eleven files, and the net table is the actual work.

The layer policy: the bottom copper layer is a ground plane, signals live on
top, and the only thing a signal may do on the bottom is duck under a track in
the way and come straight back up. Ground itself is never routed as tracks — it
is poured on both layers and stitched with vias.

## The two example boards

Both live in this repository, under `examples/`.

**Base station carrier** — `examples/base-station/`. A 100 × 92 mm two-layer
carrier: a 9–12 V barrel jack with reverse-polarity protection, a buck regulator
making 5 V, a 3.3 V LDO, a W5500 Ethernet jack, two socketed Seeed XIAO ESP32
modules (a gateway and a table radio), indicators, a setup button, a UART header
and test points. It is laid out in nine functional blocks. This is the board the
method was finished on, and the only one with the full pipeline.

**Table display** — `examples/table-display/`. A 59 × 29 mm board that sits
directly behind a 2.13-inch e-paper panel: a soldered-down XIAO ESP32-C3, a
24-pin 0.5 mm ZIF for the panel FPC, the SSD1680 boost circuit, and a protected
single-cell LiPo. It is the same engine one board older — no generated
libraries, no generated schematic, no netlist gate, no bridge merge and no
straightener, and its router runs on a finer grid with different widths. It does
draw on `lib/`, sharing the block placement, the placement preview, the ground
stitching and the fabrication package with the base station.
**Do not read table-display code as an example of the rules here**; it predates
most of them.

## Where the rest of the material lives

| | |
|---|---|
| Rules, with the reason for each | `skills/kicad-board-design/references/design-rules.md` |
| Beliefs that turned out to be wrong, each with what it cost | `skills/kicad-board-design/references/case-studies.md` |
| Scripts | `examples/base-station/scripts/`, `examples/table-display/scripts/` |
| Settings, and what changing one costs | `examples/base-station/design.toml` — every tunable, plus the pipeline table |
| Routing history | `examples/base-station/ROUTING-LOG.md` — one row per routing change, so a number already tried is not tried again |
| Copper written by hand, where A\* was the wrong tool | `examples/base-station/buses/` — waypoint tables fed to `draw_bus.py` |
| Parts, each with a substitution rule and a source note | `examples/base-station/parts.csv`, `examples/table-display/parts.csv` |

## About the datasheets

`parts.csv` names a PDF for most rows of the base station, and the schematic and
symbol library carry datasheet fields. **Those PDFs are not in this repository**
— they are the manufacturers', not ours to redistribute. The paths say which
part a row means; fetch the PDFs from the manufacturer or a distributor by MPN
and drop them in `examples/<board>/datasheets/`, which is where the paths point.

## Two things to know before trusting a number

**The board carries a different route from the one the references measure.** An
early routing run was stripped on purpose — all 605 track segments and 192 vias —
to start again in the search rather than in post-passes, and the board was then
re-routed. What is on disk today is 305 segments, 12 arcs, 95 vias and two poured
ground planes. Larger figures quoted in the references belong to the run that was
thrown away; the scripts that produced them are still the scripts.

**`design.toml` is documentation, not configuration.** Its header says the
scripts read it. They do not — no script imports the config loader, and every
number still lives as a module constant. Changing a value there and re-running
the stage it names does nothing.
