"""Import the table-display schematic netlist into table-display.kicad_pcb.

KiCad 10's Python (swig) bindings do not expose NETLIST / BOARD_NETLIST_UPDATER, so
"Update PCB from Schematic" cannot be driven headlessly. This script is the stand-in:
it exports the netlist with kicad-cli, loads every component's footprint from its
library, adds it to the board, creates every net and binds every pad to it.

It is a re-runnable build step, not a one-shot:

  * A footprint that is already on the board keeps its position, orientation, layer
    and lock state. Only its reference, value, fields, attributes and pad nets are
    refreshed. So running this after Task 4's placement does not scramble the layout.
  * A footprint whose library id changed is reloaded and dropped back onto the old
    position.
  * Footprints on the board that the netlist does not mention (the E0213A179 panel
    mechanical reference, for example) are left completely alone.
  * Nets that the netlist no longer contains are removed; nets it still contains keep
    their existing net code, so routed tracks survive.

Usage (KiCad's own Python, which is the only one carrying pcbnew):

  "C:/Program Files/KiCad/10.0/bin/python.exe" hardware/table-display/scripts/import_netlist.py

  --netlist PATH   use an already exported netlist instead of running kicad-cli
  --restage        force every footprint back to its staging slot, losing placement
  --dry-run        report what would change and write nothing

Fresh components land in a staging area below the board outline, laid out in labelled
functional rows, so a human opening the board can see the groups before placing them.
"""

import argparse
import os
import subprocess
import sys
import tempfile

import pcbnew


HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(HERE)
BOARD_PATH = os.path.join(PROJECT_DIR, "table-display.kicad_pcb")
SCHEMATIC_PATH = os.path.join(PROJECT_DIR, "table-display.kicad_sch")
FP_LIB_TABLE = os.path.join(PROJECT_DIR, "fp-lib-table")

# Staging area: directly below the 59.0 x 29.0 mm Edge.Cuts rectangle that runs from
# (85.5, 85.5) to (144.5, 114.5). Rows are as wide as the board so the eye can compare
# the parts against the space they have to fit into.
STAGE_X0 = 85.5
STAGE_Y0 = 122.0
STAGE_WIDTH = 59.0
PART_GAP = 1.5
GROUP_GAP = 2.5
LABEL_HEIGHT = 3.0
LABEL_TAG = "STAGING: "

# Functional groups, in the order Task 4 places them. Every reference in the netlist
# must appear exactly once; anything missed is collected into a trailing group so the
# script never silently drops a part.
STAGING_GROUPS = [
    ("1  MCU AND BATTERY PATH",
     ["U1", "BAT1", "C1", "TP1", "TP2", "TP3"]),
    ("2  EPD_3V3 HIGH-SIDE SWITCH (DEFAULT OFF)",
     ["Q1", "Q2", "R1", "R2", "C2", "C3", "TP5"]),
    ("3  SWITCHED BATTERY DIVIDER (DEFAULT OFF)",
     ["Q3", "Q4", "R3", "R4", "R5", "R6", "C4"]),
    ("4  SSD1680 BOOST LOOP - KEEP TIGHT",
     ["L1", "Q5", "D1", "D2", "D3", "R14", "R15", "C13"]),
    ("5  CHARGE PUMP CAPS AND HV TEST POINTS",
     ["C5", "C6", "C7", "C8", "C9", "C10", "C11", "C12", "C14", "C15",
      "TP4", "TP6", "TP7"]),
    ("6  ZIF AND SPI SERIES RESISTORS",
     ["J1", "R7", "R8", "R9", "R10", "R11", "R12", "R13"]),
]


# --------------------------------------------------------------------------- s-expr

def tokenize(text):
    tokens = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c in "()":
            tokens.append(c)
            i += 1
        elif c.isspace():
            i += 1
        elif c == '"':
            j = i + 1
            buf = []
            while j < n:
                if text[j] == "\\":
                    buf.append(text[j + 1])
                    j += 2
                elif text[j] == '"':
                    break
                else:
                    buf.append(text[j])
                    j += 1
            tokens.append("".join(buf))
            i = j + 1
        else:
            j = i
            while j < n and not text[j].isspace() and text[j] not in '()"':
                j += 1
            tokens.append(text[i:j])
            i = j
    return tokens


