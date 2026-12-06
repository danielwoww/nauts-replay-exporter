import pefile, struct, sys
import os
p = os.environ.get("NAUTS_EXE", r"Awesomenauts.exe")
pe=pefile.PE(p); base=pe.OPTIONAL_HEADER.ImageBase
img=pe.get_memory_mapped_image()
t=[s for s in pe.sections if s.Name.startswith(b'.text')][0]
lo,hi=t.VirtualAddress,t.VirtualAddress+t.Misc_VirtualSize
for tgt in [int(a,16) for a in sys.argv[1:]]:
    hits=[]
    for i in range(lo,hi-5):
        if img[i]==0xE8 and (i+5+struct.unpack_from('<i',img,i+1)[0])==tgt-base: hits.append(hex(i+base))
    print(hex(tgt), hits[:12])
