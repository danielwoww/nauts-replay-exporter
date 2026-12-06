// For each top-bar portrait widget, search (depth 3) for strings; report paths that look like player names.
const IMAGE_BASE = 0x400000;
const mod = Process.getModuleByName("Awesomenauts.exe");
const at = va => mod.base.add(va - IMAGE_BASE);
// edit: names (and class names) of players in the replay you are inspecting
const NAMES = /YourName|SomeOpponent|Vampire|Blazer/;
function valid(p) { try { p.readU32(); return true; } catch (e) { return false; } }
function strs(p) {
  const out = [];
  try { const s = p.readUtf8String(48); const m = s && s.match(/^[\x20-\x7e]{3,}/); if (m) out.push("a:" + m[0]); } catch (e) {}
  try { const w = p.readUtf16String(24); const m = w && w.match(/^[\x20-\x7e]{3,}/); if (m) out.push("w:" + m[0]); } catch (e) {}
  return out;
}
function search(root, maxDepth, span) {
  const seen = new Set(), hits = [], q = [[root, "W", 0]];
  while (q.length && seen.size < 4000) {
    const [p, path, d] = q.shift();
    if (seen.has(p.toString())) continue; seen.add(p.toString());
    for (let off = 0; off < span; off += 4) {
      const a = p.add(off); if (!valid(a)) break;
      for (const s of strs(a)) if (NAMES.test(s)) hits.push(`${path}+${off.toString(16)} ${s}`);
      const v = a.readPointer();
      if (v.compare(ptr(0x10000)) > 0 && valid(v)) {
        for (const s of strs(v)) if (NAMES.test(s)) hits.push(`${path}+${off.toString(16)}-> ${s}`);
        if (d < maxDepth) q.push([v, `${path}+${off.toString(16)}->`, d + 1]);
      }
    }
  }
  return hits;
}
Interceptor.attach(at(0x80d7f0), {
  onEnter() {
    const tb = this.context.ecx, slot = this.context.esp.add(4).readU32();
    const widget = tb.add(100).readPointer().add(slot * 4).readPointer();
    send({ slot, widget: widget.toString(), idx: widget.add(0x3c).readU32(), hits: search(widget, 3, 0x200).slice(0, 40) });
  }
});
send({ ready: true });
