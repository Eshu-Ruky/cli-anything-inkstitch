"""regress.py with P8-10c rules switched off: python v2.py VARIANT [FILTER...]
VARIANT holds any of noC (underlay connector kept), noJ (no travel split),
oldE (end rows 1.6x + 0.3 mm); 'all' keeps every rule. Writes v_<VARIANT>.json."""
import sys, os, runpy
from cli_anything_inkstitch.embroidery import machine_import as mi
v = sys.argv[1]
if 'noJ' in v: mi.BREAK_STEP_SPACINGS = 1e9
if 'oldE' in v: mi.END_ROW_MAX_RATIO = 1.6; mi.END_ROW_SLACK_MM = 0.3
if 'noC' in v: mi._drop_underlay_connector = lambda h, e: False
sys.argv = ['regress.py', '/tmp/p810c/v_' + v + '.json'] + sys.argv[2:]
runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'regress.py'), run_name='__main__')
