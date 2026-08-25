"""Build a JLCPCB order package: gerbers, drill, BOM and placement file.

    import fabrication
    fab = fabrication.Fab(project_dir, "table-display")
    fab.drc()
    names = fab.gerbers()
    rows, without = fab.bom()
    places = fab.cpl()

Plain Python, not KiCad's - this only drives kicad-cli and rewrites two CSV
headers, so it runs anywhere.

IT REFUSES TO BUILD A BOARD THAT DOES NOT PASS
DRC runs at error severity and a single error stops the build. Warnings do not:
a board carries the ones its developer has read and accepted.

COORDINATES
Gerbers, drill and placement all come out in the board's own absolute frame.
JLCPCB aligns the placement file to the board outline it reads from the gerbers,
and the three files agree with each other, which is what that alignment needs.

WHY IT IS HERE AND NOT IN A BOARD'S SCRIPTS
The base station wrote it first. Which layers to plot, which flags JLCPCB's CAM
wants, which four columns its BOM parser looks for, and the trap where exporting
a BOM saves the schematic back reformatted - none of that is about one board.
What a board keeps is its own ORDER.md: the things the files cannot say.
"""

import csv
import io
import os
import shutil
import subprocess
import sys
import zipfile

# Two copper layers, both masks, both silkscreens, and the outline. No paste:
# JLCPCB cuts its own stencil from the pad geometry and ignores a paste layer.
# No fab or courtyard layers - those are for people, and sending them invites
# somebody to plot them onto the board.
LAYERS = "F.Cu,B.Cu,F.Mask,B.Mask,F.SilkS,B.SilkS,Edge.Cuts"

DEFAULT_CLI = os.path.join(
    os.environ.get("LOCALAPPDATA", ""),
    "Programs", "KiCad", "10.0", "bin", "kicad-cli.exe")


def shared_comment(values):
    """One label for several rows that turned out to be the same part.

    The leading words the values agree on, which is usually the value itself:
    "1uF/25V FLYING" and "1uF/25V VGH" agree on "1uF/25V", and five 1 Mohm
    resistors that each name the gate they pull agree on "1 Mohm". When they
    agree on nothing - "100 nF / 50 V X7R (BAT)" against a bare "100nF" - the
    shortest one is the least wrong, because the extra words in the others are
    the part that does not apply to the whole group.
    """
    split = [v.split() for v in values]
    common = []
    for i in range(min(len(s) for s in split)):
        word = split[0][i]
        if any(s[i] != word for s in split):
            break
        common.append(word)
    return " ".join(common) if common else min(values, key=len)


def merge_by_part(rows):
    """One row per LCSC part number, which is what JLCPCB's uploader wants.

    WHY THIS IS NOT COSMETIC
    Two BOM rows carrying the same LCSC number make their tool report "Multiple
    lines in the BOM have been matched to the same part", and it does not just
    warn - it quotes every affected line at zero and sources none of them. On
    the table display that was 15 of 27 lines and most of the board, because the
    schematic's values carry what each part is FOR - "1uF/25V VGH", "1 Mohm Q1
    GATE PULL-UP" - so one capacitor became four rows and one resistor five.

    Those values are worth keeping; they are how the schematic explains itself.
    They just do not belong in the grouping key of a document whose subject is
    parts to buy. Rows with no LCSC number are never merged - an empty key is
    not a part - and stay exactly as they came.
    """
    merged, order = {}, []
    out = []
    for row in rows:
        code = (row.get("LCSC Part #") or "").strip()
        if not code:
            out.append(row)
            continue
        key = (code, row.get("Footprint", ""))
        if key not in merged:
            merged[key] = {"Comment": [row.get("Comment", "")],
                           "Designator": [row.get("Designator", "")],
                           "Footprint": row.get("Footprint", ""),
                           "LCSC Part #": code}
            order.append(key)
        else:
            merged[key]["Comment"].append(row.get("Comment", ""))
            merged[key]["Designator"].append(row.get("Designator", ""))
    for key in order:
        entry = merged[key]
        out.append({"Comment": shared_comment(entry["Comment"]),
                    "Designator": ",".join(entry["Designator"]),
                    "Footprint": entry["Footprint"],
                    "LCSC Part #": entry["LCSC Part #"]})
    return out


