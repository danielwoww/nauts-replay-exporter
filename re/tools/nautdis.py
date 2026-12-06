import pefile, capstone, sys, re
import os
p = os.environ.get("NAUTS_EXE", r"Awesomenauts.exe")
pe=pefile.PE(p); base=pe.OPTIONAL_HEADER.ImageBase
img=pe.get_memory_mapped_image()
md=capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
def s_at(va):
    rva=va-base
    if not (0<=rva<len(img)): return None
    b=img[rva:rva+120]
    m=re.match(rb'[\x20-\x7e]{3,}',b)
    if m: return m.group().decode()
    m=re.match(rb'((?:[\x20-\x7e]\x00){3,})',b)
    if m: return 'L"'+m.group().decode('utf-16le')+'"'
start=int(sys.argv[1],16); n=int(sys.argv[2])
code=img[start-base:start-base+n]
for ins in md.disasm(code,start):
    note=''
    for h in re.findall(r'0x[0-9a-f]{6,8}',ins.op_str):
        s=s_at(int(h,16))
        if s: note+=f'   ; "{s[:60]}"'
    print(f"{ins.address:08x}  {ins.mnemonic:6} {ins.op_str}{note}")
