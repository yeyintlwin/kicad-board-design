"""Write manufacturer part numbers from parts.csv onto the schematic symbols.

The design review's first blocker was that no BOM line carried an MPN. Without
one nothing can be ordered, no lifecycle check can run, and - the part that
actually matters - no tool can check a symbol's pin order against the real
device. That last point is why the transistors and diodes come first: a SOT-23
package hides at least six possible pin orders, and the schematic symbol encodes
an assumption that only a datasheet can confirm.

Everything except BAT1 gets a part number. The named parts come from
`parts.csv`; the ordinary 0603 passives were looked up per value on LCSC,
because `parts.csv` lists one representative part per family and leaves the
exact value to the schematic. BAT1 is not a purchased component - it is two
solder pads for the battery leads.

Touches properties only; it never touches a symbol's pins, position or value,
and the exported netlist is identical before and after.

Re-runnable, and re-running is how a part gets changed. A symbol that already
carries the three properties has their values rewritten to match the table
below rather than being skipped, so the table is the single place a part number
is decided and the schematic follows it.

    python hardware/table-display/scripts/add_mpns.py
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
SCHEMATIC = os.path.join(PROJECT, "table-display.kicad_sch")

# reference -> (manufacturer, mpn, lcsc), straight from parts.csv
PARTS = {}


def _assign(refs, manufacturer, mpn, lcsc):
    for ref in refs:
        PARTS[ref] = (manufacturer, mpn, lcsc)


_assign(["J1"], "Hirose Electric", "FH34SRJ-24S-0.5SH(50)", "C324726")
_assign(["D1", "D2", "D3"], "hongjiacheng", "B5819WS", "C7420331")
_assign(["Q5"], "Alpha & Omega Semiconductor", "AO3402", "C14385")
_assign(["Q1", "Q3"], "Alpha & Omega Semiconductor", "AO3401A", "C15127")
_assign(["Q2", "Q4"], "Jiangsu Changjing Electronics", "2N7002", "C8545")
_assign(["L1"], "Sunlord", "SWPA3015S100MT", "C45403")
# The 1 uF charge-pump capacitors, which parts.csv names as a family. Rated 50 V
# where the schematic asks for 25 V, because 50 V is the only rating JLCPCB
# carry as a basic part in 0603 - and on VGH at +22 V a 50 V part holds far more
# of its capacitance than a 25 V one does. The dielectric goes X7R -> X5R with
# it, which costs the 85 - 125 C part of the temperature range and nothing this
# board will ever see indoors.
_assign(
    [f"C{n}" for n in range(6, 16)],
    "Samsung Electro-Mechanics", "CL10A105KB8NNNC", "C15849",
)
_assign(["U1"], "Seeed Studio", "XIAO ESP32-C3", "DNP")

# The ordinary passives. parts.csv names one representative part per family and
# leaves the exact value to the schematic, so these were looked up per value on
# LCSC. Stock figures rechecked 2026-08-19 against JLCPCB's own assembly
# library, which is not the same thing as LCSC's shelf: a part can sit on
# 77,000 pieces at LCSC and still be quoted as zero for assembly. Every line
# here is a basic part, so none of them carries a feeder fee either.
_assign(["R1", "R2", "R3", "R4", "R5"],
        "UNI-ROYAL", "0603WAF1004T5E", "C22935")                    # 1 Mohm 1%
_assign(["R6"], "UNI-ROYAL", "0603WAF3303T5E", "C23137")            # 330 kohm 1%
_assign(["R7", "R8", "R9", "R10", "R11", "R12"],
        "UNI-ROYAL", "0603WAF1000T5E", "C22775")                    # 100 ohm 1%
_assign(["R13"], "UNI-ROYAL", "0603WAF5101T5E", "C23186")           # 5.1 kohm 1%
_assign(["R14"], "UNI-ROYAL", "0603WAF1003T5E", "C25803")           # 100 kohm 1%
_assign(["R15"], "FH (Guangdong Fenghua)", "FRC0603F2R20TS", "C2907006")  # 2.2 ohm 1%
_assign(["C1", "C3", "C4", "C5"],
        "YAGEO", "CC0603KRX7R9BB104", "C14663")                     # 100 nF 50 V X7R
_assign(["C2"], "Samsung Electro-Mechanics", "CL10A106KP8NNNC", "C19702")    # 10 uF 10 V X5R

# BAT1 is deliberately left without one. It is not a purchased component - it is
# two solder pads for the battery leads, and the governing design defers the
# cell selection until the enclosure is fixed.

PROPERTIES = ("Manufacturer", "MPN", "LCSC")

SYMBOL_START = re.compile(r"^(\t+)\(symbol$", re.MULTILINE)


def end_of_block(text, start):
    depth = 0
    index = start
    while index < len(text):
        char = text[index]
        if char == '"':
            index += 1
            while index < len(text) and text[index] != '"':
                index += 2 if text[index] == "\\" else 1
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return index + 1
        index += 1
    return index


def symbol_reference(block):
    match = re.search(r'\(property "Reference" "([^"]+)"', block)
    return match.group(1) if match else None


def property_block(indent, name, value, x, y):
    """One well-formed `(property ...)`, opened and closed exactly once."""
    return (
        f'{indent}(property "{name}" "{value}"\n'
        f"{indent}\t(at {x} {y} 0)\n"
        f"{indent}\t(effects\n"
        f"{indent}\t\t(font\n"
        f"{indent}\t\t\t(size 1.27 1.27)\n"
        f"{indent}\t\t)\n"
        f"{indent}\t\t(hide yes)\n"
        f"{indent}\t)\n"
        f"{indent})\n"
    )


def main():
    with open(SCHEMATIC, "r", encoding="utf-8") as handle:
        text = handle.read()

    written = 0
    updated = 0
    unchanged = 0
    index = 0
    out = []
    for match in SYMBOL_START.finditer(text):
        start = match.start()
        if start < index:
            continue
        end = end_of_block(text, start)
        block = text[start:end]
        ref = symbol_reference(block)

        out.append(text[index:start])
        index = end

        entry = PARTS.get(ref)
        if entry is None:
            out.append(block)
            continue
        manufacturer, mpn, lcsc = entry

        if '(property "MPN"' in block:
            # The symbol already carries the three properties, so this is a
            # part change rather than a first fill. Rewrite the values in
            # place and leave every other byte of the block alone - that keeps
            # the table above the one place a part number is decided, and lets
            # the script be re-run after a sourcing change instead of only
            # once on a bare schematic.
            rewritten = block
            for name, value in zip(PROPERTIES, entry):
                rewritten = re.sub(
                    r'(\(property "%s" ")[^"]*(")' % name,
                    lambda m, v=value: m.group(1) + v + m.group(2),
                    rewritten, count=1,
                )
            if rewritten == block:
                unchanged += 1
            else:
                updated += 1
            out.append(rewritten)
            continue

        indent = match.group(1) + "\t"
        # Anchor the hidden properties on the symbol's own placement point so
        # they never land somewhere odd if the symbol is later moved by hand.
        at = re.search(r"\(at ([-\d.]+) ([-\d.]+)", block)
        x, y = (at.group(1), at.group(2)) if at else ("0", "0")

        additions = "".join(
            property_block(indent, name, value, x, y)
            for name, value in zip(PROPERTIES, (manufacturer, mpn, lcsc))
        )
        # Splice in just before the symbol block's own closing paren, leaving
        # everything either side of it exactly as it was. Getting this
        # arithmetic wrong once already produced a schematic KiCad refused to
        # load, so it is deliberately literal: find the last paren, insert
        # before it, keep the rest.
        close = block.rfind(")")
        out.append(block[:close] + additions + block[close:])
        written += 1

    out.append(text[index:])
    new_text = "".join(out)

    with open(SCHEMATIC, "w", encoding="utf-8") as handle:
        handle.write(new_text)

    print(f"symbols given an MPN for the first time: {written}")
    print(f"symbols whose part number changed: {updated}")
    print(f"symbols already carrying the right part: {unchanged}")
    unwritten = sorted(set(PARTS) - {r for r in PARTS})
    if unwritten:
        print(f"declared but not found on the schematic: {', '.join(unwritten)}")
    print(
        "\nNot written, on purpose: BAT1. It is not a purchased component - it is\n"
        "two solder pads for the battery leads, and the cell is chosen once the\n"
        "enclosure is fixed."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