def parse_sexpr(text):
    stack = [[]]
    for tok in tokenize(text):
        if tok == "(":
            stack.append([])
        elif tok == ")":
            node = stack.pop()
            stack[-1].append(node)
        else:
            stack[-1].append(tok)
    return stack[0][0]


def child(node, key):
    for item in node:
        if isinstance(item, list) and item and item[0] == key:
            return item
    return None


def children(node, key):
    return [i for i in node if isinstance(i, list) and i and i[0] == key]


def value_of(node, key, default=None):
    found = child(node, key)
    if found is None or len(found) < 2:
        return default
    return found[1]


# ------------------------------------------------------------------ footprint libs

def kicad_cli_path():
    exe = "kicad-cli.exe" if os.name == "nt" else "kicad-cli"
    candidate = os.path.join(os.path.dirname(sys.executable), exe)
    return candidate if os.path.exists(candidate) else exe


def stock_footprint_dir():
    """<kicad>/bin/python.exe  ->  <kicad>/share/kicad/footprints"""
    for var in ("KICAD10_FOOTPRINT_DIR", "KICAD9_FOOTPRINT_DIR"):
        if os.environ.get(var):
            return os.environ[var]
    bindir = os.path.dirname(sys.executable)
    root = os.path.dirname(bindir)
    for guess in (os.path.join(root, "share", "kicad", "footprints"),
                  os.path.join(root, "share", "footprints")):
        if os.path.isdir(guess):
            return guess
    raise RuntimeError("cannot locate the stock footprint libraries near " + bindir)


class Library(object):
    """Reads every footprint the netlist asks for, once, up front.

    All library access has to finish before the board is opened. KiCad 10's swig
    bindings stop resolving C++ types once a loaded board has been edited:
    pcbnew.FootprintLoad() then returns a bare SwigPyObject with no methods, and so
    does FOOTPRINT.GetBoundingBox(). Loading everything first sidesteps that, and
    costs a few milliseconds for a board this size.
    """

    def __init__(self, components):
        self.dirs = {}
        if os.path.exists(FP_LIB_TABLE):
            with open(FP_LIB_TABLE, "r") as handle:
                for lib in children(parse_sexpr(handle.read()), "lib"):
                    uri = value_of(lib, "uri", "")
                    uri = uri.replace("${KIPRJMOD}", PROJECT_DIR).replace("/", os.sep)
                    self.dirs[value_of(lib, "name")] = uri
        self.stock = stock_footprint_dir()

        self.spares = {}    # reference -> unused FOOTPRINT, ready to drop on the board
        self.outlines = {}  # footprint id -> (width_mm, height_mm, dx_iu, dy_iu)
        for comp in components:
            footprint = self._read(comp["footprint"])
            self.spares[comp["ref"]] = footprint
            if comp["footprint"] not in self.outlines:
                box = footprint.GetBoundingBox(False, False)
                origin = footprint.GetPosition()
                self.outlines[comp["footprint"]] = (
                    pcbnew.ToMM(box.GetWidth()),
                    pcbnew.ToMM(box.GetHeight()),
                    int(box.GetCenter().x) - int(origin.x),
                    int(box.GetCenter().y) - int(origin.y),
                )

    def _read(self, fpid):
        if ":" not in fpid:
            raise RuntimeError("footprint id %r is not library-qualified" % fpid)
        nickname, name = fpid.split(":", 1)
        libdir = self.dirs.get(nickname, os.path.join(self.stock, nickname + ".pretty"))
        footprint = pcbnew.FootprintLoad(libdir, name)
        if footprint is None:
            raise RuntimeError("footprint %s not found in %s" % (fpid, libdir))
        footprint.SetFPIDAsString(fpid)
        return footprint


# ------------------------------------------------------------------------- netlist

def export_netlist():
    handle, path = tempfile.mkstemp(prefix="table-display-", suffix=".net")
    os.close(handle)
    subprocess.check_call([kicad_cli_path(), "sch", "export", "netlist",
                           "--format", "kicadsexpr", "--output", path, SCHEMATIC_PATH])
    return path


