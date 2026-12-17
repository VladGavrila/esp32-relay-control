#!/bin/zsh
# Regenerate everything and export JLCPCB fab files. Run from anywhere.
set -e
cd "$(dirname "$0")/.."
K=/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli
PY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3
N=relay_control_board_8relay
$PY scripts/gen_sch.py
$PY scripts/gen_pcb.py --route 2>&1 | grep -v assert
$PY scripts/gen_bom.py
mkdir -p output
$K sch erc --severity-error --exit-code-violations -o output/erc_report.rpt $N.kicad_sch
$K pcb drc --schematic-parity --severity-error --exit-code-violations -o output/drc_report.rpt $N.kicad_pcb
G=output/gerbers_jlcpcb
rm -rf $G && mkdir -p $G
$K pcb export gerbers -o $G -l F.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts \
  --subtract-soldermask --no-x2 --no-netlist $N.kicad_pcb
$K pcb export drill -o $G/ --format excellon --excellon-units mm --excellon-separate-th \
  --generate-map --map-format gerberx2 $N.kicad_pcb
rm -f output/${N}_gerbers_jlcpcb.zip
(cd $G && zip -q ../${N}_gerbers_jlcpcb.zip *)
$K sch export pdf -o output/${N}_schematic.pdf $N.kicad_sch
$K pcb render --side top --quality high -w 1600 -h 1600 -o output/pcb_layout_top.png $N.kicad_pcb
$K pcb render --side bottom --quality high -w 1600 -h 1600 -o output/pcb_layout_bottom.png $N.kicad_pcb
$K pcb render --rotate '-40,0,25' --perspective --quality high -w 1800 -h 1200 -o output/pcb_3d_angled.png $N.kicad_pcb
echo done
