import re, sys
src=open(__import__('pathlib').Path(__file__).resolve().parents[3] / 'tests/fixtures/reference/wide_shape.svg').read()
m=re.search(r'<path id="wide_split".*?/>', src, re.S).group(0)
base=re.sub(r' inkstitch:max_stitch_length_mm="7" inkstitch:zigzag_underlay_max_stitch_length_mm="7"','',m)
base=base.replace('inkstitch:contour_underlay="True" inkstitch:zigzag_underlay="True"','')
V=dict(a.split("=",1) for a in sys.argv[2:])
paths=[]
for i,(k,v) in enumerate(V.items()):
    e=base.replace('id="wide_split"',f'id="v_{k}" transform="translate({i*80},0)"').replace('/>',f' {v}/>')
    paths.append(e)
hdr=src.split('<path id="wide_satin"')[0].replace('width="415.748"',f'width="{len(V)*80+100}"').replace('viewBox="0 0 415.748','viewBox="0 0 %d'%(len(V)*80+100))
open(sys.argv[1],'w').write(hdr+"\n".join(paths)+"\n</svg>\n")
