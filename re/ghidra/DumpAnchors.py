# Ghidra (Jython) script: decompile every function that references a string matching PATTERN,
# plus their direct callers, into OUT_DIR/<entry>.c, and write an index.
# Run: analyzeHeadless <proj> nauts -process Awesomenauts_423.exe -noanalysis -readOnly
#        -scriptPath C:\dev\nauts-re\scripts -postScript DumpAnchors.py <out_dir> <regex>
import re, os
from ghidra.app.decompiler import DecompInterface
from ghidra.program.model.data import StringDataInstance
from ghidra.util.task import ConsoleTaskMonitor

args = getScriptArgs()
OUT_DIR = args[0] if len(args) > 0 else "out"
PATTERN = re.compile(args[1] if len(args) > 1 else
                     r"Replay|replay_|VideoEncoder|Encoder|ffmpeg|Spectat|camera|Camera|PlayDock|playdock|KillCam")
if not os.path.isdir(OUT_DIR):
    os.makedirs(OUT_DIR)

listing = currentProgram.getListing()
fm = currentProgram.getFunctionManager()
refman = currentProgram.getReferenceManager()
monitor = ConsoleTaskMonitor()

anchors = {}   # function entry -> set of strings
for data in listing.getDefinedData(True):
    sdi = StringDataInstance.getStringDataInstance(data)
    if sdi is None or sdi == StringDataInstance.NULL_INSTANCE:
        continue
    s = sdi.getStringValue()
    if not s or not PATTERN.search(s):
        continue
    for ref in refman.getReferencesTo(data.getAddress()):
        f = fm.getFunctionContaining(ref.getFromAddress())
        if f is not None:
            anchors.setdefault(f, set()).add(s)

decomp = DecompInterface()
decomp.openProgram(currentProgram)

def dump(f, tag):
    path = os.path.join(OUT_DIR, "%s_%s.c" % (f.getEntryPoint(), tag))
    if os.path.exists(path):
        return
    res = decomp.decompileFunction(f, 90, monitor)
    code = res.getDecompiledFunction().getC() if res.decompileCompleted() else "// decompile failed\n"
    callers = sorted(set(str(c.getEntryPoint()) for c in f.getCallingFunctions(monitor)))
    with open(path, "w") as fh:
        fh.write("// %s  callers: %s\n" % (f.getName(), ", ".join(callers)))
        for s in sorted(anchors.get(f, [])):
            fh.write("// anchor: %s\n" % s.encode("ascii", "replace")[:160])
        fh.write(code)

with open(os.path.join(OUT_DIR, "index.txt"), "w") as idx:
    for f in sorted(anchors, key=lambda x: x.getEntryPoint()):
        idx.write("%s %s | %s\n" % (f.getEntryPoint(), f.getName(),
                  " | ".join(s.encode("ascii", "replace")[:80] for s in sorted(anchors[f]))))
        dump(f, "a")
        for c in f.getCallingFunctions(monitor):
            dump(c, "caller")
print("anchored functions: %d" % len(anchors))
