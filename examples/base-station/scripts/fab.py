"""Build the JLCPCB order package: gerbers, drill, BOM and placement file.

    python hardware/base-station/scripts/fab.py
    python hardware/base-station/scripts/fab.py --skip-drc

Plain Python, not KiCad's - this only drives kicad-cli and rewrites two CSV
headers, so it runs anywhere.

WHAT COMES OUT, in fabrication/
    base-station-gerbers.zip     the one file JLCPCB's "Add gerber file" takes
    base-station-bom.csv         "Add BOM file"
    base-station-cpl.csv         "Add CPL file"
    ORDER.md                     every option to pick on their form, and why
    gerbers/                     the same gerbers loose, for looking at

IT REFUSES TO BUILD A BOARD THAT DOES NOT PASS
DRC runs first, at error severity, and a single error stops the build. Warnings
do not: this board carries eight the developer has read and accepted. Pass
--skip-drc only when you already know why.

THREE THINGS ABOUT THIS BOARD THAT THE FILES CANNOT SAY
1. The three module sockets U3, U4 and U5 are marked Do Not Populate, so they are
   not in the BOM or the placement file. That is deliberate - they are fitted by
   hand afterwards. JLCPCB fits everything else.
2. J1 is through-hole. JLCPCB charges separately for through-hole assembly and
   it has to be ticked on the form; it is not part of the SMT price.
3. The three indicator LEDs number their pins the OPPOSITE way to KiCad, so the
   rotation in the placement file has to be checked against JLCPCB's own preview
   before the order is paid for. ORDER.md says which pad the cathode has to land
   on for each one.

COORDINATES
Gerbers, drill and placement all come out in the board's own absolute frame -
no drill/place origin is set on this board, so setting one for the placement
file alone would move it 100 mm away from the copper. JLCPCB aligns the
placement file to the board outline it reads from the gerbers, and the three
files agree with each other, which is what that alignment needs.
"""

import csv
import io
import os
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
BOARD = os.path.join(PROJECT, "base-station.kicad_pcb")
SCHEMATIC = os.path.join(PROJECT, "base-station.kicad_sch")
OUT = os.path.join(PROJECT, "fabrication")
GERBERS = os.path.join(OUT, "gerbers")

CLI = os.environ.get("KICAD_CLI") or os.path.join(
    os.environ.get("LOCALAPPDATA", ""),
    "Programs", "KiCad", "10.0", "bin", "kicad-cli.exe")

# Two copper layers, both masks, both silkscreens, and the outline. No paste:
# JLCPCB cuts its own stencil from the pad geometry and ignores a paste layer.
# No fab or courtyard layers - those are for people, and sending them invites
# somebody to plot them onto the board.
LAYERS = "F.Cu,B.Cu,F.Mask,B.Mask,F.SilkS,B.SilkS,Edge.Cuts"


def run(args, what):
    print("  " + what)
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode != 0:
        sys.stdout.write(result.stdout)
        sys.stderr.write(result.stderr)
        raise SystemExit("%s failed (exit %d)" % (what, result.returncode))
    return result.stdout


def drc():
    print("DRC, at error severity")
    report = os.path.join(OUT, "reports", "drc.txt")
    os.makedirs(os.path.dirname(report), exist_ok=True)
    result = subprocess.run(
        [CLI, "pcb", "drc", "--severity-error", "--schematic-parity",
         "--exit-code-violations", "--output", report, BOARD],
        capture_output=True, text=True)
    for line in result.stdout.splitlines():
        if line.strip():
            print("  " + line.strip())
    if result.returncode not in (0, 5):
        raise SystemExit("DRC could not run (exit %d)" % result.returncode)
    with io.open(report, encoding="utf-8") as handle:
        text = handle.read()
    errors = [l for l in text.splitlines() if l.startswith("[")]
    if errors:
        print()
        for line in errors:
            print("  " + line)
        raise SystemExit("%d DRC errors. Nothing built." % len(errors))
    print("  no errors")


def gerbers():
    print("gerbers and drill")
    if os.path.isdir(GERBERS):
        shutil.rmtree(GERBERS)
    os.makedirs(GERBERS)
    run([CLI, "pcb", "export", "gerbers",
         "--output", GERBERS + os.sep, "--layers", LAYERS,
         # X2 attributes and netlist attributes confuse older CAM tools and
         # JLCPCB's own guide asks for them off.
         "--no-x2", "--no-netlist",
         "--check-zones",
         BOARD], "gerbers")
    run([CLI, "pcb", "export", "drill",
         "--output", GERBERS + os.sep,
         "--format", "excellon", "--excellon-units", "mm",
         "--drill-origin", "absolute",
         # PTH and NPTH in one file. JLCPCB reads either; one file is one less
         # thing to forget to include.
         "--excellon-zeros-format", "decimal",
         "--generate-map", "--map-format", "gerberx2",
         BOARD], "drill")

    archive = os.path.join(OUT, "base-station-gerbers.zip")
    names = sorted(os.listdir(GERBERS))
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in names:
            zf.write(os.path.join(GERBERS, name), name)
    print("  %d files -> %s" % (len(names), os.path.basename(archive)))
    return names


