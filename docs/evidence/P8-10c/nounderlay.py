"""Sew each truth source with every satin's underlay off -> gt_nu/<dir>/<name>.dst, and the truth for it."""
import sys, glob, os, subprocess
from lxml import etree
from cli_anything_inkstitch.binary import discover, run_extension_full
B=discover()
NS='{http://inkstitch.org/namespace}'
for svg in sorted(glob.glob('/tmp/p810c/gt/*/*.svg')):
    d='/tmp/p810c/gt_nu/'+svg.split('/gt/')[1].split('/')[0]; os.makedirs(d,exist_ok=True)
    t=etree.parse(svg)
    for el in t.iter('{http://www.w3.org/2000/svg}path'):
        if el.get(NS+'satin_column')=='True':
            for u in ('contour_underlay','center_walk_underlay','zigzag_underlay'):
                el.set(NS+u,'False')
    out=d+'/'+os.path.basename(svg); t.write(out)
    data,err=run_extension_full(B,'output',out,args={'format':'dst'},capture_stdout=True)
    open(out[:-4]+'.dst','wb').write(data)
    subprocess.run([sys.executable,''+__import__('os').path.dirname(__import__('os').path.abspath(__file__))+'/truth.py',out,out[:-4]+'.truth.json'],check=True,capture_output=True)
    print(out,flush=True)
