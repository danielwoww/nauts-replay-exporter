// Frida: log calls (this, stack args, caller chain) of replay/encoder functions in Awesomenauts 423.
const IMAGE_BASE = 0x400000;
const mod = Process.getModuleByName("Awesomenauts.exe");
const at = va => mod.base.add(va - IMAGE_BASE);
const rel = p => {
  const m = Process.findModuleByAddress(p);
  return m && m.name === "Awesomenauts.exe" ? "0x" + (p.sub(m.base).toInt32() + IMAGE_BASE).toString(16)
                                             : (m ? m.name + "+" + p.sub(m.base) : p.toString());
};
const TARGETS = {
  0x816090: "ReplayViewer::ReplayViewer",
  0x8ba440: "VideoEncoder::VideoEncoder",
  0x8bb2f0: "ReplayVideoEncoderOptionsApplier::openPipeStream",
  0x8bb4f0: "VideoEncoderFinalisationThread::startFinalisation",
};
function readStr(p) {               // MSVC std::string: inline buffer if capacity < 16
  try {
    const cap = p.add(20).readU32(), len = p.add(16).readU32();
    if (len > 4096) return null;
    return (cap < 16 ? p : p.readPointer()).readUtf8String(len);
  } catch (e) { return null; }
}
for (const [va, name] of Object.entries(TARGETS)) {
  Interceptor.attach(at(parseInt(va)), {
    onEnter(args) {
      const sp = this.context.esp;
      const stack = [];
      for (let i = 1; i <= 6; i++) {
        const v = sp.add(4 * i).readPointer();
        const s = readStr(v);
        stack.push(rel(v) + (s ? ` "${s}"` : ""));
      }
      const bt = Thread.backtrace(this.context, Backtracer.FUZZY).slice(0, 12).map(rel);
      send({ fn: name, ecx: rel(this.context.ecx), edx: this.context.edx.toString(), stack, bt });
    }
  });
}
send({ ready: true, base: mod.base.toString() });