def bom():
    """The BOM, in the four columns JLCPCB's parser looks for.

    Exported from a COPY of the schematic. kicad-cli opens the file to read it
    and SAVES IT BACK on the way out, reformatted - it renamed the root sheet
    and rewrote every embedded symbol, so a build step that only reads turned
    into a 4,000-line diff against what make_schematic.py produces. The next
    person to regenerate the schematic would have seen that diff and had no way
    to tell which side was right.
    """
    print("BOM")
    scratch = os.path.join(OUT, "_bom-scratch.kicad_sch")
    shutil.copy2(SCHEMATIC, scratch)
    raw = os.path.join(OUT, "bom-raw.csv")
    run([CLI, "sch", "export", "bom", "--output", raw,
         "--fields", "Value,Reference,Footprint,LCSC",
         "--labels", "Comment,Designator,Footprint,LCSC Part #",
         "--group-by", "Value,Footprint,LCSC",
         # Designators comma-separated and NEVER as a range: JLCPCB reads
         # "C1-C4" as one designator called C1-C4 and the order comes back
         # short three capacitors.
         "--ref-delimiter", ",", "--ref-range-delimiter", "",
         "--exclude-dnp",
         scratch], "bom")
    os.remove(scratch)

    out = os.path.join(OUT, "base-station-bom.csv")
    rows, without = [], []
    with io.open(raw, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if not row.get("Designator"):
                continue
            if not (row.get("LCSC Part #") or "").strip():
                without.append(row["Designator"])
            rows.append(row)
    with io.open(out, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, ["Comment", "Designator", "Footprint", "LCSC Part #"])
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in writer.fieldnames})
    os.remove(raw)
    print("  %d lines -> %s" % (len(rows), os.path.basename(out)))
    if without:
        print("  NO LCSC NUMBER, so JLCPCB cannot source these: %s"
              % ", ".join(without))
    return rows, without


