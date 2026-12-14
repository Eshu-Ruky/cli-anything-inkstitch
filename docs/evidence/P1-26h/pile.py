"""Densest 0.5 mm disc of needle drops in the whole letter's engine plan, without and with the ball dot.
Control: the fan's pivot at the ball's throat (C059 "J" 15 mm, 16 drops). python pile.py FONT:CH:H ..."""
import sys; import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engine_render as R, numpy as np
from scipy.spatial import cKDTree
for spec in sys.argv[1:]:
    for on in (False,True):
        st=R.render(spec,on); P=np.vstack([np.array(p) for p in st if p])
        t=cKDTree(P); cnt=np.array([len(t.query_ball_point(p,0.5)) for p in P])
        top=np.argsort(-cnt)[:3]
        print(spec,"dot" if on else "before", len(P),"st; densest 0.5mm disks:",[(int(cnt[i]),tuple(P[i].round(1))) for i in top])
