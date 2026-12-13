import pickle, sys
from cli_anything_inkstitch.regress import census as C
d=C.run_census(log=lambda s: print(s, flush=True), keep_plans=True)
pickle.dump(d,open('census.pkl','wb'))
