import math,sys
NS=('xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
    'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"')
V4='<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
cx=cy=189  # 50mm canvas in px (96dpi): 189px
body=[]
for i in range(6):
    a=i*60
    # petal: ellipse rx 14mm ry 6mm, centred 16mm out, overlaps centre disc (r 9mm)
    r=16*3.7795; ex=cx+r*math.cos(math.radians(a)); ey=cy+r*math.sin(math.radians(a))
    body.append(f'<ellipse id="petal{i}" cx="{ex:.2f}" cy="{ey:.2f}" rx="{14*3.7795/2*1.3:.2f}" ry="{6*3.7795/2*1.6:.2f}" transform="rotate({a} {ex:.2f} {ey:.2f})" fill="#cc2222" inkstitch:trim_after="True"/>')
body.append(f'<circle id="centre" cx="{cx}" cy="{cy}" r="{11*3.7795:.2f}" fill="#f2c200"/>')
open(sys.argv[1],'w').write(f'<svg {NS} width="100mm" height="100mm" viewBox="0 0 378 378">{V4}{"".join(body)}</svg>')
