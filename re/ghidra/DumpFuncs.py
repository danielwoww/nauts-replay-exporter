# Ghidra (Jython): decompile the functions containing the given addresses into OUT_DIR/<entry>.c
# args: <out_dir> <hexaddr> [<hexaddr> ...]
import os
from ghidra.app.decompiler import DecompInterface
from ghidra.util.task import ConsoleTaskMonitor

args = getScriptArgs()
out = args[0]
if not os.path.isdir(out):
    os.makedirs(out)
fm = currentProgram.getFunctionManager()
monitor = ConsoleTaskMonitor()
d = DecompInterface()
d.openProgram(currentProgram)
for a in args[1:]:
    addr = toAddr(int(a, 16))
    f = fm.getFunctionContaining(addr)
    if f is None:
        print("no function at %s" % a)
        continue
    res = d.decompileFunction(f, 120, monitor)
    code = res.getDecompiledFunction().getC() if res.decompileCompleted() else "// decompile failed\n"
    callers = sorted(set(str(c.getEntryPoint()) for c in f.getCallingFunctions(monitor)))
    callees = sorted(set(str(c.getEntryPoint()) for c in f.getCalledFunctions(monitor)))
    with open(os.path.join(out, "%s.c" % f.getEntryPoint()), "w") as fh:
        fh.write("// %s  callers: %s\n// callees: %s\n" % (f.getName(), ", ".join(callers), ", ".join(callees)))
        fh.write(code)
    print("dumped %s" % f.getEntryPoint())