def cpl():
    """The placement file, in JLCPCB's five columns."""
    print("placement (CPL)")
    raw = os.path.join(OUT, "cpl-raw.csv")
    run([CLI, "pcb", "export", "pos", "--output", raw,
         "--format", "csv", "--units", "mm", "--side", "both",
         "--exclude-dnp",
         BOARD], "pos")

    out = os.path.join(OUT, "base-station-cpl.csv")
    rows = []
    with io.open(raw, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            ref = row.get("Ref") or row.get("Designator")
            if not ref:
                continue
            rows.append({
                "Designator": ref,
                "Mid X": row.get("PosX", ""),
                "Mid Y": row.get("PosY", ""),
                # JLCPCB says "top"/"bottom", KiCad says "top"/"bottom" too,
                # but capitalised differently depending on version.
                "Layer": (row.get("Side", "") or "").strip().lower(),
                "Rotation": row.get("Rot", ""),
            })
    with io.open(out, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, ["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        writer.writeheader()
        writer.writerows(rows)
    os.remove(raw)
    print("  %d parts -> %s" % (len(rows), os.path.basename(out)))
    return rows


def order_note(names, bom_rows, without, cpl_rows):
    leds = {r["Designator"]: r["Rotation"]
            for r in cpl_rows if r["Designator"] in ("D6", "D7", "D8")}
    through_hole = [r["Designator"] for r in cpl_rows if r["Designator"] == "J1"]

    # Which sides carry parts, read from the placement file rather than assumed.
    # Two 0603 resistors on the back are worth about as much as the whole SMT
    # setup charge, and that is not a thing to discover at the checkout.
    back = sorted(r["Designator"] for r in cpl_rows if r["Layer"] == "bottom")
    if back:
        sides = ("**Top AND bottom.** %s %s on the back."
                 % (", ".join(back),
                    "is" if len(back) == 1 else "are"))
        grade = ("**Standard**, not Economic. Economic PCBA fits one side only, "
                 "and this board has parts on both.")
        warning = BACK_SIDE_WARNING % {
            "refs": ", ".join(back),
            "n": len(back),
            "plural": "" if len(back) == 1 else "s",
        }
    else:
        sides = "Top side. Every fitted part is on the front."
        grade = "Economic. Nothing here needs their standard line."
        warning = ""

    text = ORDER_TEMPLATE % {
        "files": "\n".join("  " + n for n in names),
        "bom": len(bom_rows),
        "parts": len(cpl_rows),
        "sides": sides,
        "grade": grade,
        "backwarning": warning,
        "leds": "\n".join("| %s | %s | %s |"
                          % (ref, leds[ref], LED_CATHODE[ref])
                          for ref in sorted(leds)),
        "missing": ("None - every line has an LCSC number."
                    if not without else
                    "**" + ", ".join(without) + "** have no LCSC number and "
                    "JLCPCB cannot source them."),
        "th": ("J1, the DC barrel jack." if through_hole else "None."),
    }
    path = os.path.join(OUT, "ORDER.md")
    with io.open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    print("  -> %s" % os.path.basename(path))


BACK_SIDE_WARNING = """### The back side costs real money - decide before you upload

%(refs)s sit on the back of the board. That single fact moves the order from
JLCPCB's Economic PCBA to Standard: Economic fits one side, and a second side is
a second setup, a second stencil and a second reflow pass, charged as such.

For %(n)d resistor%(plural)s. Two ways out, and this is the developer's call:

1. **Pay for both sides.** Nothing changes. Upload as built.
2. **Fit %(refs)s by hand** and order top-side only. Mark them Do Not Populate in
   the schematic, re-run this script, and they drop out of both the BOM and the
   placement file. They are 0603 parts with the whole back of the board clear
   around them, so they are an easy hand solder - and the pads are already
   reachable, which is why they went on the back in the first place.

Nothing about the board changes either way. This is a purchasing decision, not a
design one.
"""


LED_CATHODE = {
    "D6": "the pad nearer x 152.06",
    "D7": "the pad nearer x 153.79",
    "D8": "the pad nearer x 153.94",
}


ORDER_TEMPLATE = """# Ordering the base station at JLCPCB

Built by `scripts/fab.py`. Rebuild it rather than editing anything here by hand.

## The three files to upload

| Their field | Upload |
|---|---|
| Add gerber file | `base-station-gerbers.zip` |
| Add BOM file | `base-station-bom.csv` |
| Add CPL file | `base-station-cpl.csv` |

## Board options

| Option | Value | Why |
|---|---|---|
| Base material | FR-4 | |
| Layers | 2 | |
| Dimensions | 100 x 92 mm | should be read from the gerbers automatically |
| PCB quantity | 5 | their smallest bracket |
| Product type | Industrial/Consumer electronics | |
| Different design | 1 | |
| Delivery format | Single PCB | no panel |
| PCB thickness | 1.6 mm | what the 0.30 mm drill and 0.15 mm annular ring assume |
| PCB colour | any | |
| Silkscreen | white on green, black on white | |
| Surface finish | HASL (lead free) or ENIG | ENIG if the boards will sit before assembly |
| Outer copper weight | 1 oz | the 35 um the track widths were sized against |
| Via covering | Tented | 72 stitching vias sit under the pours; tenting keeps solder out |
| Board outline tolerance | +/-0.2 mm | |
| Confirm production file | yes | it is the last chance to see their rendering |
| Remove order number | "Specify a location" or "No" | there is room in the top-left margin |

## Assembly options

| Option | Value | Why |
|---|---|---|
| PCBA type | %(grade)s |
| Assembly side | %(sides)s |
| PCBA qty | 2 to 5 | |
| Tooling holes | Added by JLCPCB | the board's own M3 holes are for mounting, not tooling |
| Through-hole assembly | YES - %(th)s | charged separately from SMT; leave it off and the jack arrives loose |

%(backwarning)s

## BEFORE YOU PAY: check the three LEDs

The LEDs on this board number their pins the OPPOSITE way to KiCad. The board is
right and the placement file is right for KiCad's numbering, so the rotation has
to be confirmed against JLCPCB's own preview - not assumed.

In their placement preview, the CATHODE (the marked end) must land on:

| Part | Rotation in the CPL | Cathode must land on |
|---|---|---|
%(leds)s

If it does not, add 180 to those three rotations and check again.

This is the one thing on the whole order that cannot be recovered afterwards:
all three are reflowed, and reworking an 0603 and two 0805 parts on every unit
costs more than the boards.

## What JLCPCB will NOT fit

The three module sockets U3, U4 and U5 are marked Do Not Populate and are absent
from both the BOM and the placement file. They are fitted by hand afterwards, and
the ESP32 and Ethernet modules plug into them. The four M3 mounting holes, the
three fiducials and the nine test points are board features, not parts.

## Sourcing

%(missing)s

## What is in the package

%(bom)d BOM lines, %(parts)d placed parts, and these gerbers:

```
%(files)s
```
"""


def main():
    os.makedirs(OUT, exist_ok=True)
    if "--skip-drc" not in sys.argv:
        drc()
    names = gerbers()
    bom_rows, without = bom()
    cpl_rows = cpl()
    print("order note")
    order_note(names, bom_rows, without, cpl_rows)
    print()
    print("fabrication/ is ready to upload.")
    print("READ fabrication/ORDER.md BEFORE PAYING - the three LEDs need a "
          "rotation check against JLCPCB's own preview.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
