"""Minimal minidump reader: exception code/address, registers, and code addresses found on the stack."""
import struct, sys

data = open(sys.argv[1], "rb").read()
sig, ver, nstreams, dir_rva = struct.unpack_from("<4sIII", data, 0)
streams = {}
for i in range(nstreams):
    t, size, rva = struct.unpack_from("<III", data, dir_rva + 12 * i)
    streams.setdefault(t, (size, rva))

modules = []
if 4 in streams:                      # ModuleListStream
    _, rva = streams[4]
    n = struct.unpack_from("<I", data, rva)[0]
    for i in range(n):
        off = rva + 4 + i * 108
        base, size = struct.unpack_from("<QI", data, off)
        name_rva = struct.unpack_from("<I", data, off + 20)[0]
        ln = struct.unpack_from("<I", data, name_rva)[0]
        name = data[name_rva + 4:name_rva + 4 + ln].decode("utf-16le").split("\\")[-1]
        modules.append((base, size, name))

def where(a):
    for base, size, name in modules:
        if base <= a < base + size:
            if name.lower() == "awesomenauts.exe":
                return f"exe:{a - base + 0x400000:#x}"
            return f"{name}+{a - base:#x}"
    return None

mem = []
if 5 in streams:                      # MemoryListStream
    _, rva = streams[5]
    n = struct.unpack_from("<I", data, rva)[0]
    for i in range(n):
        start, size, mrva = struct.unpack_from("<QII", data, rva + 4 + 16 * i)
        mem.append((start, size, mrva))

def read(addr, n):
    for start, size, mrva in mem:
        if start <= addr and addr + n <= start + size:
            return data[mrva + addr - start: mrva + addr - start + n]
    return None

size, rva = streams[6]                # ExceptionStream
tid = struct.unpack_from("<I", data, rva)[0]
code, flags, rec, addr = struct.unpack_from("<IIQQ", data, rva + 8)
nparams = struct.unpack_from("<I", data, rva + 8 + 24)[0]
params = struct.unpack_from("<4Q", data, rva + 8 + 32)
ctx_size, ctx_rva = struct.unpack_from("<II", data, rva + 8 + 152)
print(f"thread {tid:#x} exception {code:#010x} at {addr:#x} ({where(addr)}) params {[hex(p) for p in params[:nparams]]}")
# x86 CONTEXT: Edi Esi Ebx Edx Ecx Eax at 0x9c.., Ebp Eip SegCs EFlags Esp at 0xb4..
regs = dict(zip(["edi", "esi", "ebx", "edx", "ecx", "eax", "ebp", "eip", "cs", "eflags", "esp"],
                struct.unpack_from("<11I", data, ctx_rva + 0x9c)))
print({k: hex(v) for k, v in regs.items() if k not in ("cs", "eflags")})
stack = read(regs["esp"], 0x600) or b""
print("code addresses on the stack:")
for i in range(0, len(stack) - 3, 4):
    v = struct.unpack_from("<I", stack, i)[0]
    w = where(v)
    if w and (w.startswith("exe:") or "dll" in w.lower()):
        print(f"  esp+{i:#05x}: {w}")
