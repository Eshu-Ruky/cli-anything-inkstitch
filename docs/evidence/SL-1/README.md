# SL-1: small lettering traced from a picture

`before_after.png`: "Rowing Club" from `docs/evidence/A-1/river_logo.png` at 100 mm wide (letters 6 mm
tall), drawn from the DST files the engine wrote. `artwork check` gives 2.9 before and 10.0 after.

    document import-image --image river_logo.png --width-mm 100 --project p.json
    tools shapes-to-satin --project p.json
    export file --format dst --out o.dst --project p.json

`plans_*.png`: planned columns of traced 6 mm text, before (top) and after (bottom): DejaVu Serif,
Liberation Serif Bold, Liberation Sans. A letter with only its grey outline is kept as a fill.
Still a fill after: the comma in Liberation Serif Bold.
