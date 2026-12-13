#!/usr/bin/env bash
# Build a Python that runs Ink/Stitch from source, for the stitch trace
# (preview trims, export stitch-map; P9-2g/h). The frozen binary cannot say
# which element a stitch came from; the source run can (engine_trace.py).
#
#   scripts/setup_engine_source.sh [VENV_DIR]      # default ~/.local/opt/inkstitch-src-venv
#   export INKSTITCH_SRC_PYTHON=VENV_DIR/bin/python
#   export INKSTITCH_SRC=/path/to/inkstitch        # a v3.3.0 checkout (this repo's ./inkstitch works)
#
# wxPython is not installed: warm_worker.py falls back to a headless stand-in
# (src/cli_anything_inkstitch/_headless/wx), since Ink/Stitch imports its GUI at load.
# inkex is installed without its dependencies: its pip metadata pulls PyGObject,
# which needs system GTK headers and nothing on the export path uses it.
set -euo pipefail
VENV="${1:-$HOME/.local/opt/inkstitch-src-venv}"
python3 -m venv "$VENV"
"$VENV/bin/pip" install -q --upgrade pip
"$VENV/bin/pip" install -q --no-deps "inkex==1.4.*"
# Ink/Stitch 3.3.0 requirements.txt, minus the GUI (wxPython) and dev tools;
# plus inkex's own runtime needs (cssselect, pyparsing, tinycss2, scour, packaging)
"$VENV/bin/pip" install -q pystitch shapely networkx "lxml<6" "numpy==2.2.6" platformdirs \
    jinja2 tomli colormath2 fonttools trimesh diskcache flask Pillow \
    cssselect pyparsing tinycss2 "scour<0.39" packaging
echo "INKSTITCH_SRC_PYTHON=$VENV/bin/python"
