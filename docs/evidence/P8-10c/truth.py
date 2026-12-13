"""P8-10b. python truth.py SOURCE.svg OUT.json

Ground truth for ALEXANDER: sew the source SVG with a distinct colour per
element (one colour block per element), once as is and once without the
satins' contour underlay. Labels: element id, kind (run|satin), and for satin
blocks which stitches are underlay (present only in the first sewing)."""
import sys, json, re, tempfile, io
from lxml import etree
import pyembroidery as pe
from cli_anything_inkstitch.binary import discover, run_extension_full
B=discover()
src=sys.argv[1]
def sew(no_underlay):
    t=etree.parse(src)
    els=[]
    for k,el in enumerate(t.iter('{http://www.w3.org/2000/svg}path')):
        a={kk.split('}')[1]:v for kk,v in el.attrib.items() if 'inkstitch' in kk}
        if not el.get('d') or not a: continue
        col='#%02x%02x%02x'%((k*37)%256,(k*91)%256,(k*53+40)%256)
        st=el.get('style','')
        if a.get('fill_method') or (re.search(r'fill:#',st) and a.get('satin_column')!='True'):
            st=re.sub(r'fill:#[0-9a-fA-F]{6}','',st)+';fill:'+col
        else:
            st=re.sub(r'stroke:#[0-9a-fA-F]{6}','',st)+';stroke:'+col
        el.set('style',st)
        sat=a.get('satin_column')=='True'
        if sat and no_underlay:
            for u in ('contour_underlay','center_walk_underlay','zigzag_underlay'):
                el.set('{http://inkstitch.org/namespace}'+u,'False')
        els.append((el.get('id'),'satin' if sat else 'run'))
    p=tempfile.mktemp(suffix='.svg'); t.write(p)
    data,err=run_extension_full(B,'output',p,args={'format':'dst'},capture_stdout=True)
    q=tempfile.mktemp(suffix='.dst'); open(q,'wb').write(data)
    pat=pe.read(q)
    blocks=[[]]
    for x,y,c in pat.stitches:
        c&=pe.COMMAND_MASK
        if c==pe.COLOR_CHANGE: blocks.append([])
        elif c==pe.STITCH: blocks[-1].append((x/10,y/10))
    return els,blocks
els,full=sew(False)
_,top=sew(True)
print(len(els),len(full),len(top))
json.dump({'els':els,'full':full,'top':top},open(sys.argv[2],'w'))
