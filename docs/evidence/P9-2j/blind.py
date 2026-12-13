import pickle, random, json, sys
from PIL import Image, ImageDraw, ImageFont
d=pickle.load(open('census.pkl','rb'))
rows=[(f,s,c,m) for f,per in d['fonts'].items() for s,row in per.items() for c,m in row.items() if not m.get('filled') and 'error' not in m]
pal=[(220,60,60),(40,150,60),(50,90,220),(210,140,20),(160,60,170),(20,160,160)]
random.seed(5); keymap={}
font=ImageFont.load_default(size=14)
for k,n_hi,n_lo in (('bare_pct',8,8),('off_pct',8,8),('piled',8,8),('seams',8,8),('fans',8,8)):
    srt=sorted(rows,key=lambda r:-r[3][k])
    hi=srt[:n_hi]
    lo=random.sample([r for r in rows if r[3][k]<=sorted(x[3][k] for x in rows)[len(rows)//2]],n_lo)
    pick=hi+lo; random.shuffle(pick); cell=260
    im=Image.new('RGB',(4*cell,4*cell),'white'); dr=ImageDraw.Draw(im)
    for i,(f,s,c,m) in enumerate(pick):
        p=m['_plan']; ox,oy=(i%4)*cell,(i//4)*cell
        pts=[q for cc in p['contours'] for q in cc]; x0=min(q[0] for q in pts);x1=max(q[0] for q in pts);y0=min(q[1] for q in pts);y1=max(q[1] for q in pts)
        K=(cell-30)/max(x1-x0,y1-y0); T=lambda q:(ox+15+(q[0]-x0)*K, oy+20+(y1-q[1])*K)
        for cc in p['contours']: dr.line([T(q) for q in cc]+[T(cc[0])],fill=(120,120,120),width=2)
        for j,(L,R) in enumerate(p['columns']):
            cl=pal[j%6]
            for a,b in zip(L,R): dr.line([T(a),T(b)],fill=cl)
            dr.line([T(q) for q in L],fill=cl,width=2); dr.line([T(q) for q in R],fill=cl,width=2)
        dr.text((ox+4,oy+2),str(i+1),fill=(0,0,0),font=font); dr.rectangle([ox,oy,ox+cell-1,oy+cell-1],outline=(200,200,200))
        keymap.setdefault(k,[]).append([f,s,c,m[k]])
    im.save(f'blind_{k}.png')
json.dump(keymap,open('blind_key.json','w'))
