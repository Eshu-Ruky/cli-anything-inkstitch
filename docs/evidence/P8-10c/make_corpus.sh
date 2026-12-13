#!/bin/sh
# P8-10c ground truth: regenerate font batch output (byte-identical DSTs plus
# the source SVGs) and the five reference designs, then label every stitch by
# element (truth.py). Work dir /tmp/p810c. Run from the repo root.
set -e
W=/tmp/p810c; H=docs/evidence/P8-10c
mkdir -p $W/gt/ref
printf "BO\nJo Ann\nMcKenzie\nALEXANDER\nChristopher\nQUICK BROWN\nFOX JUMPS\nVELVETY WHIZ\n" > $W/names.txt
printf "ALEXANDER\nQUICK BROWN\nVelvety whiz\n" > $W/names2.txt
python -m cli_anything_inkstitch --json font batch --font barstitch_bold --names $W/names.txt \
  --out-dir $W/gt/bar --max-width-mm 100 --max-height-mm 20 --formats dst,svg > /dev/null
for f in dejavufont excalibur_KOR; do
  python -m cli_anything_inkstitch --json font batch --font $f --names $W/names2.txt \
    --out-dir $W/gt/$f --max-width-mm 100 --max-height-mm 20 --formats dst,svg > /dev/null
done
for n in cap_logo small_lettering tight_curves wide_shape round_patch; do
  cp tests/fixtures/reference/$n.svg docs/evidence/baseline/$n/$n.dst $W/gt/ref/
done
for s in $W/gt/*/*.svg; do python $H/truth.py $s ${s%.svg}.truth.json; done
python $H/nounderlay.py      # same sources, satin underlay off -> $W/gt_nu
