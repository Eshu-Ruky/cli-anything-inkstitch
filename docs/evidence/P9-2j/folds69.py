import json, sys
from shapely.geometry import LineString
from shapely.strtree import STRtree
from PIL import Image, ImageDraw
from cli_anything_inkstitch.regress import census as C
from cli_anything_inkstitch.trace import glyph_columns as gc, satin_sim as ss
font=str(C.find_font("C059-Bold.otf")); out={}; tiles=[]
for ch in "69":
    (lt,)=gc.plan_text(font,ch,15.0)
    for ci,c in enumerate(lt.columns):
        if c.closed: continue
        pts=ss.stitches(c.left,c.right)
        segs=[(i,LineString([pts[i],pts[i+1]])) for i in range(len(pts)-1) if pts[i]!=pts[i+1]]
        t=STRtree([s for _,s in segs]); X=[]
        for a,(i,s) in enumerate(segs):
            for b in t.query(s):
                j,u=segs[int(b)]
                if int(b)>a+1 and s.crosses(u):
                    p=s.intersection(u)
                    X.append({"stitch_i":i,"stitch_j":j,"gap":j-i,"at":[round(p.x,3),round(p.y,3)],"len_i":round(s.length,2),"len_j":round(u.length,2)})
        out[f"{ch}_col{ci}"]={"n_stitches":len(segs),"crossings":X}
        gaps=[x["gap"] for x in X]
        print(ch,ci,"stitches",len(segs),"crossings",len(X),"gap<=4:",sum(g<=4 for g in gaps),"gap>50:",sum(g>50 for g in gaps), "min/max gap",min(gaps) if gaps else None,max(gaps) if gaps else None)
        # draw
        xs=[p[0] for p in pts]; ys=[p[1] for p in pts]; S=60
        im=Image.new('RGB',(int((max(xs)-min(xs))*S)+40,int((max(ys)-min(ys))*S)+40),'white'); d=ImageDraw.Draw(im)
        T=lambda p:((p[0]-min(xs))*S+20,(max(ys)-p[1])*S+20)
        n=len(pts)
        for k in range(n-1):
            f=k/n; d.line([T(pts[k]),T(pts[k+1])],fill=(int(255*f),60,int(255*(1-f))))
        for x in X:
            P=T(x["at"]); d.ellipse([P[0]-5,P[1]-5,P[0]+5,P[1]+5],outline=(0,0,0),width=2)
        d.text((5,5),f"C059-Bold {ch} 15mm col{ci}: blue=start red=end, {len(X)} crossings",fill=(0,0,0)); tiles.append(im)
json.dump(out,open('folds69.json','w'),indent=1)
W=sum(t.width+10 for t in tiles); im=Image.new('RGB',(W,max(t.height for t in tiles)),'white'); x=0
for t in tiles: im.paste(t,(x,0)); x+=t.width+10
im.save('folds69.png')
