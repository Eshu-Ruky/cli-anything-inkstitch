#!/bin/bash
# P9-2a control: the engine translates troubleshoot problem names by locale
# (lib/i18n.py get_languages reads LANGUAGE/LC_ALL/LC_MESSAGES/LANG;
# lib/elements/fill_stitch.py SmallFillWarning name = _("Small Fill")),
# and validate.py AUTO_FIX_NAMES matches the English names.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
B=$(python -c "from cli_anything_inkstitch.binary import discover; print(discover())")
for L in "" de_DE:de fr_FR:fr; do
  out=$(mktemp --suffix=.svg)
  LANGUAGE=$L INKSTITCH_OFFLINE_SCRIPT=true "$B" --extension=troubleshoot "$here/locale_control.svg" </dev/null 2>/dev/null > "$out"
  python - "$out" "${L:-default}" <<'PY'
import sys
from cli_anything_inkstitch.svg.validation import parse_validation_layer
from cli_anything_inkstitch.commands.validate import AUTO_FIX_NAMES
p = parse_validation_layer(open(sys.argv[1], "rb").read())
print(sys.argv[2], [(i["name"], i["name"] in AUTO_FIX_NAMES) for i in p["issues"]])
PY
  rm -f "$out"
done
