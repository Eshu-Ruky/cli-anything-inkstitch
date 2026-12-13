import json,sys
r=json.load(open(sys.argv[1]))
ok=[x for x in r if 'engine' in x]
print('n',len(r),'sat',len(ok),'fallback',sum(1 for x in r if x.get('fallback')),'err',[x for x in r if 'err' in x][:3])
def stats(rows,key):
    ex=sum(1 for x in rows if sum(x[key])==x['engine']); z=sum(1 for x in rows if (sum(x[key])>0)==(x['engine']>0))
    return ex,z,len(rows)
openl=[x for x in ok if not any(x['closed'])]; ring=[x for x in ok if any(x['closed'])]
for nm,rows in (('open',openl),('ring',ring)):
    print(nm,'plan exact/zero-agree/n',stats(rows,'plan'),'svg',stats(rows,'svg'))
for x in openl:
    if sum(x['plan'])!=x['engine'] or sum(x['svg'])!=x['engine']: print(x['spec'].split('/')[-1],x['engine'],sum(x['plan']),sum(x['svg']))
