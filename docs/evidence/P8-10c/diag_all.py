import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
import diag, os, io, contextlib
from endfeat import files
T={}
for dst,t in files():
    with contextlib.redirect_stdout(io.StringIO()):
        r=diag.run(dst,t)
    row=dict(satins=r['satins'],src=r['source_satins'],hooks=len(r['hooks']),first=sum(1 for h in r['hooks'] if h[2]=='first'),foreign=len(r['foreign']),merged=len(r['merged']))
    for k,v in row.items(): T[k]=T.get(k,0)+v
    print(dst.split('/gt/')[1][:28].ljust(28), row)
print('TOTAL',T)
