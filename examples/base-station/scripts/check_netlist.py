"""Prove the generated schematic's netlist is the one make_schematic.py declares.

ERC passing only means nothing contradicts itself. This checks the stronger
thing: that every pin KiCad resolved onto a net is the pin the NETS table asked
for, and that no pin acquired a net it was never given. A label typo, a pin that
landed off grid, or a stub drawn in the wrong direction all show up here and
nowhere else.

    python hardware/base-station/scripts/check_netlist.py

Exits non-zero on any difference, so it can gate a commit.
"""

import io
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
SCHEMATIC = os.path.join(PROJECT, "base-station.kicad_sch")

sys.path.insert(0, HERE)
import make_schematic  # noqa: E402  - sibling module, not a package

KICAD_CLI = os.environ.get(
    "KICAD_CLI",
    os.path.join(os.environ.get("LOCALAPPDATA", ""),
                 "Programs", "KiCad", "10.0", "bin", "kicad-cli.exe"))


def export_netlist():
    handle, path = tempfile.mkstemp(suffix=".net", prefix="base-station-")
    os.close(handle)
    result = subprocess.run(
        [KICAD_CLI, "sch", "export", "netlist", "--format", "kicadsexpr",
         "--output", path, SCHEMATIC],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if result.returncode:
        raise SystemExit(result.stdout.decode("utf-8", "replace"))
    with io.open(path, encoding="utf-8") as stream:
        text = stream.read()
    os.unlink(path)
    return text


def actual_pins(text):
    """{"REF.PIN": netname} for every node KiCad resolved."""
    found = {}
    for block in re.split(r"\n\t\t\(net\b", text)[1:]:
        name = re.search(r'\(name "([^"]*)"\)', block)
        if not name:
            continue
        # KiCad prefixes a local label's net with the sheet path, "/" for root.
        net = name.group(1).lstrip("/")
        for node in re.finditer(r'\(ref "([^"]+)"\)\s*\(pin "([^"]+)"\)', block):
            found["%s.%s" % node.groups()] = net
    return found


def main():
    # Power flags carry no netlist node of their own - they exist only to tell
    # ERC a net is driven - so they are not part of what can be checked here.
    wanted = {key: net for key, net in make_schematic.NETS.items()
              if not key.startswith("#")}
    got = actual_pins(export_netlist())

    # KiCad names an unconnected pin after itself; those are the no-connects.
    real = {key: net for key, net in got.items()
            if not net.startswith("unconnected-")}
    open_pins = {key for key, net in got.items() if net.startswith("unconnected-")}

    problems = []

    for key in sorted(wanted):
        if key not in real:
            problems.append("%-12s declared %-12s but KiCad left it OPEN"
                            % (key, wanted[key]))
        elif real[key] != wanted[key]:
            problems.append("%-12s declared %-12s but KiCad resolved %s"
                            % (key, wanted[key], real[key]))

    for key in sorted(set(real) - set(wanted)):
        problems.append("%-12s was never declared but sits on %s" % (key, real[key]))

    for key in sorted(set(make_schematic.NO_CONNECT) - open_pins):
        if key in real:
            problems.append("%-12s is marked no-connect but sits on %s"
                            % (key, real[key]))

    members = {}
    for key, net in sorted(real.items()):
        members.setdefault(net, []).append(key)

    print("%-14s %s" % ("net", "pins"))
    print("-" * 78)
    for net in sorted(members):
        pins = members[net]
        print("%-14s %2d  %s" % (net, len(pins), " ".join(pins)))
    print()
    print("declared %d pin connections across %d nets"
          % (len(wanted), len(set(wanted.values()))))
    print("resolved %d pin connections across %d nets" % (len(real), len(members)))
    print("open pins %d, declared no-connects %d"
          % (len(open_pins), len(make_schematic.NO_CONNECT)))
    print()

    if problems:
        print("MISMATCHES (%d):" % len(problems))
        for line in problems:
            print("  " + line)
        return 1

    print("netlist matches the declaration exactly")
    return 0


if __name__ == "__main__":
    sys.exit(main())
