import sys,difflib
from fndiff import A,B,norm
seen=set(); diffs=[]
def walk(a,b,depth):
    if (a,b) in seen or depth>int(sys.argv[3]): return
    seen.add((a,b))
    fa=A.fn(a); fb=B.fn(b)
    na=[norm(i) for i in fa]; nb=[norm(i) for i in fb]
    if na!=nb:
        diffs.append((a,b,len(na),len(nb),sum(1 for l in difflib.unified_diff(na,nb,lineterm='',n=0) if l[:1] in '+-' and l[:2] not in ('++','--'))))
    ca=[int(i.op_str,16) for i in fa if i.mnemonic=='call' and i.op_str.startswith('0x')]
    cb=[int(i.op_str,16) for i in fb if i.mnemonic=='call' and i.op_str.startswith('0x')]
    if len(ca)!=len(cb): print('callcount differs',hex(a),hex(b),len(ca),len(cb))
    for x,y in zip(ca,cb):
        if x<0x900000 or True: walk(x,y,depth+1)
walk(int(sys.argv[1],16),int(sys.argv[2],16),0)
print('visited',len(seen))
for d in diffs: print('DIFF 412 %x / 423 %x  len %d/%d  changed %d'%d)
