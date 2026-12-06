// Search pointer paths from one root (a global VA or an address) to target addresses, depth-limited.
const IMAGE_BASE = 0x400000;
const mod = Process.getModuleByName("Awesomenauts.exe");
const ranges = Process.enumerateRanges('rw-').map(r => [r.base, r.base.add(r.size)]);
function valid(p) {
  for (const [a, b] of ranges) if (p.compare(a) >= 0 && p.compare(b) < 0) return true;
  return false;
}
recv('find', msg => {
  const targets = new Set(msg.targets.map(t => ptr(t).toString()));
  const root = msg.global ? mod.base.add(parseInt(msg.global) - IMAGE_BASE).readPointer() : ptr(msg.root);
  const results = [], seen = new Set();
  let q = [[root, msg.global ? `[${msg.global}]` : "root"]];
  for (let d = 0; d <= msg.depth && results.length < 30; d++) {
    const next = [];
    for (const [p, path] of q) {
      if (seen.has(p.toString())) continue; seen.add(p.toString());
      for (let off = 0; off < msg.span; off += 4) {
        const a = p.add(off); if (!valid(a)) break;
        const v = a.readPointer(), np = `${path}+${off.toString(16)}`;
        if (targets.has(v.toString())) results.push(np);
        if (valid(v)) next.push([v, `[${np}]`]);
      }
    }
    q = next;
  }
  send({ root: root.toString(), results });
});
send({ ready: true });
