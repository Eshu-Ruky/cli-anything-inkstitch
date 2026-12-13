import math, sys
PX=96/25.4
def P(pts): return " ".join(("M" if i==0 else "L")+f"{x*PX:.3f},{y*PX:.3f}" for i,(x,y) in enumerate(pts))
ra=[(110+50*i/40, 20-7*math.sin(math.pi*i/40)) for i in range(41)]
rb=[(110+50*i/40, 20+7*math.sin(math.pi*i/40)) for i in range(41)]
band_a=[(20+70*i/40, 75+8*math.sin(i/6)) for i in range(41)]
band_b=[(x,y+7) for x,y in band_a]
circle=[(45+18*math.cos(2*math.pi*i/96), 30+18*math.sin(2*math.pi*i/96)) for i in range(97)]
wave=[(110+50*i/40, 55+6*math.sin(i/5)) for i in range(41)]
outer=[(130+30*math.cos(2*math.pi*i/96), 100+22*math.sin(2*math.pi*i/96)) for i in range(96)]
hole=[(130+8*math.cos(2*math.pi*i/48), 100+8*math.sin(2*math.pi*i/48)) for i in range(48)]
svg=f'''<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" width="180mm" height="130mm" viewBox="0 0 {180*PX:.4f} {130*PX:.4f}">
<metadata><inkstitch:inkstitch_svg_version>4</inkstitch:inkstitch_svg_version></metadata>
<g id="layer1">
<path id="ring" style="fill:none;stroke:#1f6f3f;stroke-width:1" d="{P(circle)} Z"/>
<path id="wave" style="fill:none;stroke:#b0306a;stroke-width:1" d="{P(wave)}"/>
<path id="leaf" style="fill:none;stroke:#3c8c2c;stroke-width:1" inkstitch:satin_column="true" d="{P(ra)} {P(rb)}"/>
<path id="band" style="fill:none;stroke:#2a4fa0;stroke-width:1" inkstitch:satin_column="true" d="{P(band_a)} {P(band_b)}"/>
<path id="patch" style="fill:#d08a1a;stroke:none" d="{P(outer)} Z {P(hole[::-1])} Z"/>
</g></svg>'''
open(sys.argv[1],"w").write(svg)
