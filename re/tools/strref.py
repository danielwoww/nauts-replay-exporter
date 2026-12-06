import pefile,re,struct,sys
import os
p = os.environ.get("NAUTS_EXE", r"Awesomenauts.exe")
pe=pefile.PE(p); base=pe.OPTIONAL_HEADER.ImageBase; img=pe.get_memory_mapped_image()
t=[s for s in pe.sections if s.Name.startswith(b'.text')][0]
code=img[t.VirtualAddress:t.VirtualAddress+t.Misc_VirtualSize]
def fstart(va):
    i=va-base
    while i>0:
        if img[i-1]==0xCC and img[i]!=0xCC: return i+base
        i-=1
pat=re.compile(sys.argv[1].encode())
seen=set()
for m in re.finditer(rb'[\x20-\x7e]{6,}\x00',img):
    s=m.group()[:-1]
    if not pat.search(s) or m.start() in seen: continue
    seen.add(m.start()); va=m.start()+base
    refs=[r.start()+t.VirtualAddress+base for r in re.finditer(re.escape(struct.pack('<I',va)),code)]
    if refs: print(f"{s.decode()[:90]!r}: "+", ".join(f"{r:#x}(fn {fstart(r):#x})" for r in refs[:3]))
