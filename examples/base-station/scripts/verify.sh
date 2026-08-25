#!/bin/sh
# ERC / DRC / schematic-parity gate for the base station carrier board.
#
# POSIX sh, so it runs under Git Bash on Windows and under a normal shell
# elsewhere. Override KICAD_CLI if your KiCad lives somewhere else:
#     KICAD_CLI=/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli scripts/verify.sh
#
# WHAT A NON-ZERO EXIT MEANS
# --severity-all and --exit-code-violations together make kicad-cli return
# non-zero on WARNINGS as well as on errors, so `== clean ==` prints only when
# there are neither. A non-zero exit means go and read the report; it does not
# mean the board is broken. Both reports land in fabrication/reports/, as
# erc.txt and drc.txt.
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

# WHY THIS EXISTS AT ALL
# kicad-cli --save-board writes the board back using the platform's line
# endings, so on Windows it returns every one of the board's ~21,000 lines as
# CRLF. .gitattributes pins *.kicad_pcb to eol=lf, and that is not a cosmetic
# preference: zones.py strip_blocks() looks for the literal needle "\n\t(" plus
# the tag, and in a CRLF file the byte before every tab is \r, so the needle is
# never found. Nothing raises. The strip reports that it removed 0 blocks, exits
# 0, and leaves every track and via in place while the caller carries on
# believing the board was cleared. Six scripts in this repo read the board as
# raw text rather than through pcbnew, so a silent no-op is the failure mode to
# design against - not an error anyone would see.
#
# THE MECHANISM, AND THE THREE OBVIOUS CHOICES THAT ARE WRONG
#   * `sed -i` is spelled -i on GNU and needs -i '' on BSD and macOS. There is
#     no spelling that works on both, so the edit goes through a temp file and
#     an atomic mv instead. The temp lives in $REPORTS, which is on the same
#     filesystem as the board (so the rename really is atomic) and inside
#     gitignored fabrication/ (so a crash cannot leave a tracked stray behind).
#   * `\r` inside a sed pattern is a GNU extension. BSD sed reads it as a plain
#     "r" and would quietly strip a trailing letter r from the file. The CR is
#     therefore built with printf and interpolated, which every POSIX sed
#     handles identically.
#   * `tr -d '\r'` would also delete a lone CR sitting inside a quoted string,
#     which is a legitimate thing for a board file to contain. sed reads one
#     line at a time, so anchoring to $ removes a CR only where it directly
#     precedes the newline - a CRLF ending, and nothing else.
#
# cmp decides whether the file is replaced at all, so where there was never any
# CRLF - Linux, macOS - the board is left completely untouched, timestamp
# included, and this costs one read.
normalise_to_lf() {
	nlf_board=$1
	nlf_cr=$(printf '\r')
	nlf_tmp="$REPORTS/lf-normalise.tmp"
	sed "s/${nlf_cr}\$//" "$nlf_board" > "$nlf_tmp"
	if cmp -s "$nlf_tmp" "$nlf_board"; then
		rm -f "$nlf_tmp"
	else
		mv "$nlf_tmp" "$nlf_board"
		echo "put the board back to LF (kicad-cli had written it CRLF)"
	fi
}

echo "== ERC =="
"$KICAD_CLI" sch erc \
	--severity-all --exit-code-violations \
	--output "$REPORTS/erc.txt" \
	"$PROJECT_DIR/base-station.kicad_sch"

echo "== DRC (refills zones and saves the board) =="
# The status is caught rather than left fatal. --exit-code-violations turns a
# violation into a non-zero exit and `set -e` would end the script on the spot -
# after the board has been written, but before it has been put back to LF. The
# board is saved whether or not violations were found, so the normalisation has
# to happen either way; the exit code is re-raised below, once the file is safe.
drc_status=0
"$KICAD_CLI" pcb drc \
	--severity-all --schematic-parity --refill-zones --save-board --exit-code-violations \
	--output "$REPORTS/drc.txt" \
	"$PROJECT_DIR/base-station.kicad_pcb" || drc_status=$?

normalise_to_lf "$PROJECT_DIR/base-station.kicad_pcb"

[ "$drc_status" -eq 0 ] || exit "$drc_status"

echo "== clean =="