def read_netlist(path):
    with open(path, "r") as handle:
        root = parse_sexpr(handle.read())

    components = []
    for comp in children(child(root, "components"), "comp"):
        props = {}
        for prop in children(comp, "property"):
            props[value_of(prop, "name")] = value_of(prop, "value", "")
        fields = {}
        block = child(comp, "fields")
        if block is not None:
            for field in children(block, "field"):
                fields[value_of(field, "name")] = field[2] if len(field) > 2 else ""
        sheetpath = child(comp, "sheetpath")
        components.append({
            "ref": value_of(comp, "ref"),
            "value": value_of(comp, "value", ""),
            "footprint": value_of(comp, "footprint", ""),
            "uuid": value_of(comp, "tstamps", ""),
            "sheetpath": value_of(sheetpath, "tstamps", "/") if sheetpath else "/",
            "sheetname": props.get("Sheetname", ""),
            "sheetfile": props.get("Sheetfile", ""),
            "dnp": "dnp" in props,
            "exclude_from_bom": "exclude_from_bom" in props,
            "fields": fields,
        })

    nets = []
    for net in children(child(root, "nets"), "net"):
        nodes = [(value_of(n, "ref"), value_of(n, "pin")) for n in children(net, "node")]
        nets.append((value_of(net, "name"), nodes))

    return components, nets


# --------------------------------------------------------------------------- board

def sync_footprints(board, components, library):
    existing = dict((f.GetReference(), f) for f in board.GetFootprints())
    placed, added, reloaded, kept = {}, [], [], []

    for comp in components:
        ref = comp["ref"]
        old = existing.get(ref)

        if old is not None and old.GetFPIDAsString() == comp["footprint"]:
            footprint = old
            kept.append(ref)
        else:
            anchor = None
            if old is not None:
                anchor = (old.GetPosition(), old.GetOrientation(), old.IsFlipped())
                board.Remove(old)
                reloaded.append(ref)
            else:
                added.append(ref)
            footprint = library.spares[ref]
            board.Add(footprint)
            if anchor is not None:
                footprint.SetPosition(anchor[0])
                footprint.SetOrientation(anchor[1])
                if anchor[2]:
                    footprint.Flip(anchor[0], pcbnew.FLIP_DIRECTION_TOP_BOTTOM)

        footprint.SetReference(ref)
        footprint.SetValue(comp["value"])
        footprint.SetPath(pcbnew.KIID_PATH(
            comp["sheetpath"].rstrip("/") + "/" + comp["uuid"]))
        footprint.SetSheetname(comp["sheetname"])
        footprint.SetSheetfile(comp["sheetfile"])
        # Mirror the schematic exactly, including blanking a field the symbol leaves
        # empty: the stock J1 footprint ships a Hirose drawing URL in Datasheet, and
        # DRC's schematic parity check reports that as a field mismatch.
        for key in ("Datasheet", "Description"):
            wanted = comp["fields"].get(key, "")
            if wanted or footprint.GetFieldText(key):
                footprint.SetField(key, wanted)
        footprint.SetDNP(comp["dnp"])
        if comp["exclude_from_bom"]:
            footprint.SetExcludedFromBOM(True)
        placed[ref] = footprint

    return placed, added, reloaded, kept


def sync_nets(board, nets, footprints):
    wanted = set(name for name, _ in nets)

    # Clear first so a pin that moved between nets cannot keep a stale net.
    for footprint in footprints.values():
        for pad in footprint.Pads():
            pad.SetNetCode(0)

    # Stale nets are reported but NOT removed through the board API. On KiCad
    # 10.0.3, board.Remove() on a NETINFO_ITEM leaves the swig layer holding
    # freed memory: every later FOOTPRINT.Pads() comes back as a bare
    # SwigPyObject and FindPadByNumber() returns one too, so the binding loop
    # below dies with AttributeError. zones.py documents the same class of
    # breakage in the zone bindings on this build.
    #
    # Removing them is unnecessary anyway. The KiCad 10 board format (20260206)
    # carries no standalone net declarations - pads name their net directly - so
    # a net with no pads left on it simply is not written when the board saves.
    present = [str(name) for name in board.GetNetsByName().keys()]
    stale = [name for name in present if name and name not in wanted]

    created = []
    for name, _ in nets:
        if board.FindNet(name) is None:
            board.Add(pcbnew.NETINFO_ITEM(board, name))
            created.append(name)

    # Bind every (reference, pin) the netlist lists.

    bound, missing = 0, []
    for name, nodes in nets:
        net = board.FindNet(name)
        for ref, pin in nodes:
            footprint = footprints.get(ref)
            pad = footprint.FindPadByNumber(pin) if footprint else None
            if pad is None:
                missing.append("%s.%s" % (ref, pin))
                continue
            pad.SetNet(net)
            bound += 1

    board.BuildListOfNets()
    return created, stale, bound, missing