class Fab(object):
    def __init__(self, project, name, cli=None, layers=LAYERS):
        self.project = project
        self.name = name
        self.board = os.path.join(project, name + ".kicad_pcb")
        self.schematic = os.path.join(project, name + ".kicad_sch")
        self.out = os.path.join(project, "fabrication")
        self.gerber_dir = os.path.join(self.out, "gerbers")
        self.cli = cli or os.environ.get("KICAD_CLI") or DEFAULT_CLI
        self.layers = layers

    # --- plumbing ----------------------------------------------------------

    def run(self, args, what):
        print("  " + what)
        result = subprocess.run(args, capture_output=True, text=True)
        if result.returncode != 0:
            sys.stdout.write(result.stdout)
            sys.stderr.write(result.stderr)
            raise SystemExit("%s failed (exit %d)" % (what, result.returncode))
        return result.stdout

    def path(self, suffix):
        return os.path.join(self.out, "%s-%s" % (self.name, suffix))

    # --- steps -------------------------------------------------------------

    def drc(self):
        print("DRC, at error severity")
        report = os.path.join(self.out, "reports", "drc.txt")
        os.makedirs(os.path.dirname(report), exist_ok=True)
        result = subprocess.run(
            [self.cli, "pcb", "drc", "--severity-error", "--schematic-parity",
             "--exit-code-violations", "--output", report, self.board],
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

    def gerbers(self):
        print("gerbers and drill")
        if os.path.isdir(self.gerber_dir):
            shutil.rmtree(self.gerber_dir)
        os.makedirs(self.gerber_dir)
        self.run([self.cli, "pcb", "export", "gerbers",
                  "--output", self.gerber_dir + os.sep,
                  "--layers", self.layers,
                  # X2 attributes and netlist attributes confuse older CAM
                  # tools and JLCPCB's own guide asks for them off.
                  "--no-x2", "--no-netlist",
                  "--check-zones",
                  self.board], "gerbers")
        self.run([self.cli, "pcb", "export", "drill",
                  "--output", self.gerber_dir + os.sep,
                  "--format", "excellon", "--excellon-units", "mm",
                  "--drill-origin", "absolute",
                  # PTH and NPTH in one file. JLCPCB reads either; one file is
                  # one less thing to forget to include.
                  "--excellon-zeros-format", "decimal",
                  "--generate-map", "--map-format", "gerberx2",
                  self.board], "drill")

        archive = self.path("gerbers.zip")
        names = sorted(os.listdir(self.gerber_dir))
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
            for name in names:
                zf.write(os.path.join(self.gerber_dir, name), name)
        print("  %d files -> %s" % (len(names), os.path.basename(archive)))
        return names

    def bom(self):
        """The BOM, in the four columns JLCPCB's parser looks for.

        Exported from a COPY of the schematic. kicad-cli opens the file to read
        it and SAVES IT BACK on the way out, reformatted - it renames the root
        sheet and rewrites every embedded symbol, so a build step that only
        reads turns into a four-thousand line diff against what the schematic
        script produces, and the next person has no way to tell which side is
        right.
        """
        print("BOM")
        scratch = os.path.join(self.out, "_bom-scratch.kicad_sch")
        shutil.copy2(self.schematic, scratch)
        raw = os.path.join(self.out, "bom-raw.csv")
        self.run([self.cli, "sch", "export", "bom", "--output", raw,
                  "--fields", "Value,Reference,Footprint,LCSC",
                  "--labels", "Comment,Designator,Footprint,LCSC Part #",
                  "--group-by", "Value,Footprint,LCSC",
                  # Designators comma-separated and NEVER as a range: JLCPCB
                  # reads "C1-C4" as one designator called C1-C4 and the order
                  # comes back short three capacitors.
                  "--ref-delimiter", ",", "--ref-range-delimiter", "",
                  "--exclude-dnp",
                  scratch], "bom")
        os.remove(scratch)

        out = self.path("bom.csv")
        rows, without = [], []
        with io.open(raw, encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                if not row.get("Designator"):
                    continue
                if not (row.get("LCSC Part #") or "").strip():
                    without.append(row["Designator"])
                rows.append(row)
        rows = merge_by_part(rows)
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

    def cpl(self):
        """The placement file, in JLCPCB's five columns."""
        print("placement (CPL)")
        raw = os.path.join(self.out, "cpl-raw.csv")
        self.run([self.cli, "pcb", "export", "pos", "--output", raw,
                  "--format", "csv", "--units", "mm", "--side", "both",
                  "--exclude-dnp",
                  self.board], "pos")

        out = self.path("cpl.csv")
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

    def schematic_pdf(self):
        out = self.path("schematic.pdf")
        self.run([self.cli, "sch", "export", "pdf", "--output", out,
                  self.schematic], "schematic pdf")
        return out

    def write_order(self, text):
        path = os.path.join(self.out, "ORDER.md")
        with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        print("  -> %s" % os.path.basename(path))
        return path
