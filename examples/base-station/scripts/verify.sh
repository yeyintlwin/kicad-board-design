#!/bin/sh
# ERC / DRC / schematic-parity gate for the base station carrier board.
#
# POSIX sh, so it runs under Git Bash on Windows and under a normal shell
# elsewhere. Override KICAD_CLI if your KiCad lives somewhere else:
#     KICAD_CLI=/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli scripts/verify.sh
set -eu

KICAD_CLI=${KICAD_CLI:-"$LOCALAPPDATA/Programs/KiCad/10.0/bin/kicad-cli.exe"}
if [ ! -x "$KICAD_CLI" ] && ! command -v "$KICAD_CLI" >/dev/null 2>&1; then
	echo "kicad-cli not found at: $KICAD_CLI" >&2
	echo "set KICAD_CLI to your kicad-cli path" >&2
	exit 2
fi

PROJECT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
REPORTS="$PROJECT_DIR/fabrication/reports"
mkdir -p "$REPORTS"

echo "== ERC =="
"$KICAD_CLI" sch erc \
	--severity-all --exit-code-violations \
	--output "$REPORTS/erc.txt" \
	"$PROJECT_DIR/base-station.kicad_sch"

echo "== DRC (refills zones and saves the board) =="
"$KICAD_CLI" pcb drc \
	--severity-all --schematic-parity --refill-zones --save-board --exit-code-violations \
	--output "$REPORTS/drc.txt" \
	"$PROJECT_DIR/base-station.kicad_pcb"

echo "== clean =="
