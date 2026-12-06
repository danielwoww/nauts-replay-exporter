import pefile,struct,re,sys
pe=pefile.PE(__import__("os").environ.get("NAUTS_EXE", "Awesomenauts.exe")); base=pe.OPTIONAL_HEADER.ImageBase; img=pe.get_memory_mapped_image()
t=[s for s in pe.sections if s.Name.startswith(b'.text')][0]
lo,hi=base+t.VirtualAddress,base+t.VirtualAddress+t.Misc_VirtualSize
code=img[t.VirtualAddress:t.VirtualAddress+t.Misc_VirtualSize]
for a in sys.argv[1:]:
    target=int(a,16)
    for m in re.finditer(re.escape(struct.pack('<I',target)), img):
        if t.VirtualAddress<=m.start()<t.VirtualAddress+t.Misc_VirtualSize: continue
        s=m.start()
        while lo<=struct.unpack_from('<I',img,s-4)[0]<hi: s-=4
        for start in range(s, m.start()+4, 4):
            refs=[hex(r.start()+t.VirtualAddress+base) for r in re.finditer(re.escape(struct.pack('<I',start+base)),code)]
            if refs: print(a,"slot",(m.start()-start)//4,"of vtable",hex(start+base),"written at",refs)
