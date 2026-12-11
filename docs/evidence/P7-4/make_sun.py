import math,sys,random
NS=('xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
    'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"')
V4='<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
mm=96/25.4; cx=cy=50*mm
body=[]
# sun: disc first in the document (designer drew it first), then 8 satin rays, all yellow
body.append(f'<circle id="disc" cx="{cx:.2f}" cy="{cy:.2f}" r="{12*mm:.2f}" fill="#f2b000" inkstitch:trim_after="True"/>')
order=list(range(8)); random.Random(3).shuffle(order)
for i in order:
    a=math.radians(i*45); r0,r1,w=10*mm,24*mm,1.6*mm
    ux,uy=math.cos(a),math.sin(a); nx,ny=-uy,ux
    p=lambda r,s:(cx+ux*r+nx*s*w, cy+uy*r+ny*s*w)
    (x0,y0),(x1,y1)=p(r0,1),p(r1,0.3); (x2,y2),(x3,y3)=p(r0,-1),p(r1,-0.3)
    body.append(f'<path id="ray{i}" d="M {x0:.2f},{y0:.2f} L {x1:.2f},{y1:.2f} M {x2:.2f},{y2:.2f} L {x3:.2f},{y3:.2f}" '
                f'style="fill:none;stroke:#f2b000;stroke-width:1" inkstitch:satin_column="True" inkstitch:trim_after="True"/>')
open(sys.argv[1],'w').write(f'<svg {NS} width="100mm" height="100mm" viewBox="0 0 {100*mm:.3f} {100*mm:.3f}">{V4}{"".join(body)}</svg>')
