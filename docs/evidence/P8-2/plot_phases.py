import sys, pyembroidery as pe
from PIL import Image, ImageDraw
pat = pe.read(sys.argv[1])
phases=[[]]; cur=[]; seq=[]
names={pe.STOP:'STOP',pe.COLOR_CHANGE:'COLOR'}
for x,y,c in pat.stitches:
    c&=pe.COMMAND_MASK
    if c in names:
        if len(cur)>1: phases[-1].append(cur)
        seq.append(names[c]); phases.append([]); cur=[]; continue
    if c==pe.STITCH: cur.append((x/10,y/10)); continue
    if len(cur)>1: phases[-1].append(cur)
    cur=[]
if len(cur)>1: phases[-1].append(cur)
print("breaks:", seq)
allp=[p for ph in phases for s in ph for p in s]
x0=min(p[0] for p in allp)-3; y0=min(p[1] for p in allp)-3
x1=max(p[0] for p in allp)+3; y1=max(p[1] for p in allp)+3
S=float(sys.argv[3]) if len(sys.argv)>3 else 8
W,H=int((x1-x0)*S),int((y1-y0)*S)
ph=[p for p in phases if p]
img=Image.new('RGB',(W*(len(ph)+1),H+30),'white'); d=ImageDraw.Draw(img)
pal=[(200,30,30),(240,130,0),(30,90,200),(30,150,30),(0,0,0),(160,0,160)]
k=0
for i,P in enumerate(phases):
    if not P: continue
    ox=k*W; k+=1
    d.text((ox+5,H+8),f"part {i+1}, then {seq[i] if i<len(seq) else 'END'}",fill='black')
    for s in P:
        pts=[(ox+(x-x0)*S,(y-y0)*S) for x,y in s]
        d.line(pts,fill='black',width=1)
        d.line([((x-x0)*S+len(ph)*W,(y-y0)*S) for x,y in s],fill=pal[i%len(pal)],width=1)
    d.line([(ox+W-1,0),(ox+W-1,H)],fill=(180,180,180))
d.text((len(ph)*W+5,H+8),"whole design, coloured by part",fill='black')
img.save(sys.argv[2])
