# kicad-board-design

A method for designing KiCad PCBs entirely from Python scripts — no interactive
editing, and no commercial autorouter. Symbols, footprints, schematic,
placement, copper and ground pours are all generated. The board on disk is a
pure function of the scripts, so it can be re-run from nothing, and a change
shows up in git as only that change.

This is packaged as a Claude skill. An agent that has never seen the project
should be able to read `SKILL.md`, open one or two references, and design a
board the same way.

## What is here

| File | What it holds |
|---|---|
| `SKILL.md` | The entry point. A page: what the method is, the pipeline, the rules, and where to look next. |
| `references/pipeline.md` | The ten stages, what each owns, what a change forces you to re-run, and the four places the pipeline table is behind the code. |
| `references/design-rules.md` | Every routing and placement rule with the reason it exists, and the failure that bought it. |
| `references/checks.md` | The fifteen checks, what each one caught, and which seven refuse to write the board. |
| `references/kicad-api.md` | The KiCad 10 Python API as this project found it, organised by what you are trying to do. Read before writing `pcbnew` code. |
| `references/pcbnew-python-traps.md` | The same ground as a numbered trap list, with raw probe transcripts against KiCad 10.0.3. |
| `references/case-studies.md` | Fifty-seven beliefs that turned out to be wrong, each with what it cost. |

## The shape of it

Ten stages, run in order, each loading the `.kicad_pcb` the previous one saved:

```
make_libraries → make_schematic → check_netlist → import_netlist
   → place_board → preview_layout
   → route_group "<block>"  per block        ← three minutes each
     (or zones.py --strip → route_board, the whole board at once, twenty minutes)
   → merge_bridges → straighten → zones.py → verify.sh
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

The layer policy: the bottom copper layer is a ground plane, signals live on
top, and the only thing a signal may do on the bottom is duck under a track in
the way and come straight back up. Ground itself is never routed as tracks — it
is poured on both layers and stitched with vias.

## The two example boards

Both live in this repository, under `hardware/`.

**Base station carrier** — `hardware/base-station/`. A 100 × 92 mm two-layer
carrier: a 9–12 V barrel jack with reverse-polarity protection, a buck regulator
making 5 V, a 3.3 V LDO, a W5500 Ethernet jack, two socketed Seeed XIAO ESP32
modules (a gateway and a table radio), indicators, a setup button, a UART header
and test points. It is laid out in nine functional blocks. This is the board the
method was finished on, and the only one with the full pipeline.

**Table display** — `hardware/table-display/`. A roughly 59 × 29 mm board that
sits directly behind a 2.13-inch e-paper panel: a soldered-down XIAO ESP32-C3, a
24-pin 0.5 mm ZIF for the panel FPC, the SSD1680 boost circuit, and a protected
single-cell LiPo. It is the same engine one board older — no generated
libraries, no generated schematic, no netlist gate, no preview, no bridge merge
and no straightener, and its router runs on a finer grid with different widths.
**Do not read table-display code as an example of the rules here**; it predates
most of them.

## Where the rest of the material lives

| | |
|---|---|
| Spec | `docs/superpowers/specs/2026-08-09-table-display-base-station-kicad-design.md` — revision B, sections B1 to B13, carries most of the rules with the reason for each |
| Plan | `docs/superpowers/plans/2026-08-09-base-station-kicad-plan.md` — including a long record of what went wrong and what fixed it |
| Scripts | `hardware/base-station/scripts/`, `hardware/table-display/scripts/` |
| Shared library | `hardware/lib/design.py` (reading a board in Python), `hardware/lib/config.py` (the settings loader) |
| Settings | `hardware/base-station/design.toml` — every tunable, plus the pipeline table |
| Routing history | `hardware/base-station/ROUTING-LOG.md` — one row per routing change, so a number already tried is not tried again |

## Two things to know before trusting a number

**The board file no longer carries the copper the documents measure.** A commit
stripped all 605 track segments and 192 vias on purpose, to start the routing
again in the search rather than in post-passes. The placement is untouched. The
measurements in the references are history; the scripts that produced them are
still the scripts.

**`design.toml` is documentation, not configuration.** Its header says the
scripts read it. They do not — no script imports the config loader, and every
number still lives as a module constant. Changing a value there and re-running
the stage it names does nothing.
