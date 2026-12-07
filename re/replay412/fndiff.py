import pefile,capstone,sys,re
md=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_32)
class X:
    def __init__(s,p):
        s.pe=pefile.PE(p,fast_load=True); s.b=s.pe.OPTIONAL_HEADER.ImageBase; s.img=s.pe.get_memory_mapped_image()
    def fn(s,va,maxn=4000):
        out=[]; code=s.img[va-s.b:va-s.b+maxn*8]
        for i in md.disasm(code,va):
            out.append(i)
            if i.mnemonic=='ret' : 
                # stop at ret followed by int3 padding
                nxt=s.img[i.address+i.size-s.b]
                if nxt==0xcc: break
            if len(out)>=maxn: break
        return out
    def calls(s,va):
        return [int(i.op_str,16) for i in s.fn(va) if i.mnemonic=='call' and i.op_str.startswith('0x')]
def norm(ins):
    o=re.sub(r'0x[0-9a-f]{5,8}','A',ins.op_str)
    return ins.mnemonic+' '+o
A=X(r'C:\dev\nauts-re\bin\Awesomenauts_412.exe'); B=X(r'C:\dev\nauts-re\bin\Awesomenauts_423.exe')
if __name__=='__main__':
    if sys.argv[1]=='calls':
        print('412',[hex(c) for c in A.calls(int(sys.argv[2],16))])
        print('423',[hex(c) for c in B.calls(int(sys.argv[3],16))])
    elif sys.argv[1]=='diff':
        import difflib
        a=[norm(i) for i in A.fn(int(sys.argv[2],16))]; b=[norm(i) for i in B.fn(int(sys.argv[3],16))]
        print(len(a),len(b))
        for l in difflib.unified_diff(a,b,lineterm='',n=2): print(l)
