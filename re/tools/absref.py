import pefile, struct, sys, re
import os
p = os.environ.get("NAUTS_EXE", r"Awesomenauts.exe")
pe=pefile.PE(p); base=pe.OPTIONAL_HEADER.ImageBase
img=pe.get_memory_mapped_image()
t=[s for s in pe.sections if s.Name.startswith(b'.text')][0]
code=img[t.VirtualAddress:t.VirtualAddress+t.Misc_VirtualSize]
for a in sys.argv[1:]:
    va=int(a,16)
    print(a,[hex(m.start()+t.VirtualAddress+base) for m in re.finditer(re.escape(struct.pack('<I',va)),code)][:20])
