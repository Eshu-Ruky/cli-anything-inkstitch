import sys, runpy
from cli_anything_inkstitch.embroidery import machine_import as mi
v=sys.argv.pop(1)
if 'noturn' in v: mi._split_at_turns=lambda rows,turns:[rows]
if 'nohalves' in v: mi._halves=lambda a,b: False
sys.argv[0]=__import__('os').path.dirname(__import__('os').path.abspath(__file__))+'/../P8-10c/regress.py'
runpy.run_path(sys.argv[0], run_name='__main__')
