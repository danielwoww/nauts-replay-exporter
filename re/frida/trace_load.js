// Frida: trace how Watch -> replay load happens, and how the camera follow target is set.
const IMAGE_BASE = 0x400000;
const mod = Process.getModuleByName("Awesomenauts.exe");
const at = va => mod.base.add(va - IMAGE_BASE);
const rel = p => {
  const m = Process.findModuleByAddress(p);
  return m && m.name === "Awesomenauts.exe" ? "0x" + (p.sub(m.base).toInt32() + IMAGE_BASE).toString(16)
                                             : (m ? m.name + "+" + p.sub(m.base) : p.toString());
};
function str(p) {           // MSVC std::string / std::wstring (narrow first, then wide)
  try {
    const len = p.add(16).readU32(), cap = p.add(20).readU32();
    if (len > 0 && len < 512 && cap >= len && cap < 4096) {
      const buf = cap < 16 ? p : p.readPointer();
      const s = buf.readUtf8String(len);
      if (/^[\x20-\x7e]+$/.test(s)) return s;
      if (cap < 8 || cap >= 8) { const w = (cap < 8 ? p : p.readPointer()).readUtf16String(len); if (/^[\x20-\x7e]+$/.test(w)) return "L" + w; }
    }
  } catch (e) {}
  try { const s = p.readUtf8String(); if (s && s.length > 3 && s.length < 200 && /^[\x20-\x7e]+$/.test(s)) return "c:" + s; } catch (e) {}
  return null;
}
function describe(v) { const s = str(v); return rel(v) + (s ? ` "${s}"` : ""); }
function dumpObj(p, n) {     // dwords of an object + any strings they point to / contain
  const out = [];
  for (let off = 0; off < n; off += 4) {
    let v; try { v = p.add(off).readPointer(); } catch (e) { break; }
    const s = str(p.add(off)) || str(v);
    if (s) out.push(`+${off.toString(16)}: ${rel(v)} "${s}"`);
  }
  return out;
}
const TARGETS = {
  0x5c2490: "ReplayFilesLister::ctor",
  0x5c5460: "ReplayFilesLoader::ctor",
  0x7eca60: "ReplayLoadScreen::createGraphic",
  0x7ec860: "replay state factory 7ec860",
  0x816090: "ReplayViewer::ctor",
  0x7c1d80: "setFollowCharacter 7c1d80",
};
for (const [va, name] of Object.entries(TARGETS)) {
  Interceptor.attach(at(parseInt(va)), {
    onEnter(args) {
      const sp = this.context.esp, stack = [];
      for (let i = 1; i <= 6; i++) stack.push(describe(sp.add(4 * i).readPointer()));
      const msg = { fn: name, ecx: rel(this.context.ecx), edx: rel(this.context.edx), stack,
                    bt: Thread.backtrace(this.context, Backtracer.FUZZY).slice(0, 14).map(rel) };
      if (name.startsWith("setFollow")) {
        const ch = sp.add(4).readPointer();
        msg.character = dumpObj(ch, 0x400);
      }
      send(msg);
    }
  });
}
send({ ready: true, base: mod.base.toString() });