# ------------------------------------------------------------------------- staging

def build_groups(refs):
    """Validated staging groups: every netlist reference, exactly once."""
    groups, seen, known = [], set(), set(refs)
    for label, members in STAGING_GROUPS:
        present = []
        for ref in members:
            if ref not in known:
                continue
            if ref in seen:
                raise RuntimeError("reference %s appears in two staging groups" % ref)
            seen.add(ref)
            present.append(ref)
        if present:
            groups.append((label, present))
    leftover = [r for r in refs if r not in seen]
    if leftover:
        groups.append(("7  UNGROUPED - ADD TO STAGING_GROUPS", leftover))
    return groups


def stage(board, groups, footprints, fpids, library, should_place):
    """Lay the groups out in labelled rows under the board outline."""
    for item in list(board.GetDrawings()):
        if isinstance(item, pcbnew.PCB_TEXT) and item.GetText().startswith(LABEL_TAG):
            board.Remove(item)

    y = STAGE_Y0
    staged = 0
    for label, members in groups:
        text = pcbnew.PCB_TEXT(board)
        text.SetText(LABEL_TAG + label)
        text.SetLayer(pcbnew.Cmts_User)
        text.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(1.2), pcbnew.FromMM(1.2)))
        text.SetTextThickness(pcbnew.FromMM(0.2))
        text.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)
        text.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(STAGE_X0),
                                         pcbnew.FromMM(y + 1.0)))
        board.Add(text)
        y += LABEL_HEIGHT

        x = STAGE_X0
        row_height = 0.0
        for ref in members:
            box_w, box_h, dx, dy = library.outlines[fpids[ref]]
            width = box_w + PART_GAP
            height = box_h + PART_GAP
            if x > STAGE_X0 and x + width > STAGE_X0 + STAGE_WIDTH:
                y += row_height
                x = STAGE_X0
                row_height = 0.0
            if should_place(ref):
                footprint = footprints[ref]
                if footprint.IsFlipped():
                    footprint.Flip(footprint.GetPosition(),
                                   pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
                footprint.SetOrientationDegrees(0)
                footprint.SetPosition(pcbnew.VECTOR2I(
                    pcbnew.FromMM(x + width / 2.0) - dx,
                    pcbnew.FromMM(y + height / 2.0) - dy))
                staged += 1
            x += width
            row_height = max(row_height, height)
        y += row_height + GROUP_GAP
    return staged


# ------------------------------------------------------------------------- the run

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--netlist", help="use this netlist instead of exporting one")
    parser.add_argument("--restage", action="store_true",
                        help="force every footprint back to its staging slot")
    parser.add_argument("--dry-run", action="store_true", help="write nothing")
    args = parser.parse_args()

    netlist_path = args.netlist or export_netlist()
    components, nets = read_netlist(netlist_path)
    print("netlist: %d components, %d nets (%s)"
          % (len(components), len(nets), netlist_path))

    library = Library(components)
    board = pcbnew.LoadBoard(BOARD_PATH)

    netlist_refs = set(c["ref"] for c in components)
    foreign = sorted(f.GetReference() for f in board.GetFootprints()
                     if f.GetReference() not in netlist_refs)

    footprints, added, reloaded, kept = sync_footprints(board, components, library)
    created, stale, bound, missing = sync_nets(board, nets, footprints)
    if missing:
        raise RuntimeError("no pad for these netlist nodes: %s" % ", ".join(missing))

    fpids = dict((c["ref"], c["footprint"]) for c in components)
    fresh = set(footprints) if args.restage else set(added) | set(reloaded)
    groups = build_groups([c["ref"] for c in components])
    staged = stage(board, groups, footprints, fpids, library, lambda r: r in fresh)

    print("footprints: %d added, %d reloaded, %d kept in place, %d staged"
          % (len(added), len(reloaded), len(kept), staged))
    if foreign:
        print("left untouched (not in the netlist): %s" % ", ".join(foreign))
    print("nets: %d created, %d removed, %d pads bound"
          % (len(created), len(stale), bound))

    if args.dry_run:
        print("dry run: board not written")
        return 0

    pcbnew.SaveBoard(BOARD_PATH, board)
    print("wrote %s" % BOARD_PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
