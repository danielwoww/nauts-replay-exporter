import pefile, struct, re, sys
import os
p = os.environ.get("NAUTS_EXE", r"Awesomenauts.exe")
pe=pefile.PE(p); base=pe.OPTIONAL_HEADER.ImageBase
d=open(p,'rb').read()
text=[s for s in pe.sections if s.Name.startswith(b'.text')][0]
t0=text.PointerToRawData; tdata=d[t0:t0+text.SizeOfRawData]
def va_of_off(off): return pe.get_rva_from_offset(off)+base
def funcstart(code_off):
    # walk back to a typical prologue (push ebp; mov ebp,esp) or int3 padding
    i=code_off
    while i>0:
        if tdata[i-1]==0xCC and tdata[i] in (0x55,0x53,0x56,0x57,0x83,0x8B,0x6A,0x81): return i
        i-=1
    return 0
pats=sys.argv[1:]
for pat in pats:
    for m in re.finditer(re.escape(pat.encode())+rb'\x00', d):
        # start of string
        s=m.start()
        while d[s-1]>=0x20 and d[s-1]<0x7f: s-=1
        va=va_of_off(s)
        refs=[r.start() for r in re.finditer(re.escape(struct.pack('<I',va)), tdata)]
        print(f"{d[s:m.end()-1].decode()[:70]!r} @ {va:#x}  refs:",
              [f"{t0 and pe.get_rva_from_offset(t0+r)+base:#x} (fn {pe.get_rva_from_offset(t0+funcstart(r))+base:#x})" for r in refs][:6])
